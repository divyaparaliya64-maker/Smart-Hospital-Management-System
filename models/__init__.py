from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def now_local() -> datetime:
    """Return local server wall-clock datetime (naive) for consistent scheduling and reminders."""
    return datetime.now()


from models.user import User, Staff, Subscription, AuditLog  # noqa: E402, F401
from models.doctor import Department, Doctor, DoctorSchedule, Availability, Attendance  # noqa: E402, F401
from models.patient import Patient, Payment, LabReport, Feedback, DischargeSummary  # noqa: E402, F401
from models.appointment import Appointment, Notification, EmergencyRequest, Ambulance  # noqa: E402, F401
from models.medical_record import MedicalRecord, Prescription, Bed, Inventory, ContactMessage  # noqa: E402, F401
