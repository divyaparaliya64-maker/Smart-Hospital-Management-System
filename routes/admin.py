import os
import uuid
from datetime import date, datetime, time, timedelta
from flask import Blueprint, current_app, flash, redirect, render_template, request, send_from_directory, url_for
from models import (
    db,
    now_local,
    Appointment,
    AuditLog,
    Bed,
    Department,
    DischargeSummary,
    Doctor,
    DoctorSchedule,
    EmergencyRequest,
    Inventory,
    LabReport,
    Patient,
    Payment,
    Staff,
    Subscription,
    User,
)
from services.appointment_service import cancel_appointment
from services.backup_service import create_json_backup, list_backups
from services.notification_service import create_notification
from services.security import log_audit, role_required, save_uploaded_file

admin_bp = Blueprint("admin", __name__)


@admin_bp.route("/admin/dashboard")
@role_required("admin")
def dashboard():
    today = now_local().date()
    stats = {
        "total_patients": Patient.query.count(),
        "total_doctors": Doctor.query.count(),
        "total_appointments": Appointment.query.count(),
        "todays_appointments": Appointment.query.filter_by(appointment_date=today).count(),
        "pending_appointments": Appointment.query.filter_by(status="pending").count(),
        "confirmed_appointments": Appointment.query.filter_by(status="confirmed").count(),
        "completed_appointments": Appointment.query.filter_by(status="completed").count(),
        "cancelled_appointments": Appointment.query.filter(Appointment.status.in_(["cancelled", "rejected"])).count(),
        "emergency_requests": EmergencyRequest.query.filter(EmergencyRequest.status != "completed").count(),
        "available_beds": Bed.query.filter_by(status="available").count(),
        "total_beds": Bed.query.count(),
    }

    departments = Department.query.order_by(Department.name.asc()).all()
    dept_stats = []
    for d in departments:
        dept_stats.append(
            {
                "name": d.name,
                "doctors": Doctor.query.filter_by(department_id=d.id).count(),
                "appointments": Appointment.query.filter_by(department_id=d.id).count(),
            }
        )

    recent_appts = Appointment.query.order_by(Appointment.created_at.desc()).limit(6).all()
    recent_emergencies = EmergencyRequest.query.order_by(EmergencyRequest.requested_at.desc()).limit(5).all()
    low_stock_count = Inventory.query.filter(Inventory.quantity <= Inventory.reorder_level).count()

    return render_template(
        "admin/dashboard.html",
        stats=stats,
        dept_stats=dept_stats,
        recent_appts=recent_appts,
        recent_emergencies=recent_emergencies,
        low_stock_count=low_stock_count,
    )


