import os
import secrets
from datetime import date, time, timedelta
from models import (
    db,
    now_local,
    Ambulance,
    Appointment,
    Bed,
    Department,
    Doctor,
    DoctorSchedule,
    Inventory,
    LabReport,
    MedicalRecord,
    Patient,
    Payment,
    Prescription,
    Staff,
    Subscription,
    User,
)


def _get_seed_password(env_key: str) -> str:
    val = os.environ.get(env_key, "").strip()
    if val:
        return val
    return secrets.token_urlsafe(10)


def seed_initial_data(instance_path: str) -> None:
    """Idempotently populate initial hospital departments, doctors, schedules, beds, and demo accounts."""
    if Department.query.count() > 0:
        return

    os.makedirs(instance_path, exist_ok=True)
    admin_pw = _get_seed_password("SEED_ADMIN_PASSWORD")
    doctor_pw = _get_seed_password("SEED_DOCTOR_PASSWORD")
    patient_pw = _get_seed_password("SEED_PATIENT_PASSWORD")

    # 1. Departments (8 core departments)
    dept_specs = [
        ("Dental", "DENT", "Comprehensive dental, root canal, orthodontics, and oral surgery.", "Dr. Neha Kulkarni", "Wing A, 1st Floor"),
        ("Cardiology", "CARD", "24/7 cardiac diagnostics, ECG, echo, and heart care.", "Dr. Rajesh Verma", "Wing B, 2nd Floor"),
        ("Dermatology", "DERM", "Clinical skin, hair, allergy, and cosmetic dermatology.", "Dr. Aarav Mehta", "Wing A, 2nd Floor"),
        ("General Medicine", "GENM", "Primary healthcare, fever, chronic illness, and health checkups.", "Dr. Priya Nair", "Main Block, Ground Floor"),
        ("Gynecology", "GYNE", "Maternity, prenatal care, and women's health specialists.", "Dr. Kavita Rao", "Wing C, 2nd Floor"),
        ("Ophthalmology", "OPHT", "Vision care, eye screening, cataract, and optical clinic.", "Dr. Vikram Joshi", "Wing A, 3rd Floor"),
        ("Orthopedics", "ORTH", "Bone, joint, spine, fracture, and sports injury care.", "Dr. Sneha Deshmukh", "Wing B, 1st Floor"),
        ("Emergency", "EMER", "24/7 Trauma, Cardiac, Maternity, and Accident Emergency Unit.", "Dr. Arjun Malhotra", "Ground Floor - Gate 1"),
    ]
    depts = {}
    for name, code, desc, head, loc in dept_specs:
        d = Department(name=name, code=code, description=desc, head_name=head, floor_location=loc)
        db.session.add(d)
        depts[name] = d
    db.session.flush()

    # 2. Admin account
    admin_user = User(
        full_name="Hospital Administrator",
        email="admin@carepulseshms.org",
        phone="9800000001",
        role="admin",
    )
    admin_user.set_password(admin_pw)
    db.session.add(admin_user)
    db.session.flush()

    # 3. Doctors + Schedules matching Section 8 sample schedules
    doctor_specs = [
        {
            "name": "Neha Kulkarni",
            "email": "neha.kulkarni@carepulseshms.org",
            "phone": "9811100001",
            "dept": "Dental",
            "code": "DOC-101",
            "spec": "Dentist & Oral Surgeon",
            "qual": "BDS, MDS (Conservative Dentistry)",
            "exp": 9,
            "fee": 500,
            "room": "A-104",
            "days": [4, 6],  # Friday & Sunday
            "start": time(9, 0),
            "end": time(17, 0),
            "lunch_s": time(13, 0),
            "lunch_e": time(14, 0),
            "delegated": {"can_manage_appointments": True, "can_update_schedules": True},
        },
        {
            "name": "Aarav Mehta",
            "email": "aarav.mehta@carepulseshms.org",
            "phone": "9811100002",
            "dept": "Dermatology",
            "code": "DOC-102",
            "spec": "Skin & Hair Specialist",
            "qual": "MBBS, MD (Dermatology)",
            "exp": 8,
            "fee": 600,
            "room": "A-202",
            "days": [0, 2],  # Monday & Wednesday
            "start": time(10, 0),
            "end": time(17, 0),
            "lunch_s": time(13, 0),
            "lunch_e": time(14, 0),
            "delegated": {"can_update_schedules": True},
        },
        {
            "name": "Priya Nair",
            "email": "priya.nair@carepulseshms.org",
            "phone": "9811100003",
            "dept": "General Medicine",
            "code": "DOC-103",
            "spec": "General Physician",
            "qual": "MBBS, MD (General Medicine)",
            "exp": 12,
            "fee": 400,
            "room": "G-101",
            "days": [0, 1, 2, 3, 4, 5, 6],  # Every day
            "start": time(8, 0),
            "end": time(20, 0),
            "lunch_s": time(13, 0),
            "lunch_e": time(14, 0),
            "delegated": {"can_manage_appointments": True, "can_manage_dept_slots": True},
        },
        {
            "name": "Kavita Rao",
            "email": "kavita.rao@carepulseshms.org",
            "phone": "9811100004",
            "dept": "Gynecology",
            "code": "DOC-104",
            "spec": "Gynecologist & Obstetrician",
            "qual": "MBBS, MS (OBG)",
            "exp": 14,
            "fee": 700,
            "room": "C-205",
            "days": [1, 3, 5],  # Tuesday, Thursday, Saturday
            "start": time(9, 30),
            "end": time(17, 30),
            "lunch_s": time(13, 30),
            "lunch_e": time(14, 30),
            "delegated": {"can_handle_emergencies": True},
        },
        {
            "name": "Rajesh Verma",
            "email": "rajesh.verma@carepulseshms.org",
            "phone": "9811100005",
            "dept": "Cardiology",
            "code": "DOC-105",
            "spec": "Senior Cardiologist",
            "qual": "MBBS, DM (Cardiology)",
            "exp": 16,
            "fee": 900,
            "room": "B-201",
            "days": [0, 2, 4],  # Monday, Wednesday, Friday
            "start": time(9, 0),
            "end": time(18, 0),
            "lunch_s": time(13, 0),
            "lunch_e": time(14, 0),
            "delegated": {"can_handle_emergencies": True, "can_manage_appointments": True},
        },
        {
            "name": "Vikram Joshi",
            "email": "vikram.joshi@carepulseshms.org",
            "phone": "9811100006",
            "dept": "Ophthalmology",
            "code": "DOC-106",
            "spec": "Eye Specialist",
            "qual": "MBBS, MS (Ophthalmology)",
            "exp": 10,
            "fee": 550,
            "room": "A-301",
            "days": [0, 1, 3, 5],
            "start": time(9, 0),
            "end": time(16, 0),
            "lunch_s": time(13, 0),
            "lunch_e": time(13, 40),
            "delegated": {},
        },
        {
            "name": "Sneha Deshmukh",
            "email": "sneha.deshmukh@carepulseshms.org",
            "phone": "9811100007",
            "dept": "Orthopedics",
            "code": "DOC-107",
            "spec": "Bone & Joint Specialist",
            "qual": "MBBS, MS (Orthopedics)",
            "exp": 11,
            "fee": 650,
            "room": "B-103",
            "days": [1, 2, 4, 5],
            "start": time(10, 0),
            "end": time(18, 0),
            "lunch_s": time(13, 20),
            "lunch_e": time(14, 0),
            "delegated": {},
        },
        {
            "name": "Arjun Malhotra",
            "email": "arjun.malhotra@carepulseshms.org",
            "phone": "9811100008",
            "dept": "Emergency",
            "code": "DOC-108",
            "spec": "Emergency Medicine Lead",
            "qual": "MBBS, MD (Emergency Medicine)",
            "exp": 13,
            "fee": 500,
            "room": "ER-01",
            "days": [0, 1, 2, 3, 4, 5, 6],
            "start": time(8, 0),
            "end": time(22, 0),
            "lunch_s": time(14, 0),
            "lunch_e": time(14, 40),
            "delegated": {
                "can_manage_appointments": True,
                "can_update_schedules": True,
                "can_manage_dept_slots": True,
                "can_handle_emergencies": True,
                "can_manage_beds": True,
            },
        },
    ]

    doctors = []
    for spec in doctor_specs:
        u = User(full_name=spec["name"], email=spec["email"], phone=spec["phone"], role="doctor")
        u.set_password(doctor_pw)
        db.session.add(u)
        db.session.flush()

        doc = Doctor(
            user_id=u.id,
            department_id=depts[spec["dept"]].id,
            doctor_code=spec["code"],
            specialization=spec["spec"],
            qualification=spec["qual"],
            experience_years=spec["exp"],
            consultation_fee=spec["fee"],
            slot_duration_minutes=20,
            bio=f"Experienced {spec['spec']} dedicated to patient-centric care at CarePulse Smart Hospital.",
            room_number=spec["room"],
            delegated_permissions=spec["delegated"],
        )
        db.session.add(doc)
        db.session.flush()
        doctors.append(doc)

        for dow in range(7):
            sched = DoctorSchedule(
                doctor_id=doc.id,
                day_of_week=dow,
                is_working=(dow in spec["days"]),
                start_time=spec["start"],
                end_time=spec["end"],
                lunch_start=spec["lunch_s"],
                lunch_end=spec["lunch_e"],
                slot_duration_minutes=20,
            )
            db.session.add(sched)

    # 4. Demo Patients (Free + Premium)
    p1_user = User(full_name="Rohan Sharma", email="patient@carepulseshms.org", phone="9822200001", role="patient")
    p1_user.set_password(patient_pw)
    db.session.add(p1_user)
    db.session.flush()
    p1 = Patient(
        user_id=p1_user.id,
        patient_code="PAT-1001",
        age=28,
        date_of_birth=date(1998, 5, 14),
        gender="Male",
        address="14 Green Park, Sector 8, Metro City",
        blood_group="O+",
        emergency_contact_name="Suresh Sharma",
        emergency_contact_phone="9822200099",
        allergies="Penicillin",
        existing_conditions="Mild Seasonal Asthma",
        current_medications="Salbutamol Inhaler PRN",
        emergency_notes="Carry asthma history during emergencies.",
        membership_tier="free",
    )
    db.session.add(p1)

    p2_user = User(full_name="Ananya Iyer", email="premium@carepulseshms.org", phone="9822200002", role="patient")
    p2_user.set_password(patient_pw)
    db.session.add(p2_user)
    db.session.flush()
    p2 = Patient(
        user_id=p2_user.id,
        patient_code="PAT-1002",
        age=31,
        date_of_birth=date(1995, 9, 22),
        gender="Female",
        address="82 Lakeview Residency, Metro City",
        blood_group="A+",
        emergency_contact_name="Karthik Iyer",
        emergency_contact_phone="9822200088",
        allergies="None Known",
        existing_conditions="Hypothyroidism",
        current_medications="Levothyroxine 50mcg daily",
        membership_tier="premium",
    )
    db.session.add(p2)
    db.session.flush()

    db.session.add(Subscription(user_id=p1_user.id, plan_name="free", monthly_fee=0, status="active"))
    db.session.add(Subscription(user_id=p2_user.id, plan_name="premium", monthly_fee=499, status="active", payment_reference="DEMO-PREM-001", expires_at=now_local() + timedelta(days=30)))

    # 5. Staff
    staff_rows = [
        ("STF-01", "Meera Kulkarni", "Receptionist", depts["General Medicine"].id, "9833300001", "meera.desk@carepulseshms.org", "Morning"),
        ("STF-02", "Ramesh Yadav", "Nurse", depts["Emergency"].id, "9833300002", "ramesh.nurse@carepulseshms.org", "24/7 Rotational"),
        ("STF-03", "Sonal Patil", "Lab Technician", depts["General Medicine"].id, "9833300003", "sonal.lab@carepulseshms.org", "Morning"),
    ]
    for scode, sname, srole, sdept, sphone, semail, sshift in staff_rows:
        db.session.add(
            Staff(
                staff_code=scode,
                full_name=sname,
                staff_role=srole,
                department_id=sdept,
                phone=sphone,
                email=semail,
                shift=sshift,
                permissions={"desk_checkin": True},
            )
        )

    # 6. Beds (10 beds)
    bed_rows = [
        ("GEN-101", "General Ward A", depts["General Medicine"].id, "General", "available", None),
        ("GEN-102", "General Ward A", depts["General Medicine"].id, "General", "occupied", p1.id),
        ("GEN-103", "General Ward A", depts["General Medicine"].id, "General", "available", None),
        ("ICU-201", "Cardiac ICU", depts["Cardiology"].id, "ICU", "available", None),
        ("ICU-202", "Cardiac ICU", depts["Cardiology"].id, "ICU", "available", None),
        ("EMG-001", "Trauma Bay", depts["Emergency"].id, "Emergency", "available", None),
        ("EMG-002", "Trauma Bay", depts["Emergency"].id, "Emergency", "available", None),
        ("MAT-301", "Maternity Suite", depts["Gynecology"].id, "Maternity", "available", None),
        ("PVT-401", "Private Wing", depts["Orthopedics"].id, "Private", "available", None),
        ("PVT-402", "Private Wing", depts["Dental"].id, "Private", "maintenance", None),
    ]
    for bnum, ward, bdept, btype, bstat, bpat in bed_rows:
        db.session.add(
            Bed(
                bed_number=bnum,
                ward_name=ward,
                department_id=bdept,
                bed_type=btype,
                status=bstat,
                patient_id=bpat,
                admitted_at=now_local() if bpat else None,
            )
        )

    # 7. Ambulances
    amb_rows = [
        ("MH-01-AMB-101", "Deepak Shinde", "9844400001", "Advanced Cardiac", "available", "Hospital Gate 1"),
        ("MH-01-AMB-102", "Sandeep Pawar", "9844400002", "Basic Life Support", "available", "Hospital Gate 1"),
        ("MH-01-AMB-103", "Manoj Gaikwad", "9844400003", "Maternity ICU", "available", "Sector 12 Hub"),
        ("MH-01-AMB-104", "Ravi Chavan", "9844400004", "Trauma Unit", "maintenance", "Service Bay"),
    ]
    for vnum, dname, dphone, atype, astat, aloc in amb_rows:
        db.session.add(
            Ambulance(
                vehicle_number=vnum,
                driver_name=dname,
                driver_phone=dphone,
                ambulance_type=atype,
                status=astat,
                current_location=aloc,
            )
        )

    # 8. Inventory
    inv_rows = [
        ("MED-001", "Paracetamol 500mg", "Medicine", 450, 100, "Tablets", date.today() + timedelta(days=360), "MedLife Pharma"),
        ("MED-002", "Amoxicillin 250mg", "Medicine", 15, 50, "Capsules", date.today() + timedelta(days=180), "CiplaCare"),
        ("MED-003", "Atorvastatin 10mg", "Medicine", 220, 60, "Tablets", date.today() + timedelta(days=270), "SunHealth"),
        ("EQP-101", "Digital ECG Electrodes", "Medical Equipment", 12, 30, "Packs", date.today() + timedelta(days=500), "CardioTech"),
        ("EQP-102", "Sterile Surgical Gloves", "Surgical Supply", 300, 80, "Pairs", date.today() + timedelta(days=400), "SafeMed"),
        ("MED-004", "Insulin Glargine Pen", "Medicine", 28, 25, "Pens", date.today() + timedelta(days=90), "NovoCare"),
    ]
    for ic, iname, icat, qty, rl, unit, exp, sup in inv_rows:
        db.session.add(
            Inventory(
                item_code=ic,
                item_name=iname,
                category=icat,
                quantity=qty,
                reorder_level=rl,
                unit=unit,
                expiry_date=exp,
                supplier=sup,
            )
        )

    # 9. Sample Appointments + Medical History + Prescription + Lab Report + Payment
    today = now_local().date()
    tomorrow = today + timedelta(days=1)
    past_day = today - timedelta(days=4)
    gen_doc = doctors[2]  # Dr. Priya Nair (every day)

    past_appt = Appointment(
        appointment_uid=f"APT-{past_day.strftime('%Y%m%d')}-DEMO01",
        patient_id=p1.id,
        doctor_id=gen_doc.id,
        department_id=gen_doc.department_id,
        appointment_date=past_day,
        appointment_time=time(10, 0),
        end_time=time(10, 20),
        treatment_category="General Health Checkup",
        problem_description="Annual preventive health checkup and mild fatigue.",
        token_number=1,
        status="completed",
        queue_status="completed",
        priority_level="normal",
        reminder_sent=True,
        active_slot_key=None,
    )
    future_appt = Appointment(
        appointment_uid=f"APT-{tomorrow.strftime('%Y%m%d')}-DEMO02",
        patient_id=p1.id,
        doctor_id=gen_doc.id,
        department_id=gen_doc.department_id,
        appointment_date=tomorrow,
        appointment_time=time(11, 0),
        end_time=time(11, 20),
        treatment_category="General Health Checkup",
        problem_description="Follow-up review of blood work and vitamin levels.",
        token_number=1,
        status="confirmed",
        queue_status="waiting",
        priority_level="normal",
        active_slot_key=Appointment.make_slot_key(gen_doc.id, tomorrow, time(11, 0)),
    )
    p2_appt = Appointment(
        appointment_uid=f"APT-{tomorrow.strftime('%Y%m%d')}-DEMO03",
        patient_id=p2.id,
        doctor_id=gen_doc.id,
        department_id=gen_doc.department_id,
        appointment_date=tomorrow,
        appointment_time=time(11, 20),
        end_time=time(11, 40),
        treatment_category="General Health Checkup",
        problem_description="Routine thyroid follow-up consultation.",
        token_number=2,
        status="confirmed",
        queue_status="waiting",
        priority_level="priority",
        active_slot_key=Appointment.make_slot_key(gen_doc.id, tomorrow, time(11, 20)),
    )
    db.session.add_all([past_appt, future_appt, p2_appt])
    db.session.flush()

    db.session.add(
        MedicalRecord(
            patient_id=p1.id,
            doctor_id=gen_doc.id,
            appointment_id=past_appt.id,
            record_title="General Checkup Summary",
            treatment_details="Vitals normal (BP 118/78, Pulse 74 bpm). Recommended Vitamin D3 supplementation.",
            doctor_notes="Patient advised hydration and follow-up CBC.",
            record_date=past_day,
        )
    )
    db.session.add(
        Prescription(
            prescription_uid="RX-DEMO-1001",
            patient_id=p1.id,
            doctor_id=gen_doc.id,
            appointment_id=past_appt.id,
            diagnosis="Mild Vitamin D Deficiency",
            medicines="Cholecalciferol 60,000 IU (Once weekly x 8 weeks)\nMultivitamin Tablet (1 daily after breakfast)",
            instructions="Drink 2.5L water daily and return for follow-up lab review.",
            follow_up_date=tomorrow,
            prescribed_date=past_day,
        )
    )
    db.session.add(
        LabReport(
            lab_uid="LAB-2026-001",
            patient_id=p1.id,
            doctor_id=gen_doc.id,
            test_name="Complete Blood Count (CBC) + Vitamin D",
            test_category="Hematology",
            test_details="Routine checkup panel",
            status="completed",
            result_summary="Hemoglobin 14.2 g/dL (Normal). Vitamin D: 21 ng/mL (Mildly low).",
            booked_date=past_day,
            completed_at=now_local(),
        )
    )
    db.session.add(
        Payment(
            invoice_number="INV-DEMO-1001",
            patient_id=p1.id,
            appointment_id=past_appt.id,
            description="Consultation - Dr. Priya Nair (General Health Checkup)",
            consultation_charge=400,
            treatment_charge=350,
            total_amount=750,
            payment_method="UPI (Demo)",
            payment_status="paid",
            paid_at=now_local(),
        )
    )
    db.session.add(
        Payment(
            invoice_number="INV-DEMO-1002",
            patient_id=p1.id,
            appointment_id=future_appt.id,
            description="Consultation - Dr. Priya Nair (General Health Checkup)",
            consultation_charge=400,
            treatment_charge=0,
            total_amount=400,
            payment_status="unpaid",
        )
    )

    db.session.commit()

    # Save generated credentials reference inside instance/ (never hardcoded in source)
    creds_file = os.path.join(instance_path, "initial_demo_accounts.txt")
    with open(creds_file, "w", encoding="utf-8") as fh:
        fh.write("Smart Hospital Management System - Initial Demo Accounts\n")
        fh.write("========================================================\n")
        fh.write(f"Admin   : admin@carepulseshms.org / {admin_pw}\n")
        fh.write(f"Doctor  : priya.nair@carepulseshms.org / {doctor_pw} (all seeded doctors use this)\n")
        fh.write(f"Patient : patient@carepulseshms.org / {patient_pw} (Free tier)\n")
        fh.write(f"Premium : premium@carepulseshms.org / {patient_pw} (Premium tier)\n")
