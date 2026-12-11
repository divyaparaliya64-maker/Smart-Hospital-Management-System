import uuid
from datetime import date, datetime
from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from models import (
    db,
    now_local,
    Appointment,
    Attendance,
    Availability,
    Bed,
    Doctor,
    DoctorSchedule,
    EmergencyRequest,
    LabReport,
    MedicalRecord,
    Notification,
    Patient,
    Prescription,
)
from services.appointment_service import cancel_appointment, compute_doctor_slots
from services.notification_service import create_notification, notify_early_slot_open
from services.security import is_doctor_authorized_for_patient, log_audit, role_required, save_uploaded_file

doctor_bp = Blueprint("doctor", __name__)


@doctor_bp.route("/doctor/dashboard")
@role_required("doctor")
def dashboard():
    doc = current_user.doctor_profile
    today = now_local().date()

    todays_appts = (
        Appointment.query.filter_by(doctor_id=doc.id, appointment_date=today)
        .order_by(Appointment.appointment_time.asc(), Appointment.token_number.asc())
        .all()
    )
    upcoming_appts = (
        Appointment.query.filter(
            Appointment.doctor_id == doc.id,
            Appointment.appointment_date > today,
            Appointment.status.in_(["pending", "confirmed", "in_progress"]),
        )
        .order_by(Appointment.appointment_date.asc(), Appointment.appointment_time.asc())
        .limit(10)
        .all()
    )
    stats = {
        "today_total": len(todays_appts),
        "upcoming": Appointment.query.filter(
            Appointment.doctor_id == doc.id,
            Appointment.appointment_date >= today,
            Appointment.status.in_(["pending", "confirmed", "in_progress"]),
        ).count(),
        "completed": Appointment.query.filter_by(doctor_id=doc.id, status="completed").count(),
        "cancelled": Appointment.query.filter(
            Appointment.doctor_id == doc.id, Appointment.status.in_(["cancelled", "rejected"])
        ).count(),
    }
    today_slots = compute_doctor_slots(doc, today)
    today_attendance = Attendance.query.filter_by(doctor_id=doc.id, attendance_date=today).first()
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(8)
        .all()
    )
    active_queue = [a for a in todays_appts if a.status in ("pending", "confirmed", "in_progress")]

    return render_template(
        "doctor/dashboard.html",
        doctor=doc,
        stats=stats,
        todays_appts=todays_appts,
        upcoming_appts=upcoming_appts,
        active_queue=active_queue,
        today_slots=today_slots,
        today_attendance=today_attendance,
        notifications=notifications,
    )