@admin_bp.route("/admin/doctors", methods=["GET", "POST"])
@role_required("admin")
def doctors():
    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "add_doctor":
            full_name = request.form.get("full_name", "").strip()
            email = request.form.get("email", "").strip().lower()
            phone = request.form.get("phone", "").strip()
            password = request.form.get("password", "").strip()
            dept_id = request.form.get("department_id", type=int)
            specialization = request.form.get("specialization", "").strip()
            qualification = request.form.get("qualification", "").strip()
            experience = request.form.get("experience_years", type=int) or 1
            fee = request.form.get("consultation_fee", type=float) or 500
            room = request.form.get("room_number", "").strip()
            working_days = [int(x) for x in request.form.getlist("working_days")]

            if not all([full_name, email, phone, password, dept_id, specialization, qualification]):
                flash("Please fill all required doctor fields.", "danger")
                return redirect(url_for("admin.doctors"))
            if User.query.filter_by(email=email).first():
                flash("Email is already registered.", "danger")
                return redirect(url_for("admin.doctors"))

            user = User(full_name=full_name, email=email, phone=phone, role="doctor")
            user.set_password(password)
            db.session.add(user)
            db.session.flush()

            doc = Doctor(
                user_id=user.id,
                department_id=dept_id,
                doctor_code=f"DOC-{uuid.uuid4().hex[:5].upper()}",
                specialization=specialization,
                qualification=qualification,
                experience_years=experience,
                consultation_fee=fee,
                room_number=room or "OPD-1",
                delegated_permissions={},
            )
            db.session.add(doc)
            db.session.flush()

            for dow in range(7):
                db.session.add(
                    DoctorSchedule(
                        doctor_id=doc.id,
                        day_of_week=dow,
                        is_working=(dow in working_days) if working_days else (dow < 5),
                        start_time=time(9, 0),
                        end_time=time(17, 0),
                        lunch_start=time(13, 0),
                        lunch_end=time(14, 0),
                        slot_duration_minutes=20,
                    )
                )
            db.session.commit()
            log_audit("ADMIN_ADDED_DOCTOR", target_type="doctor", target_id=doc.id, details=full_name)
            flash(f"Dr. {full_name} added successfully.", "success")
            return redirect(url_for("admin.doctors"))

        if action == "update_doctor":
            doc_id = request.form.get("doctor_id", type=int)
            doc = Doctor.query.get_or_404(doc_id)
            doc.department_id = request.form.get("department_id", type=int) or doc.department_id
            doc.specialization = request.form.get("specialization", "").strip() or doc.specialization
            doc.room_number = request.form.get("room_number", "").strip() or doc.room_number
            doc.consultation_fee = request.form.get("consultation_fee", type=float) or doc.consultation_fee
            doc.is_available_today = bool(request.form.get("is_available_today"))
            doc.on_leave = bool(request.form.get("on_leave"))
            doc.delegated_permissions = {
                "can_manage_appointments": bool(request.form.get("perm_appointments")),
                "can_update_schedules": bool(request.form.get("perm_schedules")),
                "can_manage_dept_slots": bool(request.form.get("perm_dept_slots")),
                "can_handle_emergencies": bool(request.form.get("perm_emergencies")),
                "can_manage_beds": bool(request.form.get("perm_beds")),
            }
            db.session.commit()
            log_audit("ADMIN_UPDATED_DOCTOR", target_type="doctor", target_id=doc.id)
            flash(f"Updated Dr. {doc.user.full_name}.", "success")
            return redirect(url_for("admin.doctors"))

        if action == "toggle_active":
            doc_id = request.form.get("doctor_id", type=int)
            doc = Doctor.query.get_or_404(doc_id)
            doc.user.is_active = not doc.user.is_active
            db.session.commit()
            log_audit("ADMIN_TOGGLED_DOCTOR_ACTIVE", target_type="doctor", target_id=doc.id, details=str(doc.user.is_active))
            flash(f"Dr. {doc.user.full_name} status changed.", "info")
            return redirect(url_for("admin.doctors"))

    all_doctors = Doctor.query.join(Doctor.user).order_by(User.full_name.asc()).all()
    departments = Department.query.filter_by(is_active=True).order_by(Department.name.asc()).all()
    return render_template("admin/doctors.html", doctors=all_doctors, departments=departments)


