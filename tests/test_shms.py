import os
import re
from datetime import date, datetime, time, timedelta
import pytest

from app import create_app
from config import TestConfig
from models import (
    db,
    now_local,
    Appointment,
    Department,
    Doctor,
    DoctorSchedule,
    EmergencyRequest,
    Notification,
    Patient,
    User,
)
from services.notification_service import process_due_reminders


@pytest.fixture
def app():
    test_app = create_app(TestConfig)
    with test_app.app_context():
        db.create_all()
        _seed_test_fixtures()
        yield test_app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _seed_test_fixtures():
    dept = Department(name="General Medicine", code="GENM", description="Primary care", floor_location="Ground")
    db.session.add(dept)
    db.session.flush()

    admin = User(full_name="Test Admin", email="admin@test.local", phone="9990000001", role="admin")
    admin.set_password("TestAdmin#123")
    db.session.add(admin)

    doc_u = User(full_name="Priya Test", email="doc@test.local", phone="9990000002", role="doctor")
    doc_u.set_password("TestDoc#123")
    db.session.add(doc_u)
    db.session.flush()

    doc = Doctor(
        user_id=doc_u.id,
        department_id=dept.id,
        doctor_code="DOC-T1",
        specialization="General Physician",
        qualification="MBBS, MD",
        experience_years=8,
        consultation_fee=400,
        slot_duration_minutes=20,
        delegated_permissions={"can_handle_emergencies": True},
    )
    db.session.add(doc)
    db.session.flush()

    for dow in range(7):
        db.session.add(
            DoctorSchedule(
                doctor_id=doc.id,
                day_of_week=dow,
                is_working=True,
                start_time=time(9, 0),
                end_time=time(17, 0),
                lunch_start=time(13, 0),
                lunch_end=time(14, 0),
                slot_duration_minutes=20,
            )
        )

    p1_u = User(full_name="Patient One", email="p1@test.local", phone="9990000003", role="patient")
    p1_u.set_password("TestPat#123")
    p2_u = User(full_name="Patient Two", email="p2@test.local", phone="9990000004", role="patient")
    p2_u.set_password("TestPat#123")
    db.session.add_all([p1_u, p2_u])
    db.session.flush()

    p1 = Patient(
        user_id=p1_u.id,
        patient_code="PAT-T1",
        age=25,
        date_of_birth=date(2001, 1, 1),
        gender="Male",
        address="Sector 1",
        blood_group="O+",
        emergency_contact_phone="9990000099",
        membership_tier="free",
    )
    p2 = Patient(
        user_id=p2_u.id,
        patient_code="PAT-T2",
        age=30,
        date_of_birth=date(1996, 2, 2),
        gender="Female",
        address="Sector 2",
        blood_group="A+",
        emergency_contact_phone="9990000088",
        membership_tier="premium",
    )
    db.session.add_all([p1, p2])
    db.session.commit()


def _extract_csrf(html_bytes: bytes) -> str:
    match = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', html_bytes)
    if not match:
        match = re.search(rb'meta name="csrf-token" content="([^"]+)"', html_bytes)
    assert match is not None
    return match.group(1).decode("utf-8")


def _login(client, url: str, email: str, password: str):
    page = client.get(url)
    token = _extract_csrf(page.data)
    return client.post(url, data={"csrf_token": token, "email": email, "password": password}, follow_redirects=True)


