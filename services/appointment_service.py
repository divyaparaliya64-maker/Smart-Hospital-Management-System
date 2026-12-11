import uuid
from datetime import date, datetime, time, timedelta
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from models import (
    db,
    now_local,
    Appointment,
    Availability,
    Doctor,
    DoctorSchedule,
    Payment,
)
from services.notification_service import create_notification, notify_early_slot_open

TREATMENT_CATEGORIES = [
    "Dental Treatment",
    "Skin and Hair Treatment",
    "General Health Checkup",
    "Heart / Cardiac Problem",
    "Eye Problem",
    "Pregnancy / Gynecology",
    "Bone / Joint Problem",
    "Other Medical Problem",
]

ACTIVE_STATUSES = ("pending", "confirmed", "in_progress")


def _add_minutes(t: time, minutes: int) -> time:
    dt = datetime.combine(date.today(), t) + timedelta(minutes=minutes)
    return dt.time()


def _times_overlap(s1: time, e1: time, s2: time, e2: time) -> bool:
    return s1 < e2 and s2 < e1


def compute_doctor_slots(doctor: Doctor, target_date: date) -> dict:
    """
    Calculate real-time slot availability for a doctor on a given date using:
    1. Doctor leave / today availability status
    2. Weekly DoctorSchedule template (working hours, lunch break, slot duration)
    3. Date-specific Availability overrides (leave, unavailable, break, extra_free)
    4. Actual booked Appointment rows in DB
    """
    now = now_local()
    weekday = target_date.weekday()
    sched = DoctorSchedule.query.filter_by(doctor_id=doctor.id, day_of_week=weekday).first()
    overrides = Availability.query.filter_by(doctor_id=doctor.id, target_date=target_date).all()

    full_day_leave = doctor.on_leave or any(
        o.status in ("leave", "unavailable") and o.start_time is None and o.end_time is None
        for o in overrides
    )
    if target_date == now.date() and not doctor.is_available_today:
        full_day_leave = True

    extra_windows = [o for o in overrides if o.status == "extra_free" and o.start_time and o.end_time]
    break_windows = [o for o in overrides if o.status == "break" and o.start_time and o.end_time]
    unavail_windows = [o for o in overrides if o.status in ("unavailable", "leave") and o.start_time and o.end_time]

    if full_day_leave:
        return {
            "doctor_id": doctor.id,
            "date": target_date.isoformat(),
            "is_working": False,
            "status_label": "Unavailable / On Leave",
            "working_hours": "Not Available",
            "lunch_break": "N/A",
            "slots": [],
            "counts": {"available": 0, "booked": 0, "break": 0, "unavailable": 1},
        }

    if (not sched or not sched.is_working) and not extra_windows:
        return {
            "doctor_id": doctor.id,
            "date": target_date.isoformat(),
            "is_working": False,
            "status_label": "Off Duty",
            "working_hours": "Day Off",
            "lunch_break": "N/A",
            "slots": [],
            "counts": {"available": 0, "booked": 0, "break": 0, "unavailable": 0},
        }

    duration = (sched.slot_duration_minutes if sched else None) or doctor.slot_duration_minutes or 20
    windows = []
    if sched and sched.is_working:
        windows.append((sched.start_time, sched.end_time))
    for ew in extra_windows:
        windows.append((ew.start_time, ew.end_time))

    # Fetch booked appointments for this doctor and date
    booked_appts = Appointment.query.filter(
        Appointment.doctor_id == doctor.id,
        Appointment.appointment_date == target_date,
        Appointment.status.in_(ACTIVE_STATUSES),
    ).all()
    booked_map = {a.appointment_time.strftime("%H:%M"): a for a in booked_appts}

    slots = []
    seen_starts = set()
    counts = {"available": 0, "booked": 0, "break": 0, "unavailable": 0}

    for win_start, win_end in windows:
        cursor = datetime.combine(target_date, win_start)
        end_dt = datetime.combine(target_date, win_end)
        while cursor + timedelta(minutes=duration) <= end_dt:
            slot_start = cursor.time()
            slot_end = (cursor + timedelta(minutes=duration)).time()
            key = slot_start.strftime("%H:%M")
            cursor += timedelta(minutes=duration)
            if key in seen_starts:
                continue
            seen_starts.add(key)

            status = "available"
            reason = "Open Slot"

            # Check lunch break
            if sched and sched.lunch_start and sched.lunch_end:
                if _times_overlap(slot_start, slot_end, sched.lunch_start, sched.lunch_end):
                    status = "break"
                    reason = "Lunch Break"

            # Check break overrides
            if status == "available":
                for bw in break_windows:
                    if _times_overlap(slot_start, slot_end, bw.start_time, bw.end_time):
                        status = "break"
                        reason = bw.reason or "Break"
                        break

            # Check unavailable time overrides
            if status == "available":
                for uw in unavail_windows:
                    if _times_overlap(slot_start, slot_end, uw.start_time, uw.end_time):
                        status = "unavailable"
                        reason = uw.reason or "Unavailable"
                        break

            # Check existing booked appointments
            if key in booked_map:
                status = "booked"
                reason = "Booked"

            # Prevent booking past time slots on today's date
            if status == "available" and target_date == now.date() and slot_start <= now.time():
                status = "unavailable"
                reason = "Past Time"

            counts[status] += 1
            slots.append(
                {
                    "time_24": key,
                    "time_label": slot_start.strftime("%I:%M %p"),
                    "end_24": slot_end.strftime("%H:%M"),
                    "end_label": slot_end.strftime("%I:%M %p"),
                    "status": status,
                    "reason": reason,
                }
            )

    slots.sort(key=lambda s: s["time_24"])
    working_hours = (
        f"{sched.start_time.strftime('%I:%M %p')} - {sched.end_time.strftime('%I:%M %p')}"
        if sched and sched.is_working
        else "Extra Free Hours"
    )
    lunch_break = (
        f"{sched.lunch_start.strftime('%I:%M %p')} - {sched.lunch_end.strftime('%I:%M %p')}"
        if sched and sched.lunch_start and sched.lunch_end
        else "None"
    )

    return {
        "doctor_id": doctor.id,
        "date": target_date.isoformat(),
        "is_working": True,
        "status_label": "Available" if counts["available"] > 0 else "Fully Booked",
        "working_hours": working_hours,
        "lunch_break": lunch_break,
        "slots": slots,
        "counts": counts,
    }