@admin_bp.route("/admin/patients", methods=["GET", "POST"])
@role_required("admin")
def patients():
    if request.method == "POST":
        action = request.form.get("action", "")
        pat_id = request.form.get("patient_id", type=int)
        pat = Patient.query.get_or_404(pat_id)

        if action == "toggle_active":
            pat.user.is_active = not pat.user.is_active
            db.session.commit()
            log_audit("ADMIN_TOGGLED_PATIENT", target_type="patient", target_id=pat.id, details=str(pat.user.is_active))
            flash(f"Patient {pat.user.full_name} account status updated.", "info")
        elif action == "update_patient":
            pat.user.full_name = request.form.get("full_name", "").strip() or pat.user.full_name
            pat.user.phone = request.form.get("phone", "").strip() or pat.user.phone
            pat.blood_group = request.form.get("blood_group", "").strip() or pat.blood_group
            pat.address = request.form.get("address", "").strip() or pat.address
            pat.emergency_contact_phone = request.form.get("emergency_contact_phone", "").strip() or pat.emergency_contact_phone
            db.session.commit()
            log_audit("ADMIN_UPDATED_PATIENT", target_type="patient", target_id=pat.id)
            flash("Patient details updated.", "success")
        return redirect(url_for("admin.patients"))

    q = request.args.get("q", "").strip()
    query = Patient.query.join(Patient.user)
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            db.or_(
                User.full_name.ilike(like_q),
                User.email.ilike(like_q),
                Patient.patient_code.ilike(like_q),
            )
        )
    all_patients = query.order_by(Patient.id.desc()).all()
    return render_template("admin/patients.html", patients=all_patients, q=q)


@admin_bp.route("/admin/appointments", methods=["GET", "POST"])
@role_required("admin")
def appointments():
    if request.method == "POST":
        appt_id = request.form.get("appointment_id", type=int)
        action = request.form.get("action", "")
        reason = request.form.get("reason", "").strip()
        appt = Appointment.query.get_or_404(appt_id)

        if action == "approve":
            appt.status = "confirmed"
            db.session.commit()
            create_notification(appt.patient.user_id, "Appointment Approved", f"Appointment {appt.appointment_uid} approved by Admin.", "confirmation", appt.id)
            flash("Appointment approved.", "success")
        elif action == "reject":
            appt.status = "rejected"
            appt.queue_status = "skipped"
            appt.active_slot_key = None
            appt.rejection_or_cancel_reason = reason or "Rejected by Administration"
            db.session.commit()
            create_notification(appt.patient.user_id, "Appointment Rejected", f"Appointment {appt.appointment_uid} rejected: {appt.rejection_or_cancel_reason}", "cancellation", appt.id)
            flash("Appointment rejected.", "info")
        elif action == "cancel":
            cancel_appointment(appt, reason or "Cancelled by Admin", "admin")
            flash("Appointment cancelled.", "info")
        elif action == "complete":
            appt.status = "completed"
            appt.queue_status = "completed"
            db.session.commit()
            flash("Appointment marked completed.", "success")

        log_audit("ADMIN_APPOINTMENT_ACTION", target_type="appointment", target_id=appt.id, details=action)
        return redirect(url_for("admin.appointments"))

    f_date = request.args.get("date", "").strip()
    f_doc = request.args.get("doctor_id", type=int)
    f_dept = request.args.get("department_id", type=int)
    f_status = request.args.get("status", "").strip()

    query = Appointment.query
    if f_date:
        try:
            query = query.filter_by(appointment_date=datetime.strptime(f_date, "%Y-%m-%d").date())
        except ValueError:
            pass
    if f_doc:
        query = query.filter_by(doctor_id=f_doc)
    if f_dept:
        query = query.filter_by(department_id=f_dept)
    if f_status:
        query = query.filter_by(status=f_status)

    appts = query.order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.asc()).all()
    return render_template(
        "admin/appointments.html",
        appointments=appts,
        doctors=Doctor.query.all(),
        departments=Department.query.all(),
        filters={"date": f_date, "doctor_id": f_doc, "department_id": f_dept, "status": f_status},
    )


@admin_bp.route("/admin/departments", methods=["GET", "POST"])
@role_required("admin")
def departments():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add":
            name = request.form.get("name", "").strip()
            code = request.form.get("code", "").strip().upper()
            head = request.form.get("head_name", "").strip()
            loc = request.form.get("floor_location", "").strip()
            desc = request.form.get("description", "").strip()
            if name and code:
                d = Department(name=name, code=code, head_name=head, floor_location=loc, description=desc)
                db.session.add(d)
                db.session.commit()
                log_audit("ADMIN_ADDED_DEPARTMENT", target_type="department", target_id=d.id, details=name)
                flash(f"Department {name} created.", "success")
        elif action == "toggle":
            dept_id = request.form.get("department_id", type=int)
            d = Department.query.get_or_404(dept_id)
            d.is_active = not d.is_active
            db.session.commit()
            flash(f"Department {d.name} updated.", "info")
        return redirect(url_for("admin.departments"))

    all_depts = Department.query.order_by(Department.id.asc()).all()
    return render_template("admin/departments.html", departments=all_depts)


