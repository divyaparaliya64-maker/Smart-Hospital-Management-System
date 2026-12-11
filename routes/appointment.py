from datetime import date, datetime
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from models import db, Appointment, Doctor, Notification
from services.appointment_service import (
    TREATMENT_CATEGORIES,
    book_appointment,
    cancel_appointment,
    compute_doctor_slots,
    get_queue_info,
    reschedule_appointment,
)
from services.security import log_audit, role_required

appointment_bp = Blueprint("appointment", __name__)


@appointment_bp.route("/api/doctors/<int:doctor_id>/slots")
def api_doctor_slots(doctor_id: int):
    doctor = Doctor.query.get_or_404(doctor_id)
    date_str = request.args.get("date", date.today().isoformat())
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "Invalid date format"}), 400
    return jsonify(compute_doctor_slots(doctor, target_date))


@appointment_bp.route("/appointments/book/<int:doctor_id>", methods=["GET", "POST"])
@role_required("patient")
def book(doctor_id: int):
    doctor = Doctor.query.get_or_404(doctor_id)
    selected_date_str = request.args.get("date") or request.form.get("appointment_date") or date.today().isoformat()
    try:
        selected_date = datetime.strptime(selected_date_str, "%Y-%m-%d").date()
    except ValueError:
        selected_date = date.today()

    if request.method == "POST":
        slot_time_str = request.form.get("appointment_time", "").strip()
        treatment_category = request.form.get("treatment_category", "").strip()
        problem_description = request.form.get("problem_description", "").strip()

        try:
            slot_time = datetime.strptime(slot_time_str, "%H:%M").time()
        except ValueError:
            flash("Please choose a valid time slot.", "danger")
            return redirect(url_for("appointment.book", doctor_id=doctor.id, date=selected_date.isoformat()))

        appt, error = book_appointment(
            patient=current_user.patient_profile,
            doctor=doctor,
            target_date=selected_date,
            slot_time=slot_time,
            treatment_category=treatment_category,
            problem_description=problem_description,
        )
        if error:
            flash(error, "danger")
            return redirect(url_for("appointment.book", doctor_id=doctor.id, date=selected_date.isoformat()))

        log_audit("APPOINTMENT_BOOKED", target_type="appointment", target_id=appt.id, details=appt.appointment_uid)
        flash(
            f"Appointment confirmed! ID: {appt.appointment_uid} | Token #{appt.token_number}",
            "success",
        )
        return redirect(url_for("appointment.confirmation", appt_id=appt.id))

    slots_info = compute_doctor_slots(doctor, selected_date)
    return render_template(
        "patient/book_appointment.html",
        doctor=doctor,
        selected_date=selected_date.isoformat(),
        today_str=date.today().isoformat(),
        slots_info=slots_info,
        treatments=TREATMENT_CATEGORIES,
    )


@appointment_bp.route("/appointments/<int:appt_id>/confirmation")
@role_required("patient")
def confirmation(appt_id: int):
    appt = Appointment.query.get_or_404(appt_id)
    if appt.patient_id != current_user.patient_profile.id:
        abort(403)
    queue_info = get_queue_info(appt)
    return render_template("patient/booking_confirmation.html", appt=appt, queue_info=queue_info)


@appointment_bp.route("/appointments/<int:appt_id>/cancel", methods=["POST"])
@login_required
def cancel(appt_id: int):
    appt = Appointment.query.get_or_404(appt_id)
    reason = request.form.get("reason", "").strip() or "Schedule conflict"

    authorized = False
    if current_user.role == "admin":
        authorized = True
    elif current_user.role == "patient" and current_user.patient_profile and appt.patient_id == current_user.patient_profile.id:
        authorized = True
    elif current_user.role == "doctor" and current_user.doctor_profile:
        if appt.doctor_id == current_user.doctor_profile.id or current_user.doctor_profile.has_delegated("can_manage_appointments"):
            authorized = True

    if not authorized:
        abort(403)

    ok, err = cancel_appointment(appt, reason, current_user.role)
    if not ok:
        flash(err, "danger")
    else:
        log_audit("APPOINTMENT_CANCELLED", target_type="appointment", target_id=appt.id, details=reason)
        flash(f"Appointment {appt.appointment_uid} cancelled. Slot is now open for other patients.", "info")

    if current_user.role == "admin":
        return redirect(url_for("admin.appointments"))
    if current_user.role == "doctor":
        return redirect(url_for("doctor.appointments"))
    return redirect(url_for("patient.appointments"))


@appointment_bp.route("/appointments/<int:appt_id>/reschedule", methods=["POST"])
@login_required
def reschedule(appt_id: int):
    appt = Appointment.query.get_or_404(appt_id)
    authorized = (
        current_user.role == "admin"
        or (current_user.role == "patient" and current_user.patient_profile and appt.patient_id == current_user.patient_profile.id)
        or (current_user.role == "doctor" and current_user.doctor_profile and (appt.doctor_id == current_user.doctor_profile.id or current_user.doctor_profile.has_delegated("can_manage_appointments")))
    )
    if not authorized:
        abort(403)

    new_date_str = request.form.get("new_date", "").strip()
    new_time_str = request.form.get("new_time", "").strip()
    try:
        new_date = datetime.strptime(new_date_str, "%Y-%m-%d").date()
        new_time = datetime.strptime(new_time_str, "%H:%M").time()
    except ValueError:
        flash("Invalid date or time selected for rescheduling.", "danger")
        return redirect(request.referrer or url_for("main.home"))

    ok, err = reschedule_appointment(appt, new_date, new_time)
    if not ok:
        flash(err, "danger")
    else:
        log_audit("APPOINTMENT_RESCHEDULED", target_type="appointment", target_id=appt.id, details=f"{new_date} {new_time}")
        flash(f"Appointment {appt.appointment_uid} rescheduled to {new_date.strftime('%d %b %Y')} at {new_time.strftime('%I:%M %p')}.", "success")
    return redirect(request.referrer or url_for("main.home"))


@appointment_bp.route("/api/appointments/<int:appt_id>/queue")
@login_required
def api_queue(appt_id: int):
    appt = Appointment.query.get_or_404(appt_id)
    if current_user.role == "patient" and appt.patient_id != current_user.patient_profile.id:
        abort(403)
    if current_user.role == "doctor" and appt.doctor_id != current_user.doctor_profile.id and not current_user.doctor_profile.has_delegated("can_manage_appointments"):
        abort(403)
    return jsonify(get_queue_info(appt))


@appointment_bp.route("/api/notifications")
@login_required
def api_notifications():
    items = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(15)
        .all()
    )
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return jsonify(
        {
            "unread_count": unread_count,
            "notifications": [
                {
                    "id": n.id,
                    "title": n.title,
                    "message": n.message,
                    "type": n.notification_type,
                    "is_read": n.is_read,
                    "created_at": n.created_at.strftime("%d %b, %I:%M %p"),
                }
                for n in items
            ],
        }
    )


@appointment_bp.route("/notifications/<int:notif_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notif_id: int):
    notif = Notification.query.get_or_404(notif_id)
    if notif.user_id != current_user.id:
        abort(403)
    notif.is_read = True
    db.session.commit()
    if request.is_json:
        return jsonify({"ok": True})
    return redirect(request.referrer or url_for("main.home"))


@appointment_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    flash("All notifications marked as read.", "info")
    return redirect(request.referrer or url_for("main.home"))