def book_appointment(
    patient,
    doctor: Doctor,
    target_date: date,
    slot_time: time,
    treatment_category: str,
    problem_description: str,
) -> tuple[Appointment | None, str | None]:
    """
    Book an appointment with transaction-safe duplicate-slot prevention, lunch/working-hour validation,
    automatic token numbering, invoice generation, and confirmation notification.
    """
    if target_date < now_local().date():
        return None, "Cannot book appointments in the past."
    if treatment_category not in TREATMENT_CATEGORIES:
        return None, "Please select a valid treatment category."
    if not problem_description or not problem_description.strip():
        return None, "Please enter a brief description of your medical concern."

    availability = compute_doctor_slots(doctor, target_date)
    slot_key_24 = slot_time.strftime("%H:%M")
    matching = next((s for s in availability["slots"] if s["time_24"] == slot_key_24), None)
    if not matching:
        return None, "Selected time is outside the doctor's working hours."
    if matching["status"] == "break":
        return None, "Booking is not allowed during the doctor's lunch or break period."
    if matching["status"] == "booked":
        return None, "This slot is already booked. Please choose an available green slot."
    if matching["status"] != "available":
        return None, "This slot is currently unavailable."

    # Check if the same patient already has an appointment at this date and time
    patient_conflict = Appointment.query.filter(
        Appointment.patient_id == patient.id,
        Appointment.appointment_date == target_date,
        Appointment.appointment_time == slot_time,
        Appointment.status.in_(ACTIVE_STATUSES),
    ).first()
    if patient_conflict:
        return None, "You already have an active appointment at this exact date and time."

    sched = DoctorSchedule.query.filter_by(doctor_id=doctor.id, day_of_week=target_date.weekday()).first()
    duration = (sched.slot_duration_minutes if sched else None) or doctor.slot_duration_minutes or 20
    end_time = _add_minutes(slot_time, duration)

    max_token = (
        db.session.query(func.max(Appointment.token_number))
        .filter(Appointment.doctor_id == doctor.id, Appointment.appointment_date == target_date)
        .scalar()
        or 0
    )

    appt_uid = f"APT-{target_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    priority_level = "priority" if patient.membership_tier == "premium" else "normal"

    appt = Appointment(
        appointment_uid=appt_uid,
        patient_id=patient.id,
        doctor_id=doctor.id,
        department_id=doctor.department_id,
        appointment_date=target_date,
        appointment_time=slot_time,
        end_time=end_time,
        treatment_category=treatment_category,
        problem_description=problem_description.strip(),
        token_number=max_token + 1,
        status="confirmed",
        queue_status="waiting",
        priority_level=priority_level,
        active_slot_key=Appointment.make_slot_key(doctor.id, target_date, slot_time),
    )
    db.session.add(appt)

    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return None, "This time slot was just reserved by another patient. Please select another slot."

    # Create consultation invoice
    invoice = Payment(
        invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
        patient_id=patient.id,
        appointment_id=appt.id,
        description=f"Consultation - Dr. {doctor.user.full_name} ({treatment_category})",
        consultation_charge=doctor.consultation_fee,
        treatment_charge=0,
        total_amount=doctor.consultation_fee,
        payment_status="unpaid",
    )
    db.session.add(invoice)

    # Confirmation notification for patient & alert for doctor
    create_notification(
        user_id=patient.user_id,
        title="Appointment Confirmed",
        message=(
            f"Your appointment has been successfully booked. ID: {appt.appointment_uid}, "
            f"Token #{appt.token_number} with Dr. {doctor.user.full_name} on "
            f"{target_date.strftime('%d %b %Y')} at {slot_time.strftime('%I:%M %p')}."
        ),
        notification_type="confirmation",
        related_appointment_id=appt.id,
        commit=False,
    )
    create_notification(
        user_id=doctor.user_id,
        title="New Appointment Booked",
        message=(
            f"New appointment {appt.appointment_uid} (Token #{appt.token_number}) booked for "
            f"{target_date.strftime('%d %b %Y')} at {slot_time.strftime('%I:%M %p')} ({treatment_category})."
        ),
        notification_type="confirmation",
        related_appointment_id=appt.id,
        commit=False,
    )

    db.session.commit()
    return appt, None


