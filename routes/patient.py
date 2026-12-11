import os
import uuid
from datetime import date, datetime, timedelta
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from models import (
    db,
    now_local,
    Appointment,
    DischargeSummary,
    Doctor,
    Feedback,
    LabReport,
    MedicalRecord,
    Notification,
    Payment,
    Prescription,
    Subscription,
    User,
)
from services.appointment_service import get_queue_info
from services.notification_service import create_notification
from services.security import is_doctor_authorized_for_patient, log_audit, role_required, save_uploaded_file

patient_bp = Blueprint("patient", __name__)


@patient_bp.route("/patient/dashboard")
@role_required("patient")
def dashboard():
    pat = current_user.patient_profile
    today = now_local().date()

    upcoming = (
        Appointment.query.filter(
            Appointment.patient_id == pat.id,
            Appointment.appointment_date >= today,
            Appointment.status.in_(["pending", "confirmed", "in_progress"]),
        )
        .order_by(Appointment.appointment_date.asc(), Appointment.appointment_time.asc())
        .all()
    )
    previous = (
        Appointment.query.filter(
            Appointment.patient_id == pat.id,
            db.or_(
                Appointment.appointment_date < today,
                Appointment.status.in_(["completed", "cancelled", "rejected"]),
            ),
        )
        .order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc())
        .limit(5)
        .all()
    )
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(8)
        .all()
    )
    doctors = Doctor.query.join(Doctor.user).filter(User.is_active.is_(True)).limit(6).all()

    next_appt_queue = get_queue_info(upcoming[0]) if upcoming else None
    unpaid_count = Payment.query.filter_by(patient_id=pat.id, payment_status="unpaid").count()

    return render_template(
        "patient/dashboard.html",
        patient=pat,
        upcoming=upcoming,
        previous=previous,
        notifications=notifications,
        doctors=doctors,
        next_appt_queue=next_appt_queue,
        unpaid_count=unpaid_count,
    )


@patient_bp.route("/patient/appointments")
@role_required("patient")
def appointments():
    pat = current_user.patient_profile
    all_appts = (
        Appointment.query.filter_by(patient_id=pat.id)
        .order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc())
        .all()
    )
    queue_map = {a.id: get_queue_info(a) for a in all_appts if a.status in ("pending", "confirmed", "in_progress")}
    return render_template("patient/appointments.html", appointments=all_appts, queue_map=queue_map, today_str=date.today().isoformat())


@patient_bp.route("/patient/medical-history", methods=["GET", "POST"])
@role_required("patient")
def medical_history():
    pat = current_user.patient_profile

    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "update_emergency_profile":
            pat.allergies = request.form.get("allergies", "").strip()
            pat.existing_conditions = request.form.get("existing_conditions", "").strip()
            pat.current_medications = request.form.get("current_medications", "").strip()
            pat.emergency_notes = request.form.get("emergency_notes", "").strip()
            pat.emergency_contact_name = request.form.get("emergency_contact_name", "").strip()
            new_emg_phone = request.form.get("emergency_contact_phone", "").strip()
            if new_emg_phone:
                pat.emergency_contact_phone = new_emg_phone
            db.session.commit()
            log_audit("PATIENT_UPDATED_EMERGENCY_PROFILE", target_type="patient", target_id=pat.id)
            flash("Emergency medical profile updated securely.", "success")
            return redirect(url_for("patient.medical_history"))

        if action == "upload_report":
            title = request.form.get("record_title", "").strip() or "Patient Uploaded Medical Report"
            details = request.form.get("treatment_details", "").strip() or "Self-uploaded historical medical document."
            rec_date_str = request.form.get("record_date", date.today().isoformat())
            try:
                rec_date = datetime.strptime(rec_date_str, "%Y-%m-%d").date()
            except ValueError:
                rec_date = date.today()

            file = request.files.get("report_file")
            try:
                rel_path = save_uploaded_file(
                    file,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_EXTENSIONS"],
                    subfolder="medical_reports",
                )
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("patient.medical_history"))

            if not rel_path:
                flash("Please choose a PDF or image file to upload.", "warning")
                return redirect(url_for("patient.medical_history"))

            rec = MedicalRecord(
                patient_id=pat.id,
                record_title=title,
                treatment_details=details,
                report_file_path=rel_path,
                record_date=rec_date,
            )
            db.session.add(rec)
            db.session.commit()
            log_audit("PATIENT_UPLOADED_REPORT", target_type="medical_record", target_id=rec.id)
            flash("Medical report uploaded and encrypted in your personal records.", "success")
            return redirect(url_for("patient.medical_history"))

    records = MedicalRecord.query.filter_by(patient_id=pat.id).order_by(MedicalRecord.record_date.desc()).all()
    prescriptions = Prescription.query.filter_by(patient_id=pat.id).order_by(Prescription.prescribed_date.desc()).all()
    lab_reports = LabReport.query.filter_by(patient_id=pat.id).order_by(LabReport.booked_date.desc()).all()
    discharges = DischargeSummary.query.filter_by(patient_id=pat.id).order_by(DischargeSummary.discharge_date.desc()).all()
    past_appts = Appointment.query.filter_by(patient_id=pat.id).order_by(Appointment.appointment_date.desc()).all()

    return render_template(
        "patient/medical_history.html",
        patient=pat,
        records=records,
        prescriptions=prescriptions,
        lab_reports=lab_reports,
        discharges=discharges,
        past_appts=past_appts,
        today_str=date.today().isoformat(),
    )


