# Smart Hospital Management System (SHMS)

A complete, responsive, full-stack **Smart Hospital Management System** built with **Python, Flask, Flask-SQLAlchemy, Flask-Login, Bootstrap 5, JavaScript, MySQL, and Chrome PWA** support for the Diploma Computer Engineering Semester 5 Micro Project.

---

## Core Capabilities

- **24/7 Hospital Operations & Smart Doctor Scheduling**: Individual doctor schedules, lunch break exclusions, date-specific overrides (`extra_free`, `break`, `unavailable`, `leave`), and live slot computation (`Green = Available`, `Red = Booked`, `Yellow = Break`, `Grey = Unavailable`).
- **Three Role-Separated Portals**:
  - **Patient Portal** (`/login`, `/register`): Doctor search, 8 treatment categories, transaction-safe appointment booking (no double booking), automatic token numbering, live queue & waiting time estimates, medical history & file uploads, emergency medical profile, digital prescriptions, billing, feedback, and Free/Premium membership.
  - **Doctor Portal** (`/doctor/login`): Separate login, today's patient queue controls, weekly/daily schedule manager, appointment accept/reject/complete, authorized-only patient medical records, digital prescriptions, attendance check-in/out & leave, plus Admin-delegated management permissions.
  - **Admin / Hospital Manager Portal** (`/admin/login`): Live KPIs & Chart.js analytics, Doctor/Patient/Department/Staff/Appointment management, Emergency Command Console, Bed & Ward management, Lab Reports, Pharmacy Inventory (low-stock & expiry alerts), Billing & Discharge Summaries, Subscriptions, RBAC Audit Logs, and JSON Database Backups.
- **Background 10-Minute Reminders & Early Slot Alerts**: Powered by APScheduler (`process_due_reminders`), storing notifications in the database even when the browser is closed, plus automatic earlier-slot notifications on cancellations.
- **24/7 Emergency & Ambulance Tracking**: Unrestricted access across 4 emergency categories with simulated ambulance tracking (unless an external dispatch API is configured).
- **AI Hospital Assistant (Modular)**: Department/doctor suggestions and live wait estimates with clear non-diagnostic medical disclaimer (`services/ai_service.py`).
- **Installable Chrome PWA**: `manifest.json`, `service-worker.js`, SVG app icons, and Chrome `Add to Home Screen` install button.

---

## Project Structure

```text
smart_hospital_management/
├── app.py                     # Flask app factory, CSRF, LoginManager, APScheduler
├── config.py                  # Environment-driven configuration (MySQL / SQLite)
├── database.sql               # Complete MySQL 8.0+ schema (20+ tables, FKs, indexes)
├── requirements.txt
├── .env.example
├── models/                    # SQLAlchemy models matching database.sql
├── routes/                    # Blueprints (main, auth, patient, doctor, admin, appointment, emergency)
├── services/                  # Scheduling, notifications, emergency, AI, backup, security, seeding
├── templates/                 # Responsive Bootstrap 5 templates (public, patient, doctor, admin)
├── static/                    # CSS, JS, PWA manifest, icons
├── instance/                  # service-worker.js, uploads, backups, local dev DB
└── tests/                     # Automated pytest suite
```

---

## Setup Instructions (PyCharm + MySQL + Chrome)

### 1. Create Virtual Environment & Install Dependencies
Open `smart_hospital_management` in **PyCharm IDE**, configure a Python 3.10+ interpreter, and run in PyCharm Terminal:

```powershell
pip install -r requirements.txt
```

### 2. Configure Database (MySQL or Local SQLite)
1. Copy `.env.example` to `.env`.
2. **For MySQL (Recommended for Viva / Production Demo):**
   - Start MySQL Server and execute `database.sql` in MySQL Workbench or CLI:
     ```sql
     SOURCE database.sql;
     ```
   - Update `.env` with `DB_ENGINE=mysql`, `DB_HOST`, `DB_PORT`, `DB_NAME=smart_hospital_db`, `DB_USER`, and `DB_PASSWORD`.
3. **For Instant Zero-Config Local Testing (SQLite):**
   - Set `DB_ENGINE=sqlite` in `.env` (no separate DB server needed; all 20+ tables are created automatically on startup).

### 3. Initial Demo Accounts
For security, no passwords are hardcoded in source code.
- Optionally set `SEED_ADMIN_PASSWORD`, `SEED_DOCTOR_PASSWORD`, and `SEED_PATIENT_PASSWORD` in `.env` before the first run, **or** run the app directly and check the auto-generated credentials written to `instance/initial_demo_accounts.txt`.

### 4. Run the Application
```powershell
python app.py
```
Open **Google Chrome** and navigate to `http://127.0.0.1:5000`.
To install as a Chrome PWA, click the **Install App** button in the top navigation bar or Chrome's address-bar install icon (`localhost` is treated as a secure origin by Chrome; use HTTPS for remote deployments).

### 5. Run Automated Tests
```powershell
pytest -v
```