@doctor_bp.route("/doctor/schedule", methods=["GET", "POST"])
@role_required("doctor")
def schedule():
    doc = current_user.doctor_profile
    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "update_weekly":
            duration = request.form.get("slot_duration_minutes", type=int) or 20
            duration = max(10, min(60, duration))
            doc.slot_duration_minutes = duration

            for dow in range(7):
                is_working = bool(request.form.get(f"working_{dow}"))
                s_str = request.form.get(f"start_{dow}", "09:00")
                e_str = request.form.get(f"end_{dow}", "17:00")
                ls_str = request.form.get(f"lunch_start_{dow}", "")
                le_str = request.form.get(f"lunch_end_{dow}", "")

                s_time = datetime.strptime(s_str, "%H:%M").time()
                e_time = datetime.strptime(e_str, "%H:%M").time()
                ls_time = datetime.strptime(ls_str, "%H:%M").time() if ls_str else None
                le_time = datetime.strptime(le_str, "%H:%M").time() if le_str else None

                sched = DoctorSchedule.query.filter_by(doctor_id=doc.id, day_of_week=dow).first()
                if not sched:
                    sched = DoctorSchedule(doctor_id=doc.id, day_of_week=dow)
                    db.session.add(sched)
                sched.is_working = is_working
                sched.start_time = s_time
                sched.end_time = e_time
                sched.lunch_start = ls_time
                sched.lunch_end = le_time
                sched.slot_duration_minutes = duration

            db.session.commit()
            _notify_schedule_change(doc, "Your doctor's weekly working schedule has been updated.")
            log_audit("DOCTOR_SCHEDULE_UPDATED", target_type="doctor", target_id=doc.id)
            flash("Weekly schedule updated successfully.", "success")
            return redirect(url_for("doctor.schedule"))

        if action == "toggle_today":
            doc.is_available_today = not doc.is_available_today
            db.session.commit()
            state_msg = "Available today" if doc.is_available_today else "Unavailable today"
            _notify_schedule_change(doc, f"Your doctor's availability has changed ({state_msg}).")
            log_audit("DOCTOR_AVAILABILITY_TOGGLED", target_type="doctor", target_id=doc.id, details=state_msg)
            flash(f"Status updated: {state_msg}.", "info")
            return redirect(url_for("doctor.schedule"))

        if action == "add_override":
            t_date_str = request.form.get("target_date", date.today().isoformat())
            ov_status = request.form.get("override_status", "extra_free")
            s_str = request.form.get("start_time", "").strip()
            e_str = request.form.get("end_time", "").strip()
            reason = request.form.get("reason", "").strip()

            try:
                t_date = datetime.strptime(t_date_str, "%Y-%m-%d").date()
                s_time = datetime.strptime(s_str, "%H:%M").time() if s_str else None
                e_time = datetime.strptime(e_str, "%H:%M").time() if e_str else None
            except ValueError:
                flash("Invalid date or time in override form.", "danger")
                return redirect(url_for("doctor.schedule"))

            ov = Availability(
                doctor_id=doc.id,
                target_date=t_date,
                status=ov_status,
                start_time=s_time,
                end_time=e_time,
                reason=reason or ov_status.replace("_", " ").title(),
                created_by=current_user.id,
            )
            db.session.add(ov)
            db.session.commit()

            if ov_status == "extra_free" and s_time:
                notify_early_slot_open(doc, t_date, s_time)
            else:
                _notify_schedule_change(doc, f"Your doctor's availability has changed for {t_date.strftime('%d %b %Y')}.")
            log_audit("DOCTOR_AVAILABILITY_OVERRIDE", target_type="availability", target_id=ov.id, details=f"{t_date} {ov_status}")
            flash("Date availability override saved.", "success")
            return redirect(url_for("doctor.schedule"))

        if action == "delete_override":
            ov_id = request.form.get("override_id", type=int)
            ov = Availability.query.get_or_404(ov_id)
            if ov.doctor_id != doc.id:
                abort(403)
            db.session.delete(ov)
            db.session.commit()
            flash("Override removed.", "info")
            return redirect(url_for("doctor.schedule"))

    schedules = {s.day_of_week: s for s in doc.schedules.all()}
    overrides = Availability.query.filter_by(doctor_id=doc.id).order_by(Availability.target_date.desc()).limit(15).all()
    today_slots = compute_doctor_slots(doc, date.today())
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

    return render_template(
        "doctor/schedule.html",
        doctor=doc,
        schedules=schedules,
        overrides=overrides,
        today_slots=today_slots,
        day_names=day_names,
        today_str=date.today().isoformat(),
    )


def _notify_schedule_change(doctor: Doctor, msg: str) -> None:
    upcoming = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.appointment_date >= now_local().date(),
        Appointment.status.in_(["pending", "confirmed"]),
    ).all()
    seen_users = set()
    for appt in upcoming:
        uid = appt.patient.user_id
        if uid not in seen_users:
            seen_users.add(uid)
            create_notification(
                user_id=uid,
                title="Doctor Schedule Update",
                message=f"Dr. {doctor.user.full_name}: {msg}",
                notification_type="schedule_update",
                related_appointment_id=appt.id,
                commit=False,
            )
    if seen_users:
        db.session.commit()


@doctor_bp.route("/doctor/appointments")
@role_required("doctor")
def appointments():
    doc = current_user.doctor_profile
    status_filter = request.args.get("status", "").strip()
    query = Appointment.query.filter_by(doctor_id=doc.id)
    if status_filter:
        query = query.filter_by(status=status_filter)
    appts = query.order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.asc()).all()
    return render_template("doctor/appointments.html", doctor=doc, appointments=appts, status_filter=status_filter)