@patient_bp.route("/patient/lab-book", methods=["POST"])
@role_required("patient")
def book_lab():
    pat = current_user.patient_profile
    test_name = request.form.get("test_name", "").strip()
    test_category = request.form.get("test_category", "Pathology").strip()
    test_details = request.form.get("test_details", "").strip()
    booked_str = request.form.get("booked_date", date.today().isoformat())
    try:
        booked_date = datetime.strptime(booked_str, "%Y-%m-%d").date()
    except ValueError:
        booked_date = date.today()

    if not test_name:
        flash("Please specify a lab test name.", "danger")
        return redirect(url_for("patient.medical_history"))

    lab = LabReport(
        lab_uid=f"LAB-{uuid.uuid4().hex[:6].upper()}",
        patient_id=pat.id,
        test_name=test_name,
        test_category=test_category,
        test_details=test_details,
        status="booked",
        booked_date=booked_date,
    )
    db.session.add(lab)
    db.session.commit()
    log_audit("LAB_TEST_BOOKED", target_type="lab_report", target_id=lab.id, details=test_name)
    flash(f"Lab test {lab.lab_uid} ({test_name}) booked for {booked_date.strftime('%d %b %Y')}.", "success")
    return redirect(url_for("patient.medical_history"))


@patient_bp.route("/patient/membership", methods=["GET", "POST"])
@role_required("patient")
def membership():
    pat = current_user.patient_profile
    if request.method == "POST":
        target_plan = request.form.get("plan_name", "free").strip().lower()
        if target_plan not in ("free", "premium"):
            flash("Invalid plan selected.", "danger")
            return redirect(url_for("patient.membership"))

        # Deactivate previous active subscriptions
        Subscription.query.filter_by(user_id=current_user.id, status="active").update({"status": "cancelled"})

        if target_plan == "premium":
            pat.membership_tier = "premium"
            sub = Subscription(
                user_id=current_user.id,
                plan_name="premium",
                monthly_fee=499,
                status="active",
                payment_reference=f"DEMO-{uuid.uuid4().hex[:8].upper()}",
                expires_at=now_local() + timedelta(days=30),
            )
            create_notification(
                user_id=current_user.id,
                title="Premium Membership Activated (Demo)",
                message="You now enjoy priority booking convenience, early slot alerts, and advanced dashboard insights.",
                notification_type="system",
                commit=False,
            )
        else:
            pat.membership_tier = "free"
            sub = Subscription(user_id=current_user.id, plan_name="free", monthly_fee=0, status="active")

        db.session.add(sub)
        db.session.commit()
        log_audit("SUBSCRIPTION_CHANGED", target_type="subscription", target_id=sub.id, details=f"Plan={target_plan}")
        flash(f"Membership updated to {target_plan.title()} plan.", "success")
        return redirect(url_for("patient.membership"))

    history = Subscription.query.filter_by(user_id=current_user.id).order_by(Subscription.started_at.desc()).all()
    return render_template("patient/membership.html", patient=pat, history=history, payment_gateway_enabled=current_app.config.get("PAYMENT_GATEWAY_ENABLED", False))


