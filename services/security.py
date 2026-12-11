import os
import uuid
from functools import wraps
from flask import abort, flash, redirect, request, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename
from models import db, AuditLog, Appointment, EmergencyRequest, DischargeSummary


def log_audit(action: str, target_type: str = None, target_id: int = None, details: str = None, commit: bool = True) -> None:
    """Record security and management events in audit_logs."""
    actor_id = current_user.id if current_user and current_user.is_authenticated else None
    actor_role = current_user.role if current_user and current_user.is_authenticated else "anonymous"
    entry = AuditLog(
        actor_user_id=actor_id,
        actor_role=actor_role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
        ip_address=request.remote_addr if request else None,
    )
    db.session.add(entry)
    if commit:
        db.session.commit()


def role_required(*roles):
    """Restrict route access to authenticated, active users with one of the specified roles."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated:
                flash("Please log in to access this page.", "warning")
                return redirect(url_for("auth.login", next=request.path))
            if not current_user.is_active:
                flash("Your account is deactivated. Please contact hospital administration.", "danger")
                return redirect(url_for("auth.logout"))
            if current_user.role not in roles:
                log_audit("UNAUTHORIZED_ACCESS_ATTEMPT", target_type="route", details=f"Path={request.path}")
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def doctor_or_admin_required(delegated_perm: str = None):
    """Allow Admin always, or Doctor if they hold the specified delegated permission."""
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not current_user.is_authenticated or not current_user.is_active:
                flash("Authentication required.", "warning")
                return redirect(url_for("auth.login"))
            if current_user.role == "admin":
                return fn(*args, **kwargs)
            if current_user.role == "doctor" and current_user.doctor_profile:
                if delegated_perm is None or current_user.doctor_profile.has_delegated(delegated_perm):
                    return fn(*args, **kwargs)
            log_audit("DELEGATED_PERMISSION_DENIED", target_type="route", details=f"Perm={delegated_perm}, Path={request.path}")
            abort(403)
        return wrapper
    return decorator


def is_doctor_authorized_for_patient(doctor, patient_id: int) -> bool:
    """Verify doctor has an active/past care relationship or assigned emergency with this patient."""
    if not doctor:
        return False
    has_appt = Appointment.query.filter_by(doctor_id=doctor.id, patient_id=patient_id).first() is not None
    if has_appt:
        return True
    has_emg = EmergencyRequest.query.filter_by(assigned_doctor_id=doctor.id, patient_id=patient_id).first() is not None
    if has_emg:
        return True
    has_dis = DischargeSummary.query.filter_by(doctor_id=doctor.id, patient_id=patient_id).first() is not None
    return has_dis


def allowed_file(filename: str, allowed_extensions: set) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in allowed_extensions


def save_uploaded_file(file_storage, upload_folder: str, allowed_extensions: set, subfolder: str = "reports") -> str | None:
    """Validate and save uploaded file safely inside instance/uploads/<subfolder>/."""
    if not file_storage or not file_storage.filename:
        return None
    if not allowed_file(file_storage.filename, allowed_extensions):
        raise ValueError("Unsupported file type. Allowed: PDF, PNG, JPG, JPEG.")
    safe_name = secure_filename(file_storage.filename)
    unique_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    target_dir = os.path.join(upload_folder, subfolder)
    os.makedirs(target_dir, exist_ok=True)
    full_path = os.path.join(target_dir, unique_name)
    file_storage.save(full_path)
    return os.path.join(subfolder, unique_name).replace("\\", "/")
