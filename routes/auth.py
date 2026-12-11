import uuid
from datetime import datetime
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user
from models import db, Patient, Subscription, User
from services.notification_service import create_notification
from services.security import log_audit

auth_bp = Blueprint("auth", __name__)


def _redirect_for_role(role: str):
    if role == "admin":
        return redirect(url_for("admin.dashboard"))
    if role == "doctor":
        return redirect(url_for("doctor.dashboard"))
    return redirect(url_for("patient.dashboard"))


def _handle_login(expected_role: str | None, template_mode: str):
    if current_user.is_authenticated:
        return _redirect_for_role(current_user.role)

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            log_audit("LOGIN_FAILED", details=f"Email={email}, Mode={template_mode}")
            flash("Invalid email or password.", "danger")
            return render_template("login.html", login_mode=template_mode)

        if not user.is_active:
            flash("This account has been deactivated. Contact hospital administration.", "danger")
            return render_template("login.html", login_mode=template_mode)

        # Enforce distinct portals for Patient vs Doctor vs Admin
        if expected_role and user.role != expected_role:
            portal_names = {"patient": "Patient Login", "doctor": "Doctor Login", "admin": "Admin Login"}
            correct_portal = portal_names.get(user.role, "Login")
            flash(f"Please use the {correct_portal} portal for your account role.", "warning")
            return render_template("login.html", login_mode=template_mode)

        login_user(user, remember=remember)
        log_audit("LOGIN_SUCCESS", target_type="user", target_id=user.id, details=f"Role={user.role}")
        flash(f"Welcome back, {user.full_name}!", "success")

        next_url = request.args.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return _redirect_for_role(user.role)

    return render_template("login.html", login_mode=template_mode)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    return _handle_login(expected_role="patient", template_mode="patient")


@auth_bp.route("/doctor/login", methods=["GET", "POST"])
def doctor_login():
    return _handle_login(expected_role="doctor", template_mode="doctor")


@auth_bp.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    return _handle_login(expected_role="admin", template_mode="admin")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return _redirect_for_role(current_user.role)

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")
        dob_str = request.form.get("date_of_birth", "").strip()
        age_val = request.form.get("age", type=int)
        gender = request.form.get("gender", "").strip()
        address = request.form.get("address", "").strip()
        blood_group = request.form.get("blood_group", "").strip()
        emergency_contact_name = request.form.get("emergency_contact_name", "").strip()
        emergency_contact_phone = request.form.get("emergency_contact_phone", "").strip()

        errors = []
        if not all([full_name, email, phone, password, confirm_password, dob_str, gender, address, blood_group, emergency_contact_phone]):
            errors.append("All required fields must be filled.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Password and confirm password do not match.")
        if User.query.filter_by(email=email).first():
            errors.append("An account with this email address already exists.")

        try:
            dob = datetime.strptime(dob_str, "%Y-%m-%d").date()
        except ValueError:
            dob = None
            errors.append("Invalid date of birth.")

        if dob and not age_val:
            today = datetime.today().date()
            age_val = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
        if age_val is not None and (age_val < 0 or age_val > 125):
            errors.append("Please enter a valid age.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template("register.html")

        user = User(full_name=full_name, email=email, phone=phone, role="patient")
        user.set_password(password)
        db.session.add(user)
        db.session.flush()

        patient = Patient(
            user_id=user.id,
            patient_code=f"PAT-{uuid.uuid4().hex[:6].upper()}",
            age=age_val or 0,
            date_of_birth=dob,
            gender=gender,
            address=address,
            blood_group=blood_group,
            emergency_contact_name=emergency_contact_name,
            emergency_contact_phone=emergency_contact_phone,
            membership_tier="free",
        )
        db.session.add(patient)
        db.session.add(Subscription(user_id=user.id, plan_name="free", monthly_fee=0, status="active"))
        db.session.flush()

        create_notification(
            user_id=user.id,
            title="Welcome to CarePulse Smart Hospital",
            message="Your patient account is ready. You can now search doctors and book appointments online.",
            notification_type="system",
            commit=False,
        )
        db.session.commit()
        log_audit("PATIENT_REGISTERED", target_type="patient", target_id=patient.id)

        flash("Registration successful! Please log in to your patient dashboard.", "success")
        return redirect(url_for("auth.login"))

    return render_template("register.html")


@auth_bp.route("/logout")
@login_required
def logout():
    uid = current_user.id
    role = current_user.role
    log_audit("LOGOUT", target_type="user", target_id=uid)
    logout_user()
    flash("You have been safely logged out.", "info")
    if role == "doctor":
        return redirect(url_for("auth.doctor_login"))
    if role == "admin":
        return redirect(url_for("auth.admin_login"))
    return redirect(url_for("auth.login"))