@doctor_bp.route("/doctor/appointments/<int:appt_id>/action", methods=["POST"])
@role_required("doctor")
def appointment_action(appt_id: int):
    doc = current_user.doctor_profile
    appt = Appointment.query.get_or_404(appt_id)
    if appt.doctor_id != doc.id and not doc.has_delegated("can_manage_appointments"):
        abort(403)

    action = request.form.get("action", "")
    reason = request.form.get("reason", "").strip()

    if action == "accept":
        appt.status = "confirmed"
        create_notification(
            user_id=appt.patient.user_id,
            title="Appointment Accepted",
            message=f"Dr. {appt.doctor.user.full_name} confirmed your appointment {appt.appointment_uid}.",
            notification_type="confirmation",
            related_appointment_id=appt.id,
            commit=False,
        )
        db.session.commit()
        flash("Appointment confirmed.", "success")
    elif action == "reject":
        if not reason:
            flash("Please provide a rejection reason.", "warning")
            return redirect(request.referrer or url_for("doctor.appointments"))
        appt.status = "rejected"
        appt.queue_status = "skipped"
        appt.active_slot_key = None
        appt.rejection_or_cancel_reason = reason
        create_notification(
            user_id=appt.patient.user_id,
            title="Appointment Rejected",
            message=f"Appointment {appt.appointment_uid} was rejected. Reason: {reason}",
            notification_type="cancellation",
            related_appointment_id=appt.id,
            commit=False,
        )
        db.session.commit()
        notify_early_slot_open(appt.doctor, appt.appointment_date, appt.appointment_time, exclude_patient_id=appt.patient_id)
        flash("Appointment rejected and slot freed.", "info")
    elif action == "cancel":
        cancel_appointment(appt, reason or "Doctor unavailable", "doctor")
        flash("Appointment cancelled and slot freed.", "info")
    elif action == "complete":
        appt.status = "completed"
        appt.queue_status = "completed"
        db.session.commit()
        flash(f"Appointment {appt.appointment_uid} marked as Completed.", "success")
    elif action in ("checked_in", "in_consultation", "waiting", "skipped"):
        appt.queue_status = action
        if action == "in_consultation":
            appt.status = "in_progress"
        db.session.commit()
        flash(f"Token #{appt.token_number} queue status updated to {action.replace('_', ' ').title()}.", "info")

    log_audit("DOCTOR_APPOINTMENT_ACTION", target_type="appointment", target_id=appt.id, details=f"Action={action}")
    return redirect(request.referrer or url_for("doctor.appointments"))


@doctor_bp.route("/doctor/patients/<int:patient_id>", methods=["GET", "POST"])
@role_required("doctor")
def patient_record(patient_id: int):
    doc = current_user.doctor_profile
    if not is_doctor_authorized_for_patient(doc, patient_id):
        log_audit("UNAUTHORIZED_PATIENT_RECORD_ACCESS", target_type="patient", target_id=patient_id)
        abort(403)

    patient = Patient.query.get_or_404(patient_id)
    if request.method == "POST":
        title = request.form.get("record_title", "").strip()
        treatment_details = request.form.get("treatment_details", "").strip()
        doctor_notes = request.form.get("doctor_notes", "").strip()
        appt_id = request.form.get("appointment_id", type=int)

        if not title or not treatment_details:
            flash("Record title and treatment details are required.", "danger")
            return redirect(url_for("doctor.patient_record", patient_id=patient_id))

        rel_path = None
        file = request.files.get("report_file")
        if file and file.filename:
            try:
                rel_path = save_uploaded_file(
                    file,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_EXTENSIONS"],
                    subfolder="medical_reports",
                )
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("doctor.patient_record", patient_id=patient_id))

        rec = MedicalRecord(
            patient_id=patient.id,
            doctor_id=doc.id,
            appointment_id=appt_id,
            record_title=title,
            treatment_details=treatment_details,
            doctor_notes=doctor_notes,
            report_file_path=rel_path,
            record_date=date.today(),
        )
        db.session.add(rec)
        db.session.commit()
        log_audit("DOCTOR_ADDED_MEDICAL_RECORD", target_type="medical_record", target_id=rec.id)
        flash("Medical record saved.", "success")
        return redirect(url_for("doctor.patient_record", patient_id=patient_id))

    log_audit("DOCTOR_VIEWED_PATIENT_RECORD", target_type="patient", target_id=patient.id)
    appts = Appointment.query.filter_by(patient_id=patient.id, doctor_id=doc.id).order_by(Appointment.appointment_date.desc()).all()
    records = MedicalRecord.query.filter_by(patient_id=patient.id).order_by(MedicalRecord.record_date.desc()).all()
    prescriptions = Prescription.query.filter_by(patient_id=patient.id).order_by(Prescription.prescribed_date.desc()).all()
    lab_reports = LabReport.query.filter_by(patient_id=patient.id).order_by(LabReport.booked_date.desc()).all()

    return render_template(
        "doctor/patient_record.html",
        doctor=doc,
        patient=patient,
        appointments=appts,
        records=records,
        prescriptions=prescriptions,
        lab_reports=lab_reports,
    )


