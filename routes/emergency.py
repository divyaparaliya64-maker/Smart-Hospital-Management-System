from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from models import db, Ambulance, Doctor, EmergencyRequest, Patient, User
from services.emergency_service import EMERGENCY_CATEGORIES, create_emergency_request
from services.security import log_audit

emergency_bp = Blueprint("emergency", __name__)


@emergency_bp.route("/emergency", methods=["GET", "POST"])
def emergency_page():
    """24/7 Emergency Info & Request submission — accessible to ALL users regardless of subscription."""
    if request.method == "POST":
        patient_name = request.form.get("patient_name", "").strip()
        contact_number = request.form.get("contact_number", "").strip()
        category = request.form.get("emergency_category", "").strip()
        location = request.form.get("current_location", "").strip()
        description = request.form.get("description", "").strip()
        emergency_contact = request.form.get("emergency_contact", "").strip()
        req_ambulance = bool(request.form.get("request_ambulance"))

        if not all([patient_name, contact_number, category, location, description, emergency_contact]):
            flash("Please complete all emergency fields immediately.", "danger")
            return redirect(url_for("emergency.emergency_page"))

        pat_id = None
        if current_user.is_authenticated and current_user.role == "patient" and current_user.patient_profile:
            pat_id = current_user.patient_profile.id

        emg, err = create_emergency_request(
            patient_id=pat_id,
            patient_name=patient_name,
            contact_number=contact_number,
            emergency_category=category,
            current_location=location,
            description=description,
            emergency_contact=emergency_contact,
            request_ambulance=req_ambulance,
        )
        if err:
            flash(err, "danger")
            return redirect(url_for("emergency.emergency_page"))

        log_audit("EMERGENCY_REQUEST_SUBMITTED", target_type="emergency_request", target_id=emg.id, details=emg.request_uid)
        flash(f"Emergency Request {emg.request_uid} logged! Hospital emergency team has been alerted.", "warning")
        return redirect(url_for("emergency.track_request", request_uid=emg.request_uid))

    ambulances = Ambulance.query.all()
    available_amb = Ambulance.query.filter_by(status="available").count()
    prefill = {}
    if current_user.is_authenticated and current_user.role == "patient" and current_user.patient_profile:
        prefill = {
            "name": current_user.full_name,
            "phone": current_user.phone,
            "address": current_user.patient_profile.address,
            "emergency_contact": current_user.patient_profile.emergency_contact_phone,
        }

    return render_template(
        "emergency.html",
        categories=EMERGENCY_CATEGORIES,
        ambulances=ambulances,
        available_amb=available_amb,
        prefill=prefill,
        external_dispatch_configured=bool(current_app.config.get("AMBULANCE_DISPATCH_API_URL")),
    )


@emergency_bp.route("/emergency/track/<request_uid>")
def track_request(request_uid: str):
    emg = EmergencyRequest.query.filter_by(request_uid=request_uid).first_or_404()
    return render_template("emergency_track.html", emg=emg)


def _can_manage_emergency() -> bool:
    if not current_user.is_authenticated or not current_user.is_active:
        return False
    if current_user.role == "admin":
        return True
    if current_user.role == "doctor" and current_user.doctor_profile:
        doc = current_user.doctor_profile
        return doc.has_delegated("can_handle_emergencies") or (doc.department and "Emergency" in doc.department.name)
    return False


@emergency_bp.route("/emergency/dashboard", methods=["GET", "POST"])
@login_required
def dashboard():
    if not _can_manage_emergency():
        abort(403)

    if request.method == "POST":
        action = request.form.get("action", "")
        emg_id = request.form.get("emergency_id", type=int)
        emg = EmergencyRequest.query.get_or_404(emg_id)

        if action == "update":
            new_status = request.form.get("status", emg.status)
            doc_id = request.form.get("assigned_doctor_id", type=int)
            amb_id = request.form.get("ambulance_id", type=int)

            emg.status = new_status
            if doc_id:
                emg.assigned_doctor_id = doc_id
                if new_status == "new":
                    emg.status = "assigned"
            if amb_id:
                amb = Ambulance.query.get(amb_id)
                if amb:
                    emg.ambulance_id = amb.id
                    amb.status = "dispatched"
                    amb.current_location = f"Assigned ({emg.ambulance_dispatch_mode}) -> {emg.current_location[:80]}"

            # Release ambulance if completed
            if emg.status == "completed" and emg.ambulance:
                emg.ambulance.status = "available"
                emg.ambulance.current_location = "Hospital Gate 1"

            db.session.commit()
            log_audit("EMERGENCY_UPDATED", target_type="emergency_request", target_id=emg.id, details=f"Status={emg.status}")
            flash(f"Emergency {emg.request_uid} updated.", "success")
        return redirect(url_for("emergency.dashboard"))

    status_filter = request.args.get("status", "").strip()
    query = EmergencyRequest.query
    if status_filter:
        query = query.filter_by(status=status_filter)
    requests_list = query.order_by(EmergencyRequest.requested_at.desc()).all()

    counts = {
        "new": EmergencyRequest.query.filter_by(status="new").count(),
        "pending": EmergencyRequest.query.filter_by(status="pending").count(),
        "assigned": EmergencyRequest.query.filter_by(status="assigned").count(),
        "completed": EmergencyRequest.query.filter_by(status="completed").count(),
    }

    return render_template(
        "emergency_dashboard.html",
        requests_list=requests_list,
        counts=counts,
        status_filter=status_filter,
        doctors=Doctor.query.join(Doctor.user).filter(User.is_active.is_(True)).all(),
        ambulances=Ambulance.query.all(),
    )


@emergency_bp.route("/emergency/patient-profile/<int:patient_id>")
@login_required
def emergency_patient_profile(patient_id: int):
    """Restricted Emergency Medical Profile access for authorized medical personnel only."""
    if not _can_manage_emergency():
        log_audit("UNAUTHORIZED_EMERGENCY_PROFILE_ACCESS", target_type="patient", target_id=patient_id)
        abort(403)
    patient = Patient.query.get_or_404(patient_id)
    log_audit("EMERGENCY_PROFILE_ACCESSED", target_type="patient", target_id=patient.id)
    return render_template("emergency_patient_profile.html", patient=patient)