@admin_bp.route("/admin/staff", methods=["GET", "POST"])
@role_required("admin")
def staff():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add":
            full_name = request.form.get("full_name", "").strip()
            staff_role = request.form.get("staff_role", "Receptionist")
            dept_id = request.form.get("department_id", type=int)
            phone = request.form.get("phone", "").strip()
            email = request.form.get("email", "").strip()
            shift = request.form.get("shift", "Morning")
            if full_name and phone and email:
                s = Staff(
                    staff_code=f"STF-{uuid.uuid4().hex[:5].upper()}",
                    full_name=full_name,
                    staff_role=staff_role,
                    department_id=dept_id,
                    phone=phone,
                    email=email,
                    shift=shift,
                    permissions={"desk_access": True},
                )
                db.session.add(s)
                db.session.commit()
                log_audit("ADMIN_ADDED_STAFF", target_type="staff", target_id=s.id, details=full_name)
                flash(f"Staff member {full_name} added.", "success")
        elif action == "toggle":
            sid = request.form.get("staff_id", type=int)
            s = Staff.query.get_or_404(sid)
            s.is_active = not s.is_active
            db.session.commit()
            flash("Staff status updated.", "info")
        return redirect(url_for("admin.staff"))

    staff_list = Staff.query.order_by(Staff.id.desc()).all()
    departments = Department.query.filter_by(is_active=True).all()
    return render_template("admin/staff.html", staff_list=staff_list, departments=departments)


@admin_bp.route("/admin/beds", methods=["GET", "POST"])
@role_required("admin")
def beds():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add_bed":
            bnum = request.form.get("bed_number", "").strip()
            ward = request.form.get("ward_name", "").strip()
            btype = request.form.get("bed_type", "General")
            dept_id = request.form.get("department_id", type=int)
            if bnum and ward:
                db.session.add(Bed(bed_number=bnum, ward_name=ward, bed_type=btype, department_id=dept_id))
                db.session.commit()
                flash(f"Bed {bnum} added.", "success")
        elif action == "assign":
            bed = Bed.query.get_or_404(request.form.get("bed_id", type=int))
            pat_id = request.form.get("patient_id", type=int)
            bed.patient_id = pat_id
            bed.status = "occupied"
            bed.admitted_at = now_local()
            db.session.commit()
            log_audit("ADMIN_BED_ASSIGNED", target_type="bed", target_id=bed.id, details=f"Patient={pat_id}")
            flash(f"Bed {bed.bed_number} assigned.", "success")
        elif action == "release":
            bed = Bed.query.get_or_404(request.form.get("bed_id", type=int))
            bed.patient_id = None
            bed.status = "available"
            bed.admitted_at = None
            db.session.commit()
            flash(f"Bed {bed.bed_number} is now available.", "info")
        elif action == "maintenance":
            bed = Bed.query.get_or_404(request.form.get("bed_id", type=int))
            bed.patient_id = None
            bed.status = "maintenance" if bed.status != "maintenance" else "available"
            db.session.commit()
            flash("Bed maintenance status toggled.", "info")
        return redirect(url_for("admin.beds"))

    return render_template(
        "admin/beds.html",
        beds=Bed.query.order_by(Bed.bed_number.asc()).all(),
        patients=Patient.query.all(),
        departments=Department.query.all(),
    )


