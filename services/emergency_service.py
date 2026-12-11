import uuid
from flask import current_app
from models import db, Ambulance, EmergencyRequest, User, Doctor
from services.notification_service import create_notification

EMERGENCY_CATEGORIES = [
    "Accident Emergency",
    "Pregnancy / Maternity Emergency",
    "Heart Emergency",
    "Other Medical Emergency",
]


def create_emergency_request(
    patient_id: int | None,
    patient_name: str,
    contact_number: str,
    emergency_category: str,
    current_location: str,
    description: str,
    emergency_contact: str,
    request_ambulance: bool = False,
) -> tuple[EmergencyRequest | None, str | None]:
    """Create emergency request, optionally assign simulated ambulance tracking, and alert staff."""
    if emergency_category not in EMERGENCY_CATEGORIES:
        return None, "Please select a valid emergency category."

    req_uid = f"EMG-{uuid.uuid4().hex[:6].upper()}"
    assigned_ambulance = None
    dispatch_mode = "simulated"

    try:
        external_api = current_app.config.get("AMBULANCE_DISPATCH_API_URL", "")
    except RuntimeError:
        external_api = ""

    if request_ambulance:
        assigned_ambulance = Ambulance.query.filter_by(status="available").first()
        if assigned_ambulance:
            if external_api:
                dispatch_mode = "external_api"
            else:
                # Simulated student workflow: mark ambulance pending/dispatched in local tracking
                dispatch_mode = "simulated"
                assigned_ambulance.status = "dispatched"
                assigned_ambulance.current_location = f"En route (Simulated) -> {current_location[:80]}"

    emg = EmergencyRequest(
        request_uid=req_uid,
        patient_id=patient_id,
        patient_name=patient_name.strip(),
        contact_number=contact_number.strip(),
        emergency_category=emergency_category,
        current_location=current_location.strip(),
        description=description.strip(),
        emergency_contact=emergency_contact.strip(),
        ambulance_requested=request_ambulance,
        ambulance_id=assigned_ambulance.id if assigned_ambulance else None,
        ambulance_dispatch_mode=dispatch_mode,
        status="new",
    )
    db.session.add(emg)
    db.session.flush()

    # Alert all admins and emergency doctors
    admins = User.query.filter_by(role="admin", is_active=True).all()
    for admin_u in admins:
        create_notification(
            user_id=admin_u.id,
            title=f"EMERGENCY ALERT: {emergency_category}",
            message=f"{req_uid} | {patient_name} at {current_location}. Contact: {contact_number}.",
            notification_type="emergency",
            commit=False,
        )

    emg_doctors = Doctor.query.filter_by(is_available_today=True, on_leave=False).all()
    for doc in emg_doctors:
        if doc.has_delegated("can_handle_emergencies") or "Emergency" in (doc.department.name if doc.department else ""):
            create_notification(
                user_id=doc.user_id,
                title=f"Emergency Dispatch Alert ({req_uid})",
                message=f"{emergency_category}: {patient_name} at {current_location}.",
                notification_type="emergency",
                commit=False,
            )

    db.session.commit()
    return emg, None
