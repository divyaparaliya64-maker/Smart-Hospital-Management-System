from models import db, now_local


class Appointment(db.Model):
    __tablename__ = "appointments"

    id = db.Column(db.Integer, primary_key=True)
    appointment_uid = db.Column(db.String(40), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False)
    appointment_date = db.Column(db.Date, nullable=False, index=True)
    appointment_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    treatment_category = db.Column(db.String(100), nullable=False)
    problem_description = db.Column(db.Text, nullable=False)
    token_number = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(25), nullable=False, default="confirmed", index=True)
    queue_status = db.Column(db.String(25), nullable=False, default="waiting")
    priority_level = db.Column(db.String(20), nullable=False, default="normal")
    rejection_or_cancel_reason = db.Column(db.String(255), nullable=True)
    reminder_sent = db.Column(db.Boolean, nullable=False, default=False)
    active_slot_key = db.Column(db.String(120), unique=True, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_local, onupdate=now_local)

    department = db.relationship("Department")

    @staticmethod
    def make_slot_key(doctor_id: int, appt_date, appt_time) -> str:
        return f"{doctor_id}:{appt_date.isoformat()}:{appt_time.strftime('%H:%M')}"


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = db.Column(db.String(150), nullable=False)
    message = db.Column(db.Text, nullable=False)
    notification_type = db.Column(db.String(30), nullable=False, default="system")
    channel = db.Column(db.String(20), nullable=False, default="in_app")
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    related_appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)


class Ambulance(db.Model):
    __tablename__ = "ambulances"

    id = db.Column(db.Integer, primary_key=True)
    vehicle_number = db.Column(db.String(40), unique=True, nullable=False)
    driver_name = db.Column(db.String(120), nullable=False)
    driver_phone = db.Column(db.String(25), nullable=False)
    ambulance_type = db.Column(db.String(60), nullable=False, default="Basic Life Support")
    status = db.Column(db.String(25), nullable=False, default="available")
    current_location = db.Column(db.String(150), nullable=True)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_local, onupdate=now_local)


class EmergencyRequest(db.Model):
    __tablename__ = "emergency_requests"

    id = db.Column(db.Integer, primary_key=True)
    request_uid = db.Column(db.String(40), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="SET NULL"), nullable=True)
    patient_name = db.Column(db.String(120), nullable=False)
    contact_number = db.Column(db.String(25), nullable=False)
    emergency_category = db.Column(db.String(80), nullable=False)
    current_location = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=False)
    emergency_contact = db.Column(db.String(25), nullable=False)
    ambulance_requested = db.Column(db.Boolean, nullable=False, default=False)
    ambulance_id = db.Column(db.Integer, db.ForeignKey("ambulances.id", ondelete="SET NULL"), nullable=True)
    ambulance_dispatch_mode = db.Column(db.String(30), nullable=False, default="simulated")
    assigned_doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True)
    status = db.Column(db.String(25), nullable=False, default="new", index=True)
    requested_at = db.Column(db.DateTime, nullable=False, default=now_local)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_local, onupdate=now_local)

    ambulance = db.relationship("Ambulance")
    assigned_doctor = db.relationship("Doctor")
    patient = db.relationship("Patient")