@admin_bp.route("/admin/labs", methods=["GET", "POST"])
@role_required("admin")
def labs():
    if request.method == "POST":
        lab_id = request.form.get("lab_id", type=int)
        lab = LabReport.query.get_or_404(lab_id)
        lab.status = request.form.get("status", lab.status)
        lab.result_summary = request.form.get("result_summary", "").strip() or lab.result_summary
        if lab.status == "completed":
            lab.completed_at = now_local()
        file = request.files.get("report_file")
        if file and file.filename:
            try:
                lab.report_file_path = save_uploaded_file(
                    file,
                    current_app.config["UPLOAD_FOLDER"],
                    current_app.config["ALLOWED_EXTENSIONS"],
                    subfolder="lab_reports",
                )
            except ValueError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("admin.labs"))
        db.session.commit()
        create_notification(
            lab.patient.user_id,
            f"Lab Test Update ({lab.lab_uid})",
            f"Your lab test '{lab.test_name}' status is now: {lab.status.replace('_', ' ').title()}.",
            "system",
        )
        flash("Lab test updated.", "success")
        return redirect(url_for("admin.labs"))

    return render_template("admin/labs.html", lab_reports=LabReport.query.order_by(LabReport.created_at.desc()).all())


@admin_bp.route("/admin/inventory", methods=["GET", "POST"])
@role_required("admin")
def inventory():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "add":
            name = request.form.get("item_name", "").strip()
            cat = request.form.get("category", "Medicine")
            qty = request.form.get("quantity", type=int) or 0
            reorder = request.form.get("reorder_level", type=int) or 20
            unit = request.form.get("unit", "Units")
            exp_str = request.form.get("expiry_date", "").strip()
            sup = request.form.get("supplier", "").strip()
            exp_date = datetime.strptime(exp_str, "%Y-%m-%d").date() if exp_str else None
            if name:
                item = Inventory(
                    item_code=f"INV-{uuid.uuid4().hex[:5].upper()}",
                    item_name=name,
                    category=cat,
                    quantity=qty,
                    reorder_level=reorder,
                    unit=unit,
                    expiry_date=exp_date,
                    supplier=sup,
                )
                db.session.add(item)
                db.session.commit()
                flash(f"Added {name} to inventory.", "success")
        elif action == "adjust":
            item = Inventory.query.get_or_404(request.form.get("item_id", type=int))
            delta = request.form.get("delta", type=int) or 0
            item.quantity = max(0, item.quantity + delta)
            db.session.commit()
            flash(f"Updated stock for {item.item_name}: {item.quantity} {item.unit}.", "info")
        return redirect(url_for("admin.inventory"))

    items = Inventory.query.order_by(Inventory.quantity.asc()).all()
    today = date.today()
    expiring_soon = [i for i in items if i.expiry_date and i.expiry_date <= today + timedelta(days=90)]
    return render_template("admin/inventory.html", items=items, expiring_soon=expiring_soon, today=today)


