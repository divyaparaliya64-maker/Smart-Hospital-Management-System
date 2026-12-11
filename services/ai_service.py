from datetime import date
from models import Department, Doctor, Appointment
from services.appointment_service import compute_doctor_slots

DISCLAIMER = (
    "Note: This AI Hospital Assistant provides scheduling guidance and hospital information only. "
    "It does not diagnose medical conditions, prescribe medicines, or replace emergency medical care."
)

KEYWORD_DEPARTMENT_MAP = {
    "Dental": ["tooth", "teeth", "gum", "dental", "cavity", "jaw", "braces", "pain in tooth"],
    "Dermatology": ["skin", "rash", "acne", "hair", "itch", "eczema", "allergy", "scalp", "pimple"],
    "Cardiology": ["heart", "chest", "cardiac", "bp", "blood pressure", "palpitation", "pulse"],
    "Gynecology": ["pregnant", "pregnancy", "maternity", "period", "gynec", "prenatal", "women"],
    "Ophthalmology": ["eye", "vision", "blur", "glasses", "cataract", "red eye"],
    "Orthopedics": ["bone", "joint", "knee", "fracture", "back pain", "spine", "shoulder", "sprain"],
    "Emergency": ["accident", "bleeding", "unconscious", "severe", "trauma", "emergency", "breathing"],
    "General Medicine": ["fever", "cold", "cough", "checkup", "headache", "flu", "weakness", "general"],
}


def assist_query(user_message: str) -> dict:
    """Modular AI-ready hospital assistant endpoint (rule-based now, pluggable LLM-ready interface)."""
    msg = (user_message or "").strip().lower()
    if not msg:
        return {
            "reply": "Hello! Ask me about departments, finding a doctor, hospital hours, waiting times, or emergency help.",
            "suggested_department": None,
            "recommended_doctors": [],
            "disclaimer": DISCLAIMER,
        }

    # Emergency keyword safety check first
    if any(w in msg for w in ["accident", "heart attack", "severe chest", "unconscious", "heavy bleeding", "emergency"]):
        return {
            "reply": (
                "If this is a medical emergency, please immediately visit our 24/7 Emergency Center or click "
                "the Emergency Assistance button (Hotline: 108 / +91-1800-911-0108)."
            ),
            "suggested_department": "Emergency",
            "recommended_doctors": [],
            "disclaimer": DISCLAIMER,
        }

    matched_dept = None
    for dept_name, keywords in KEYWORD_DEPARTMENT_MAP.items():
        if dept_name.lower() in msg or any(kw in msg for kw in keywords):
            matched_dept = dept_name
            break

    if not matched_dept and any(w in msg for w in ["hour", "open", "timing", "24/7", "time"]):
        return {
            "reply": (
                "CarePulse Smart Hospital operates 24 hours a day, 7 days a week for emergency and inpatient care. "
                "Individual doctors follow their own department schedules—check Doctor Availability for real-time green slots."
            ),
            "suggested_department": None,
            "recommended_doctors": [],
            "disclaimer": DISCLAIMER,
        }

    if not matched_dept:
        matched_dept = "General Medicine"

    dept = Department.query.filter(Department.name.ilike(f"%{matched_dept}%")).first()
    doctors = []
    if dept:
        today = date.today()
        for doc in Doctor.query.filter_by(department_id=dept.id).all():
            slots_info = compute_doctor_slots(doc, today)
            active_today = Appointment.query.filter(
                Appointment.doctor_id == doc.id,
                Appointment.appointment_date == today,
                Appointment.status.in_(("pending", "confirmed", "in_progress")),
            ).count()
            doctors.append(
                {
                    "id": doc.id,
                    "name": f"Dr. {doc.user.full_name}",
                    "specialization": doc.specialization,
                    "working_days": doc.working_days_display(),
                    "available_slots_today": slots_info["counts"]["available"],
                    "estimated_wait_min": active_today * (doc.slot_duration_minutes or 20),
                }
            )

    reply = (
        f"Based on your query, the **{matched_dept}** department may be suitable. "
        f"Here are our available specialists and today's estimated slot availability:"
    )
    return {
        "reply": reply,
        "suggested_department": matched_dept,
        "recommended_doctors": doctors,
        "disclaimer": DISCLAIMER,
    }
