from models import db, now_local


class Department(db.Model):
    __tablename__ = "departments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=True)
    head_name = db.Column(db.String(120), nullable=True)
    floor_location = db.Column(db.String(80), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    doctors = db.relationship("Doctor", backref="department", lazy="dynamic")
    staff_members = db.relationship("Staff", backref="department", lazy="dynamic")
    beds = db.relationship("Bed", backref="department", lazy="dynamic")


class Doctor(db.Model):
    __tablename__ = "doctors"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id", ondelete="RESTRICT"), nullable=False, index=True)
    doctor_code = db.Column(db.String(30), unique=True, nullable=False)
    specialization = db.Column(db.String(120), nullable=False, index=True)
    qualification = db.Column(db.String(150), nullable=False)
    experience_years = db.Column(db.Integer, nullable=False, default=1)
    consultation_fee = db.Column(db.Numeric(10, 2), nullable=False, default=500.00)
    slot_duration_minutes = db.Column(db.Integer, nullable=False, default=20)
    bio = db.Column(db.Text, nullable=True)
    room_number = db.Column(db.String(30), nullable=True)
    is_available_today = db.Column(db.Boolean, nullable=False, default=True)
    on_leave = db.Column(db.Boolean, nullable=False, default=False)
    delegated_permissions = db.Column(db.JSON, nullable=True, default=dict)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    schedules = db.relationship("DoctorSchedule", backref="doctor", lazy="dynamic", cascade="all, delete-orphan")
    availability_overrides = db.relationship("Availability", backref="doctor", lazy="dynamic", cascade="all, delete-orphan")
    appointments = db.relationship("Appointment", backref="doctor", lazy="dynamic")
    attendances = db.relationship("Attendance", backref="doctor", lazy="dynamic", cascade="all, delete-orphan")

    def has_delegated(self, perm_key: str) -> bool:
        perms = self.delegated_permissions or {}
        return bool(perms.get(perm_key, False))

    def working_days_display(self) -> str:
        day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        active = [
            day_names[s.day_of_week]
            for s in sorted(self.schedules.filter_by(is_working=True).all(), key=lambda x: x.day_of_week)
        ]
        if len(active) == 7:
            return "Every Day"
        return ", ".join(active) if active else "By Appointment"


class DoctorSchedule(db.Model):
    __tablename__ = "doctor_schedules"

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    day_of_week = db.Column(db.Integer, nullable=False)  # 0=Mon .. 6=Sun
    is_working = db.Column(db.Boolean, nullable=False, default=True)
    start_time = db.Column(db.Time, nullable=False)
    end_time = db.Column(db.Time, nullable=False)
    lunch_start = db.Column(db.Time, nullable=True)
    lunch_end = db.Column(db.Time, nullable=True)
    slot_duration_minutes = db.Column(db.Integer, nullable=False, default=20)
    updated_at = db.Column(db.DateTime, nullable=False, default=now_local, onupdate=now_local)

    __table_args__ = (db.UniqueConstraint("doctor_id", "day_of_week", name="uq_doctor_day"),)


class Availability(db.Model):
    __tablename__ = "availability"

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    target_date = db.Column(db.Date, nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False, default="available")  # available, extra_free, break, unavailable, leave
    start_time = db.Column(db.Time, nullable=True)
    end_time = db.Column(db.Time, nullable=True)
    reason = db.Column(db.String(255), nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)


class Attendance(db.Model):
    __tablename__ = "attendance"

    id = db.Column(db.Integer, primary_key=True)
    doctor_id = db.Column(db.Integer, db.ForeignKey("doctors.id", ondelete="CASCADE"), nullable=False, index=True)
    attendance_date = db.Column(db.Date, nullable=False, index=True)
    check_in = db.Column(db.DateTime, nullable=True)
    check_out = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="present")
    working_hours = db.Column(db.Numeric(5, 2), nullable=False, default=0)
    leave_reason = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=now_local)

    __table_args__ = (db.UniqueConstraint("doctor_id", "attendance_date", name="uq_att_doc_date"),)
