from models import db, now_local


class Patient(db.Model):
    __tablename__ = "patients"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    patient_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    age = db.Column(db.Integer, nullable=False)
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    blood_group = db.Column(db.String(10), nullable=False, index=True)
    emergency_contact_name = db.Column(db.String(120), nullable=True)
    emergency_contact_phone = db.Column(db.String(25), nullable=False)
    allergies = db.Column(db.Text, nullable=True)
    existing_conditions = db.Column(db.Text, nullable=True)
    current_medications = db.Column(db.Text, nullable=True)
    emergency_notes = db.Column(db.Text, nullable=True)
    membership_tier = db.Column(db.String(20), nullable=False, default="free")
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    appointments = db.relationship("Appointment", backref="patient", lazy="dynamic")
    medical_records = db.relationship("MedicalRecord", backref="patient", lazy="dynamic")
    prescriptions = db.relationship("Prescription", backref="patient", lazy="dynamic")
    payments = db.relationship("Payment", backref="patient", lazy="dynamic")
    lab_reports = db.relationship("LabReport", backref="patient", lazy="dynamic")
    discharge_summaries = db.relationship("DischargeSummary", backref="patient", lazy="dynamic")


class Payment(db.Model):
    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(40), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id", ondelete="SET NULL"), nullable=True)
    description = db.Column(db.String(255), nullable=False)
    consultation_charge = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    treatment_charge = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    total_amount = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    payment_method = db.Column(db.String(40), nullable=False, default="UPI (Demo)")
    payment_status = db.Column(db.String(20), nullable=False, default="unpaid", index=True)
    paid_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)


class LabReport(db.Model):
    __tablename__ = "lab_reports"

    id = db.Column(db.Integer, primary_key=True)
    lab_uid = db.Column(db.String(40), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False, index=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="SET NULL"), nullable=True)
    test_name = db.Column(db.String(150), nullable=False)
    test_category = db.Column(db.String(80), nullable=False)
    test_details = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(30), nullable=False, default="booked")
    result_summary = db.Column(db.Text, nullable=True)
    report_file_path = db.Column(db.String(255), nullable=True)
    booked_date = db.Column(db.Date, nullable=False)
    completed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    doctor = db.relationship("Doctor", foreign_keys=[doctor_id])


class Feedback(db.Model):
    __tablename__ = "feedbacks"

    id = db.Column(db.Integer, primary_key=True)
    appointment_id = db.Column(db.Integer, db.ForeignKey("appointments.id", ondelete="CASCADE"), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    comments = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    appointment = db.relationship("Appointment", backref=db.backref("feedback", uselist=False))
    patient = db.relationship("Patient")
    doctor = db.relationship("Doctor")


class DischargeSummary(db.Model):
    __tablename__ = "discharge_summaries"

    id = db.Column(db.Integer, primary_key=True)
    discharge_uid = db.Column(db.String(40), unique=True, nullable=False)
    patient_id = db.Column(db.Integer, db.ForeignKey("patients.id", ondelete="CASCADE"), nullable=False)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False)
    admission_date = db.Column(db.Date, nullable=False)
    discharge_date = db.Column(db.Date, nullable=False)
    diagnosis = db.Column(db.String(255), nullable=False)
    treatment_summary = db.Column(db.Text, nullable=False)
    discharge_prescriptions = db.Column(db.Text, nullable=True)
    follow_up_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    doctor = db.relationship("Doctor")