@patient_bp.route("/patient/billing", methods=["GET", "POST"])
@role_required("patient")
def billing():
    pat = current_user.patient_profile
    if request.method == "POST":
        pay_id = request.form.get("payment_id", type=int)
        method = request.form.get("payment_method", "UPI (Demo)")
        inv = Payment.query.get_or_404(pay_id)
        if inv.patient_id != pat.id:
            abort(403)
        if inv.payment_status == "paid":
            flash("This invoice is already paid.", "info")
        else:
            inv.payment_status = "paid"
            inv.payment_method = method
            inv.paid_at = now_local()
            db.session.commit()
            log_audit("INVOICE_PAID_DEMO", target_type="payment", target_id=inv.id, details=inv.invoice_number)
            flash(f"Invoice {inv.invoice_number} marked as Paid ({method}).", "success")
        return redirect(url_for("patient.billing"))

    invoices = Payment.query.filter_by(patient_id=pat.id).order_by(Payment.created_at.desc()).all()
    return render_template("patient/billing.html", invoices=invoices, payment_gateway_enabled=current_app.config.get("PAYMENT_GATEWAY_ENABLED", False))


@patient_bp.route("/patient/feedback/<int:appt_id>", methods=["POST"])
@role_required("patient")
def submit_feedback(appt_id: int):
    pat = current_user.patient_profile
    appt = Appointment.query.get_or_404(appt_id)
    if appt.patient_id != pat.id:
        abort(403)
    if appt.status != "completed":
        flash("Feedback can only be submitted after appointment completion.", "warning")
        return redirect(url_for("patient.appointments"))
    if Feedback.query.filter_by(appointment_id=appt.id).first():
        flash("You have already submitted feedback for this appointment.", "info")
        return redirect(url_for("patient.appointments"))

    rating = request.form.get("rating", type=int) or 5
    rating = max(1, min(5, rating))
    comments = request.form.get("comments", "").strip()

    fb = Feedback(appointment_id=appt.id, patient_id=pat.id, doctor_id=appt.doctor_id, rating=rating, comments=comments)
    db.session.add(fb)
    db.session.commit()
    flash("Thank you for your feedback!", "success")
    return redirect(url_for("patient.appointments"))


@patient_bp.route("/uploads/medical-record/<int:record_id>")
@login_required
def download_medical_record(record_id: int):
    rec = MedicalRecord.query.get_or_404(record_id)
    if not rec.report_file_path:
        abort(404)

    allowed = False
    if current_user.role == "admin":
        allowed = True
    elif current_user.role == "patient" and current_user.patient_profile and rec.patient_id == current_user.patient_profile.id:
        allowed = True
    elif current_user.role == "doctor" and is_doctor_authorized_for_patient(current_user.doctor_profile, rec.patient_id):
        allowed = True

    if not allowed:
        abort(403)

    log_audit("MEDICAL_FILE_ACCESSED", target_type="medical_record", target_id=rec.id)
    directory = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.dirname(rec.report_file_path))
    filename = os.path.basename(rec.report_file_path)
    return send_from_directory(directory, filename, as_attachment=False)


@patient_bp.route("/uploads/lab-report/<int:lab_id>")
@login_required
def download_lab_report(lab_id: int):
    lab = LabReport.query.get_or_404(lab_id)
    if not lab.report_file_path:
        abort(404)

    allowed = (
        current_user.role == "admin"
        or (current_user.role == "patient" and current_user.patient_profile and lab.patient_id == current_user.patient_profile.id)
        or (current_user.role == "doctor" and is_doctor_authorized_for_patient(current_user.doctor_profile, lab.patient_id))
    )
    if not allowed:
        abort(403)

    log_audit("LAB_FILE_ACCESSED", target_type="lab_report", target_id=lab.id)
    directory = os.path.join(current_app.config["UPLOAD_FOLDER"], os.path.dirname(lab.report_file_path))
    filename = os.path.basename(lab.report_file_path)
    return send_from_directory(directory, filename, as_attachment=False)