def cancel_appointment(appt: Appointment, reason: str, cancelled_by_role: str) -> tuple[bool, str | None]:
    """Cancel an appointment without deleting history and notify eligible patients of the freed slot."""
    if appt.status in ("completed", "cancelled", "rejected"):
        return False, "This appointment can no longer be cancelled."

    appt.status = "cancelled"
    appt.queue_status = "skipped"
    appt.active_slot_key = None
    appt.rejection_or_cancel_reason = reason or f"Cancelled by {cancelled_by_role}"

    create_notification(
        user_id=appt.patient.user_id,
        title="Appointment Cancelled",
        message=(
            f"Appointment {appt.appointment_uid} on {appt.appointment_date.strftime('%d %b %Y')} "
            f"at {appt.appointment_time.strftime('%I:%M %p')} has been cancelled. Reason: {appt.rejection_or_cancel_reason}"
        ),
        notification_type="cancellation",
        related_appointment_id=appt.id,
        commit=False,
    )
    if cancelled_by_role == "patient":
        create_notification(
            user_id=appt.doctor.user_id,
            title="Patient Cancelled Appointment",
            message=f"Appointment {appt.appointment_uid} ({appt.appointment_time.strftime('%I:%M %p')}) was cancelled by the patient.",
            notification_type="cancellation",
            related_appointment_id=appt.id,
            commit=False,
        )

    db.session.commit()

    # Notify patients about the newly opened earlier slot if date >= today
    if appt.appointment_date >= now_local().date():
        notify_early_slot_open(appt.doctor, appt.appointment_date, appt.appointment_time, exclude_patient_id=appt.patient_id)
    return True, None