@doctor_bp.route("/doctor/prescriptions", methods=["GET", "POST"])
@role_required("doctor")
def prescriptions():
    doc = current_user.doctor_profile
    if request.method == "POST":
        patient_id = request.form.get("patient_id", type=int)
        appt_id = request.form.get("appointment_id", type=int)
        diagnosis = request.form.get("diagnosis", "").strip()
        medicines = request.form.get("medicines", "").strip()
        instructions = request.form.get("instructions", "").strip()
        follow_up_str = request.form.get("follow_up_date", "").strip()

        if not patient_id or not is_doctor_authorized_for_patient(doc, patient_id):
            abort(403)
        if not diagnosis or not medicines:
            flash("Diagnosis and medicines are required.", "danger")
            return redirect(url_for("doctor.prescriptions"))

        follow_up = None
        if follow_up_str:
            try:
                follow_up = datetime.strptime(follow_up_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        rx = Prescription(
            prescription_uid=f"RX-{uuid.uuid4().hex[:6].upper()}",
            patient_id=patient_id,
            doctor_id=doc.id,
            appointment_id=appt_id,
            diagnosis=diagnosis,
            medicines=medicines,
            instructions=instructions,
            follow_up_date=follow_up,
            prescribed_date=date.today(),
        )
        db.session.add(rx)
        pat = Patient.query.get(patient_id)
        if pat:
            create_notification(
                user_id=pat.user_id,
                title="New Digital Prescription Issued",
                message=f"Dr. {doc.user.full_name} issued prescription {rx.prescription_uid} for {diagnosis}.",
                notification_type="system",
                related_appointment_id=appt_id,
                commit=False,
            )
        db.session.commit()
        log_audit("PRESCRIPTION_CREATED", target_type="prescription", target_id=rx.id, details=rx.prescription_uid)
        flash(f"Digital prescription {rx.prescription_uid} saved.", "success")
        return redirect(url_for("doctor.prescriptions"))

    # Authorized patients for this doctor
    patient_ids = {a.patient_id for a in Appointment.query.filter_by(doctor_id=doc.id).all()}
    authorized_patients = Patient.query.filter(Patient.id.in_(patient_ids)).all() if patient_ids else []
    recent_rx = Prescription.query.filter_by(doctor_id=doc.id).order_by(Prescription.prescribed_date.desc()).all()
    preselect_patient_id = request.args.get("patient_id", type=int)

    return render_template(
        "doctor/prescriptions.html",
        doctor=doc,
        authorized_patients=authorized_patients,
        prescriptions=recent_rx,
        preselect_patient_id=preselect_patient_id,
    )


@doctor_bp.route("/doctor/attendance", methods=["GET", "POST"])
@role_required("doctor")
def attendance():
    doc = current_user.doctor_profile
    today = now_local().date()
    record = Attendance.query.filter_by(doctor_id=doc.id, attendance_date=today).first()

    if request.method == "POST":
        action = request.form.get("action", "")
        now = now_local()

        if action == "check_in":
            if not record:
                record = Attendance(doctor_id=doc.id, attendance_date=today, check_in=now, status="present")
                db.session.add(record)
            else:
                record.check_in = record.check_in or now
                record.status = "present"
            doc.is_available_today = True
            doc.on_leave = False
            db.session.commit()
            log_audit("DOCTOR_CHECK_IN", target_type="attendance", target_id=record.id)
            flash(f"Checked in at {now.strftime('%I:%M %p')}.", "success")

        elif action == "check_out":
            if record and record.check_in:
                record.check_out = now
                hours = round((now - record.check_in).total_seconds() / 3600.0, 2)
                record.working_hours = max(0, hours)
                record.status = "checked_out"
                db.session.commit()
                log_audit("DOCTOR_CHECK_OUT", target_type="attendance", target_id=record.id)
                flash(f"Checked out. Total working hours today: {record.working_hours} hrs.", "info")
            else:
                flash("Please check in first before checking out.", "warning")

        elif action == "request_leave":
            leave_date_str = request.form.get("leave_date", today.isoformat())
            leave_reason = request.form.get("leave_reason", "").strip() or "Personal / Medical Leave"
            try:
                leave_date = datetime.strptime(leave_date_str, "%Y-%m-%d").date()
            except ValueError:
                leave_date = today

            att = Attendance.query.filter_by(doctor_id=doc.id, attendance_date=leave_date).first()
            if not att:
                att = Attendance(doctor_id=doc.id, attendance_date=leave_date)
                db.session.add(att)
            att.status = "on_leave"
            att.leave_reason = leave_reason

            db.session.add(
                Availability(
                    doctor_id=doc.id,
                    target_date=leave_date,
                    status="leave",
                    reason=leave_reason,
                    created_by=current_user.id,
                )
            )
            if leave_date == today:
                doc.on_leave = True
                doc.is_available_today = False
            db.session.commit()
            _notify_schedule_change(doc, f"Doctor will be on leave on {leave_date.strftime('%d %b %Y')} ({leave_reason}).")
            log_audit("DOCTOR_LEAVE_REQUESTED", target_type="attendance", target_id=att.id, details=f"{leave_date}: {leave_reason}")
            flash(f"Leave recorded for {leave_date.strftime('%d %b %Y')}.", "info")

        return redirect(url_for("doctor.attendance"))

    history = Attendance.query.filter_by(doctor_id=doc.id).order_by(Attendance.attendance_date.desc()).limit(20).all()
    return render_template("doctor/attendance.html", doctor=doc, today_record=record, history=history, today_str=today.isoformat())


@doctor_bp.route("/doctor/delegated", methods=["GET", "POST"])
@role_required("doctor")
def delegated_panel():
    doc = current_user.doctor_profile
    perms = doc.delegated_permissions or {}
    if not any(perms.values()):
        flash("No delegated Admin permissions are currently assigned to your account.", "warning")
        return redirect(url_for("doctor.dashboard"))

    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "toggle_dept_doc_avail" and doc.has_delegated("can_manage_dept_slots"):
            target_doc_id = request.form.get("target_doctor_id", type=int)
            target_doc = Doctor.query.get_or_404(target_doc_id)
            if target_doc.department_id == doc.department_id:
                target_doc.is_available_today = not target_doc.is_available_today
                db.session.commit()
                log_audit("DELEGATED_DEPT_AVAILABILITY_UPDATE", target_type="doctor", target_id=target_doc.id)
                flash(f"Updated availability for Dr. {target_doc.user.full_name}.", "success")

        elif action == "bed_release" and doc.has_delegated("can_manage_beds"):
            bed_id = request.form.get("bed_id", type=int)
            bed = Bed.query.get_or_404(bed_id)
            bed.status = "available"
            bed.patient_id = None
            bed.admitted_at = None
            db.session.commit()
            log_audit("DELEGATED_BED_RELEASE", target_type="bed", target_id=bed.id)
            flash(f"Bed {bed.bed_number} released.", "info")

        return redirect(url_for("doctor.delegated_panel"))

    dept_doctors = Doctor.query.filter_by(department_id=doc.department_id).all() if doc.has_delegated("can_manage_dept_slots") else []
    dept_appts = (
        Appointment.query.filter_by(department_id=doc.department_id)
        .order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.asc())
        .limit(20)
        .all()
        if doc.has_delegated("can_manage_appointments")
        else []
    )
    emergencies = (
        EmergencyRequest.query.order_by(EmergencyRequest.requested_at.desc()).limit(15).all()
        if doc.has_delegated("can_handle_emergencies")
        else []
    )
    beds = Bed.query.order_by(Bed.bed_number.asc()).all() if doc.has_delegated("can_manage_beds") else []

    return render_template(
        "doctor/delegated.html",
        doctor=doc,
        perms=perms,
        dept_doctors=dept_doctors,
        dept_appts=dept_appts,
        emergencies=emergencies,
        beds=beds,
    )