def test_patient_registration_and_login(client, app):
    reg_page = client.get("/register")
    csrf = _extract_csrf(reg_page.data)
    res = client.post(
        "/register",
        data={
            "csrf_token": csrf,
            "full_name": "New Student Patient",
            "email": "newpat@test.local",
            "phone": "9876543210",
            "date_of_birth": "2004-05-10",
            "age": "22",
            "gender": "Female",
            "blood_group": "B+",
            "emergency_contact_phone": "9876500000",
            "address": "Campus Road",
            "password": "StrongPassword1",
            "confirm_password": "StrongPassword1",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Registration successful" in res.data

    with app.app_context():
        assert User.query.filter_by(email="newpat@test.local").first() is not None


def test_separate_role_logins_and_rbac(client):
    # Doctor cannot log in through Patient login portal
    res = _login(client, "/login", "doc@test.local", "TestDoc#123")
    assert b"Doctor Login" in res.data

    # Patient cannot access Admin dashboard
    _login(client, "/login", "p1@test.local", "TestPat#123")
    res_admin = client.get("/admin/dashboard")
    assert res_admin.status_code == 403

    # Doctor login works via /doctor/login
    client.get("/logout")
    res_doc = _login(client, "/doctor/login", "doc@test.local", "TestDoc#123")
    assert res_doc.status_code == 200
    assert b"Today's Patient Queue" in res_doc.data


def test_booking_duplicate_prevention_lunch_and_cancel_slot_reuse(client, app):
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    with app.app_context():
        doc_id = Doctor.query.first().id

    _login(client, "/login", "p1@test.local", "TestPat#123")
    book_page = client.get(f"/appointments/book/{doc_id}?date={tomorrow}")
    csrf = _extract_csrf(book_page.data)

    # 1. Reject lunch break slot (13:00)
    res_lunch = client.post(
        f"/appointments/book/{doc_id}",
        data={
            "csrf_token": csrf,
            "appointment_date": tomorrow,
            "appointment_time": "13:00",
            "treatment_category": "General Health Checkup",
            "problem_description": "Fever",
        },
        follow_redirects=True,
    )
    assert b"lunch or break" in res_lunch.data

    # 2. Book valid slot 10:00
    res_ok = client.post(
        f"/appointments/book/{doc_id}",
        data={
            "csrf_token": csrf,
            "appointment_date": tomorrow,
            "appointment_time": "10:00",
            "treatment_category": "General Health Checkup",
            "problem_description": "Regular checkup",
        },
        follow_redirects=True,
    )
    assert b"Appointment Confirmed!" in res_ok.data

    # 3. Second patient cannot double-book 10:00
    client.get("/logout")
    _login(client, "/login", "p2@test.local", "TestPat#123")
    book_page2 = client.get(f"/appointments/book/{doc_id}?date={tomorrow}")
    csrf2 = _extract_csrf(book_page2.data)
    res_dup = client.post(
        f"/appointments/book/{doc_id}",
        data={
            "csrf_token": csrf2,
            "appointment_date": tomorrow,
            "appointment_time": "10:00",
            "treatment_category": "General Health Checkup",
            "problem_description": "Headache",
        },
        follow_redirects=True,
    )
    assert b"already booked" in res_dup.data

    # Book later slot 11:00 for p2 so p2 can receive earlier-slot notification when p1 cancels
    client.post(
        f"/appointments/book/{doc_id}",
        data={
            "csrf_token": csrf2,
            "appointment_date": tomorrow,
            "appointment_time": "11:00",
            "treatment_category": "General Health Checkup",
            "problem_description": "Checkup",
        },
        follow_redirects=True,
    )

    # 4. P1 cancels 10:00 -> slot reopens and P2 receives early slot notification
    client.get("/logout")
    _login(client, "/login", "p1@test.local", "TestPat#123")
    with app.app_context():
        p1_appt = Appointment.query.join(Patient).join(User).filter(User.email == "p1@test.local").first()
        appt_id = p1_appt.id
    appts_page = client.get("/patient/appointments")
    csrf_c = _extract_csrf(appts_page.data)
    client.post(f"/appointments/{appt_id}/cancel", data={"csrf_token": csrf_c, "reason": "Rescheduling"}, follow_redirects=True)

    with app.app_context():
        p2_user = User.query.filter_by(email="p2@test.local").first()
        early_notif = Notification.query.filter_by(user_id=p2_user.id, notification_type="early_slot").first()
        assert early_notif is not None


def test_patient_privacy_and_doctor_record_authorization(client, app):
    with app.app_context():
        p1 = Patient.query.filter_by(patient_code="PAT-T1").first()
        p2 = Patient.query.filter_by(patient_code="PAT-T2").first()
        doc = Doctor.query.first()
        appt = Appointment(
            appointment_uid="APT-TEST-PRIV",
            patient_id=p1.id,
            doctor_id=doc.id,
            department_id=doc.department_id,
            appointment_date=date.today() + timedelta(days=1),
            appointment_time=time(10, 0),
            end_time=time(10, 20),
            treatment_category="General Health Checkup",
            problem_description="Private concern",
            token_number=1,
            status="confirmed",
            active_slot_key="priv-slot",
        )
        db.session.add(appt)
        db.session.commit()
        appt_id = appt.id
        p2_id = p2.id
        p1_id = p1.id

    # Patient 2 cannot view Patient 1's confirmation or queue
    _login(client, "/login", "p2@test.local", "TestPat#123")
    assert client.get(f"/appointments/{appt_id}/confirmation").status_code == 403
    assert client.get(f"/api/appointments/{appt_id}/queue").status_code == 403

    # Doctor can view Patient 1 (has appointment), NOT Patient 2 (no care relationship)
    client.get("/logout")
    _login(client, "/doctor/login", "doc@test.local", "TestDoc#123")
    assert client.get(f"/doctor/patients/{p1_id}").status_code == 200
    assert client.get(f"/doctor/patients/{p2_id}").status_code == 403


def test_10_minute_reminder_scheduler(app):
    with app.app_context():
        p1 = Patient.query.filter_by(patient_code="PAT-T1").first()
        doc = Doctor.query.first()
        soon_dt = now_local() + timedelta(minutes=8)
        appt = Appointment(
            appointment_uid="APT-REM-01",
            patient_id=p1.id,
            doctor_id=doc.id,
            department_id=doc.department_id,
            appointment_date=soon_dt.date(),
            appointment_time=soon_dt.time().replace(second=0, microsecond=0),
            end_time=(soon_dt + timedelta(minutes=20)).time().replace(second=0, microsecond=0),
            treatment_category="General Health Checkup",
            problem_description="Reminder test",
            token_number=5,
            status="confirmed",
            reminder_sent=False,
            active_slot_key="rem-slot",
        )
        db.session.add(appt)
        db.session.commit()

        count = process_due_reminders(app)
        assert count == 1
        notif = Notification.query.filter_by(user_id=p1.user_id, notification_type="reminder").first()
        assert notif is not None
        assert "10 minutes" in notif.message


def test_emergency_unrestricted_and_pwa_endpoints(client, app):
    # Unauthenticated/Free user can submit emergency request
    emg_page = client.get("/emergency")
    assert emg_page.status_code == 200
    csrf = _extract_csrf(emg_page.data)
    res = client.post(
        "/emergency",
        data={
            "csrf_token": csrf,
            "patient_name": "Guest Emergency",
            "contact_number": "9988776655",
            "emergency_category": "Heart Emergency",
            "emergency_contact": "9988776600",
            "current_location": "Main Highway Gate",
            "description": "Chest pain",
        },
        follow_redirects=True,
    )
    assert res.status_code == 200
    assert b"Emergency Request Tracker" in res.data

    with app.app_context():
        assert EmergencyRequest.query.count() == 1

    # PWA manifest and service worker
    assert client.get("/manifest.json").status_code == 200
    assert client.get("/service-worker.js").status_code == 200