def reschedule_appointment(appt: Appointment, new_date: date, new_time: time) -> tuple[bool, str | None]:
    """Reschedule an appointment safely, freeing old slot and locking new slot."""
    if appt.status in ("completed", "cancelled", "rejected"):
        return False, "Completed or closed appointments cannot be rescheduled."
    if new_date < now_local().date():
        return False, "Cannot reschedule to a past date."

    availability = compute_doctor_slots(appt.doctor, new_date)
    slot_key_24 = new_time.strftime("%H:%M")
    matching = next((s for s in availability["slots"] if s["time_24"] == slot_key_24), None)
    if not matching or matching["status"] != "available":
        return False, "The requested new slot is not available."

    old_date, old_time = appt.appointment_date, appt.appointment_time
    sched = DoctorSchedule.query.filter_by(doctor_id=appt.doctor_id, day_of_week=new_date.weekday()).first()
    duration = (sched.slot_duration_minutes if sched else None) or appt.doctor.slot_duration_minutes or 20

    # Recompute token if date changed
    if new_date != old_date:
        max_token = (
            db.session.query(func.max(Appointment.token_number))
            .filter(Appointment.doctor_id == appt.doctor_id, Appointment.appointment_date == new_date)
            .scalar()
            or 0
        )
        appt.token_number = max_token + 1

    appt.appointment_date = new_date
    appt.appointment_time = new_time
    appt.end_time = _add_minutes(new_time, duration)
    appt.reminder_sent = False
    appt.active_slot_key = Appointment.make_slot_key(appt.doctor_id, new_date, new_time)

    try:
        db.session.flush()
    except IntegrityError:
        db.session.rollback()
        return False, "That target slot was just booked. Please pick another time."

    create_notification(
        user_id=appt.patient.user_id,
        title="Appointment Rescheduled",
        message=(
            f"Appointment {appt.appointment_uid} moved to {new_date.strftime('%d %b %Y')} "
            f"at {new_time.strftime('%I:%M %p')} (Token #{appt.token_number})."
        ),
        notification_type="reschedule",
        related_appointment_id=appt.id,
        commit=False,
    )
    db.session.commit()

    if old_date >= now_local().date():
        notify_early_slot_open(appt.doctor, old_date, old_time, exclude_patient_id=appt.patient_id)
    return True, None


def get_queue_info(appt: Appointment) -> dict:
    """Calculate live queue position, patients ahead, and estimated wait time from real DB queue."""
    if appt.status in ("completed", "cancelled", "rejected"):
        return {
            "token_number": appt.token_number,
            "queue_position": 0,
            "patients_ahead": 0,
            "estimated_wait_minutes": 0,
            "queue_status": appt.queue_status,
            "appointment_status": appt.status,
        }

    same_day_active = (
        Appointment.query.filter(
            Appointment.doctor_id == appt.doctor_id,
            Appointment.appointment_date == appt.appointment_date,
            Appointment.status.in_(ACTIVE_STATUSES),
            Appointment.queue_status.in_(("waiting", "checked_in", "in_consultation")),
        )
        .order_by(Appointment.appointment_time.asc(), Appointment.token_number.asc())
        .all()
    )

    ahead = 0
    for other in same_day_active:
        if other.id == appt.id:
            break
        ahead += 1

    duration = appt.doctor.slot_duration_minutes or 20
    est_wait = 0 if appt.queue_status == "in_consultation" else ahead * duration
    return {
        "token_number": appt.token_number,
        "queue_position": ahead + 1,
        "patients_ahead": ahead,
        "estimated_wait_minutes": est_wait,
        "queue_status": appt.queue_status,
        "appointment_status": appt.status,
    }
