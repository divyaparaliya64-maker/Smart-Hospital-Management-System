import os
from datetime import date, datetime
from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from models import db, ContactMessage, Department, Doctor, DoctorSchedule, User
from services.ai_service import assist_query
from services.appointment_service import compute_doctor_slots

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
def home():
    departments = Department.query.filter_by(is_active=True).order_by(Department.id.asc()).all()
    doctors = Doctor.query.join(Doctor.user).filter(User.is_active.is_(True)).all()
    today = date.today()
    doctor_previews = []
    for doc in doctors[:6]:
        slots_info = compute_doctor_slots(doc, today)
        doctor_previews.append(
            {
                "doctor": doc,
                "availability": slots_info,
            }
        )
    return render_template(
        "home.html",
        departments=departments,
        doctor_previews=doctor_previews,
        today_str=today.isoformat(),
    )


@main_bp.route("/about")
def about():
    dept_count = Department.query.filter_by(is_active=True).count()
    doc_count = Doctor.query.count()
    return render_template("about.html", dept_count=dept_count, doc_count=doc_count)


@main_bp.route("/services")
def services():
    return render_template("services.html")


@main_bp.route("/departments")
def departments():
    depts = Department.query.filter_by(is_active=True).order_by(Department.name.asc()).all()
    return render_template("departments.html", departments=depts)


@main_bp.route("/find-doctor")
def find_doctor():
    q = request.args.get("q", "").strip()
    dept_id = request.args.get("department_id", type=int)
    day_of_week = request.args.get("day_of_week", type=int)
    timing = request.args.get("timing", "").strip().lower()

    query = Doctor.query.join(Doctor.user).filter(User.is_active.is_(True))
    if dept_id:
        query = query.filter(Doctor.department_id == dept_id)
    if q:
        like_q = f"%{q}%"
        query = query.filter(
            db.or_(
                Doctor.specialization.ilike(like_q),
                User.full_name.ilike(like_q),
            )
        )

    doctors = query.all()
    filtered = []
    today = date.today()
    for doc in doctors:
        if day_of_week is not None:
            sched = DoctorSchedule.query.filter_by(doctor_id=doc.id, day_of_week=day_of_week, is_working=True).first()
            if not sched:
                continue
        if timing:
            working_scheds = DoctorSchedule.query.filter_by(doctor_id=doc.id, is_working=True).all()
            if timing == "morning" and not any(s.start_time.hour < 12 for s in working_scheds):
                continue
            if timing == "afternoon" and not any(s.start_time.hour <= 15 and s.end_time.hour >= 13 for s in working_scheds):
                continue
            if timing == "evening" and not any(s.end_time.hour >= 17 for s in working_scheds):
                continue

        filtered.append({"doctor": doc, "today_slots": compute_doctor_slots(doc, today)})

    depts = Department.query.filter_by(is_active=True).order_by(Department.name.asc()).all()
    return render_template(
        "find_doctor.html",
        doctor_cards=filtered,
        departments=depts,
        filters={"q": q, "department_id": dept_id, "day_of_week": day_of_week, "timing": timing},
    )


@main_bp.route("/availability")
def doctor_availability():
    date_str = request.args.get("date", date.today().isoformat())
    dept_id = request.args.get("department_id", type=int)
    try:
        target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        target_date = date.today()

    query = Doctor.query.join(Doctor.user).filter(User.is_active.is_(True))
    if dept_id:
        query = query.filter(Doctor.department_id == dept_id)
    doctors = query.all()

    availability_list = [
        {"doctor": doc, "info": compute_doctor_slots(doc, target_date)}
        for doc in doctors
    ]
    depts = Department.query.filter_by(is_active=True).order_by(Department.name.asc()).all()
    return render_template(
        "availability.html",
        availability_list=availability_list,
        selected_date=target_date.isoformat(),
        selected_dept=dept_id,
        departments=depts,
    )


@main_bp.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        phone = request.form.get("phone", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        if not name or not email or not subject or not message:
            flash("Please complete all required fields.", "danger")
        else:
            msg = ContactMessage(name=name, email=email, phone=phone, subject=subject, message=message)
            db.session.add(msg)
            db.session.commit()
            flash("Thank you for contacting CarePulse Smart Hospital. Our team will respond shortly.", "success")
            return redirect(url_for("main.contact"))
    return render_template("contact.html")


@main_bp.route("/api/ai/assistant", methods=["POST"])
def ai_assistant():
    data = request.get_json(silent=True) or {}
    query_text = data.get("message", "")
    return jsonify(assist_query(query_text))


@main_bp.route("/manifest.json")
def pwa_manifest():
    return send_from_directory(os.path.join(current_app.root_path, "static"), "manifest.json", mimetype="application/manifest+json")


@main_bp.route("/service-worker.js")
def pwa_service_worker():
    sw_dir = os.path.join(current_app.root_path, "instance")
    return send_from_directory(sw_dir, "service-worker.js", mimetype="application/javascript")