@admin_bp.route("/admin/billing", methods=["GET", "POST"])
@role_required("admin")
def billing():
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "create_bill":
            pat_id = request.form.get("patient_id", type=int)
            desc = request.form.get("description", "").strip()
            consult = request.form.get("consultation_charge", type=float) or 0
            treat = request.form.get("treatment_charge", type=float) or 0
            if pat_id and desc:
                pay = Payment(
                    invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
                    patient_id=pat_id,
                    description=desc,
                    consultation_charge=consult,
                    treatment_charge=treat,
                    total_amount=consult + treat,
                    payment_status="unpaid",
                )
                db.session.add(pay)
                db.session.commit()
                flash(f"Invoice {pay.invoice_number} created.", "success")
        elif action == "mark_paid":
            pay = Payment.query.get_or_404(request.form.get("payment_id", type=int))
            pay.payment_status = "paid"
            pay.paid_at = now_local()
            db.session.commit()
            flash(f"Invoice {pay.invoice_number} marked paid.", "success")
        elif action == "create_discharge":
            pat_id = request.form.get("patient_id", type=int)
            doc_id = request.form.get("doctor_id", type=int)
            adm_str = request.form.get("admission_date", date.today().isoformat())
            dis_str = request.form.get("discharge_date", date.today().isoformat())
            diag = request.form.get("diagnosis", "").strip()
            summary = request.form.get("treatment_summary", "").strip()
            rx_text = request.form.get("discharge_prescriptions", "").strip()
            fu_str = request.form.get("follow_up_date", "").strip()
            if pat_id and doc_id and diag and summary:
                ds = DischargeSummary(
                    discharge_uid=f"DIS-{uuid.uuid4().hex[:6].upper()}",
                    patient_id=pat_id,
                    doctor_id=doc_id,
                    admission_date=datetime.strptime(adm_str, "%Y-%m-%d").date(),
                    discharge_date=datetime.strptime(dis_str, "%Y-%m-%d").date(),
                    diagnosis=diag,
                    treatment_summary=summary,
                    discharge_prescriptions=rx_text,
                    follow_up_date=datetime.strptime(fu_str, "%Y-%m-%d").date() if fu_str else None,
                )
                db.session.add(ds)
                db.session.commit()
                flash(f"Discharge summary {ds.discharge_uid} generated.", "success")
        return redirect(url_for("admin.billing"))

    return render_template(
        "admin/billing.html",
        payments=Payment.query.order_by(Payment.created_at.desc()).all(),
        discharges=DischargeSummary.query.order_by(DischargeSummary.created_at.desc()).all(),
        patients=Patient.query.all(),
        doctors=Doctor.query.all(),
        today_str=date.today().isoformat(),
    )


@admin_bp.route("/admin/subscriptions", methods=["GET", "POST"])
@role_required("admin")
def subscriptions():
    if request.method == "POST":
        pat_id = request.form.get("patient_id", type=int)
        plan = request.form.get("plan_name", "free")
        pat = Patient.query.get_or_404(pat_id)
        if plan in ("free", "premium"):
            Subscription.query.filter_by(user_id=pat.user_id, status="active").update({"status": "cancelled"})
            pat.membership_tier = plan
            db.session.add(
                Subscription(
                    user_id=pat.user_id,
                    plan_name=plan,
                    monthly_fee=499 if plan == "premium" else 0,
                    status="active",
                    payment_reference="ADMIN-MANAGED",
                )
            )
            db.session.commit()
            log_audit("ADMIN_CHANGED_SUBSCRIPTION", target_type="patient", target_id=pat.id, details=plan)
            flash(f"Updated {pat.user.full_name} to {plan.title()} plan.", "success")
        return redirect(url_for("admin.subscriptions"))

    return render_template(
        "admin/subscriptions.html",
        patients=Patient.query.all(),
        subscriptions=Subscription.query.order_by(Subscription.started_at.desc()).limit(30).all(),
    )


@admin_bp.route("/admin/rbac-audit", methods=["GET", "POST"])
@role_required("admin")
def rbac_audit():
    backup_dir = current_app.config["BACKUP_FOLDER"]
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "create_backup":
            fname, counts = create_json_backup(backup_dir)
            log_audit("DATABASE_BACKUP_CREATED", details=f"File={fname}, Tables={len(counts)}")
            flash(f"Database backup '{fname}' created across {len(counts)} tables.", "success")
            return redirect(url_for("admin.rbac_audit"))

    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(100).all()
    backups = list_backups(backup_dir)
    return render_template("admin/rbac_audit.html", logs=logs, backups=backups)


@admin_bp.route("/admin/backups/<path:filename>")
@role_required("admin")
def download_backup(filename: str):
    log_audit("DATABASE_BACKUP_DOWNLOADED", details=filename)
    return send_from_directory(current_app.config["BACKUP_FOLDER"], filename, as_attachment=True)
