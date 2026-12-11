from datetime import datetime, timedelta
from flask import current_app
from models import db, now_local, Appointment, Notification, User, Patient


def create_notification(
    user_id: int,
    title: str,
    message: str,
    notification_type: str = "system",
    related_appointment_id: int = None,
    commit: bool = True,
) -> Notification:
    """Store an in-app notification in MySQL and optionally dispatch external channels if configured."""
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        notification_type=notification_type,
        channel="in_app",
        related_appointment_id=related_appointment_id,
    )
    db.session.add(notif)

    # Optional configurable Email / SMS stubs (only active when explicitly configured in .env)
    try:
        if current_app and current_app.config.get("ENABLE_EMAIL_NOTIFICATIONS"):
            _dispatch_optional_email(user_id, title, message)
        if current_app and current_app.config.get("ENABLE_SMS_NOTIFICATIONS"):
            _dispatch_optional_sms(user_id, message)
    except RuntimeError:
        pass

    if commit:
        db.session.commit()
    return notif


def _dispatch_optional_email(user_id: int, title: str, message: str) -> None:
    """Placeholder for optional SMTP delivery when ENABLE_EMAIL_NOTIFICATIONS=true."""
    # Intentionally lightweight for student deployments; extend with smtplib when SMTP credentials are set.
    _ = (user_id, title, message)


def _dispatch_optional_sms(user_id: int, message: str) -> None:
    """Placeholder for optional SMS gateway delivery when ENABLE_SMS_NOTIFICATIONS=true."""
    _ = (user_id, message)


def notify_early_slot_open(doctor, target_date, opened_time, exclude_patient_id: int = None) -> int:
    """Notify eligible patients (Premium first) when an earlier appointment slot opens up."""
    candidates = (
        Appointment.query.join(Patient, Appointment.patient_id == Patient.id)
        .filter(
            Appointment.doctor_id == doctor.id,
            Appointment.appointment_date >= target_date,
            Appointment.status.in_(["pending", "confirmed"]),
        )
        .all()
    )
    notified_users = set()
    # Sort so premium members and later-slot patients on the same day get prioritized
    candidates.sort(
        key=lambda a: (
            0 if a.patient.membership_tier == "premium" else 1,
            a.appointment_date,
            a.appointment_time,
        )
    )
    slot_label = f"{target_date.strftime('%d %b %Y')} at {opened_time.strftime('%I:%M %p')}"
    for appt in candidates:
        if exclude_patient_id and appt.patient_id == exclude_patient_id:
            continue
        if appt.appointment_date == target_date and appt.appointment_time <= opened_time:
            continue
        uid = appt.patient.user_id
        if uid in notified_users:
            continue
        notified_users.add(uid)
        create_notification(
            user_id=uid,
            title="Earlier Appointment Slot Available",
            message=(
                f"An earlier appointment slot is now available with Dr. {doctor.user.full_name} "
                f"on {slot_label}. Visit Find a Doctor or My Appointments to reschedule."
            ),
            notification_type="early_slot",
            related_appointment_id=appt.id,
            commit=False,
        )
    if notified_users:
        db.session.commit()
    return len(notified_users)


def process_due_reminders(app) -> int:
    """Background job: send 10-minute pre-appointment reminders even when browser is closed."""
    with app.app_context():
        now = now_local()
        window_end = now + timedelta(minutes=11)
        today = now.date()
        tomorrow = (now + timedelta(days=1)).date()

        upcoming = Appointment.query.filter(
            Appointment.reminder_sent.is_(False),
            Appointment.status.in_(["confirmed", "pending"]),
            Appointment.appointment_date.in_([today, tomorrow]),
        ).all()

        sent_count = 0
        for appt in upcoming:
            appt_dt = datetime.combine(appt.appointment_date, appt.appointment_time)
            if now <= appt_dt <= window_end:
                appt.reminder_sent = True
                create_notification(
                    user_id=appt.patient.user_id,
                    title="10-Minute Appointment Reminder",
                    message=(
                        f"Your appointment is scheduled in 10 minutes. Please be ready. "
                        f"(Token #{appt.token_number} with Dr. {appt.doctor.user.full_name} "
                        f"at {appt.appointment_time.strftime('%I:%M %p')})"
                    ),
                    notification_type="reminder",
                    related_appointment_id=appt.id,
                    commit=False,
                )
                sent_count += 1
        if sent_count:
            db.session.commit()
        return sent_count
