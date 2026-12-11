import json
import os
from datetime import date, datetime, time
from models import (
    db,
    now_local,
    User,
    Patient,
    Doctor,
    Department,
    Appointment,
    DoctorSchedule,
    Availability,
    MedicalRecord,
    Prescription,
    EmergencyRequest,
    Ambulance,
    Notification,
    Payment,
    Subscription,
    Staff,
    Bed,
    LabReport,
    Inventory,
    Attendance,
    AuditLog,
    Feedback,
    DischargeSummary,
)

BACKUP_MODELS = [
    ("departments", Department),
    ("users", User),
    ("patients", Patient),
    ("doctors", Doctor),
    ("doctor_schedules", DoctorSchedule),
    ("availability", Availability),
    ("appointments", Appointment),
    ("medical_records", MedicalRecord),
    ("prescriptions", Prescription),
    ("ambulances", Ambulance),
    ("emergency_requests", EmergencyRequest),
    ("notifications", Notification),
    ("payments", Payment),
    ("subscriptions", Subscription),
    ("staff", Staff),
    ("beds", Bed),
    ("lab_reports", LabReport),
    ("inventory", Inventory),
    ("attendance", Attendance),
    ("audit_logs", AuditLog),
    ("feedbacks", Feedback),
    ("discharge_summaries", DischargeSummary),
]


def _serialize_value(val):
    if isinstance(val, (datetime, date, time)):
        return val.isoformat()
    if hasattr(val, "__float__"):
        return float(val)
    return val


def create_json_backup(backup_folder: str) -> tuple[str, dict]:
    """Create a complete JSON snapshot of all hospital database tables."""
    os.makedirs(backup_folder, exist_ok=True)
    timestamp = now_local().strftime("%Y%m%d_%H%M%S")
    filename = f"shms_backup_{timestamp}.json"
    filepath = os.path.join(backup_folder, filename)

    payload = {"generated_at": now_local().isoformat(), "tables": {}, "counts": {}}
    for table_name, model in BACKUP_MODELS:
        rows = model.query.all()
        serialized = []
        for row in rows:
            item = {}
            for col in model.__table__.columns:
                item[col.name] = _serialize_value(getattr(row, col.name))
            serialized.append(item)
        payload["tables"][table_name] = serialized
        payload["counts"][table_name] = len(serialized)

    with open(filepath, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)

    return filename, payload["counts"]


def list_backups(backup_folder: str) -> list[dict]:
    if not os.path.exists(backup_folder):
        return []
    files = []
    for name in sorted(os.listdir(backup_folder), reverse=True):
        if name.endswith(".json"):
            full = os.path.join(backup_folder, name)
            files.append(
                {
                    "filename": name,
                    "size_kb": round(os.path.getsize(full) / 1024, 2),
                    "modified": datetime.fromtimestamp(os.path.getmtime(full)).strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
    return files
