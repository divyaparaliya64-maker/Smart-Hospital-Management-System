-- ============================================================================
-- Smart Hospital Management System (SHMS) - MySQL 8.0+ Database Schema
-- Includes all 20 core hospital tables + module tables with FKs & indexes.
-- ============================================================================

CREATE DATABASE IF NOT EXISTS smart_hospital_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE smart_hospital_db;

-- 1. Users
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    full_name VARCHAR(120) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    phone VARCHAR(25) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role ENUM('patient', 'doctor', 'admin', 'staff') NOT NULL DEFAULT 'patient',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_users_role (role),
    INDEX idx_users_email (email)
) ENGINE=InnoDB;

-- 4. Departments (created before doctors/staff/beds due to FK)
CREATE TABLE IF NOT EXISTS departments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL UNIQUE,
    code VARCHAR(20) NOT NULL UNIQUE,
    description TEXT NULL,
    head_name VARCHAR(120) NULL,
    floor_location VARCHAR(80) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 2. Patients
CREATE TABLE IF NOT EXISTS patients (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    patient_code VARCHAR(30) NOT NULL UNIQUE,
    age INT NOT NULL,
    date_of_birth DATE NOT NULL,
    gender ENUM('Male', 'Female', 'Other') NOT NULL,
    address VARCHAR(255) NOT NULL,
    blood_group VARCHAR(10) NOT NULL,
    emergency_contact_name VARCHAR(120) NULL,
    emergency_contact_phone VARCHAR(25) NOT NULL,
    allergies TEXT NULL,
    existing_conditions TEXT NULL,
    current_medications TEXT NULL,
    emergency_notes TEXT NULL,
    membership_tier ENUM('free', 'premium') NOT NULL DEFAULT 'free',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_patients_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_patients_code (patient_code),
    INDEX idx_patients_blood (blood_group)
) ENGINE=InnoDB;

-- 3. Doctors
CREATE TABLE IF NOT EXISTS doctors (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    department_id INT NOT NULL,
    doctor_code VARCHAR(30) NOT NULL UNIQUE,
    specialization VARCHAR(120) NOT NULL,
    qualification VARCHAR(150) NOT NULL,
    experience_years INT NOT NULL DEFAULT 1,
    consultation_fee DECIMAL(10, 2) NOT NULL DEFAULT 500.00,
    slot_duration_minutes INT NOT NULL DEFAULT 20,
    bio TEXT NULL,
    room_number VARCHAR(30) NULL,
    is_available_today BOOLEAN NOT NULL DEFAULT TRUE,
    on_leave BOOLEAN NOT NULL DEFAULT FALSE,
    delegated_permissions JSON NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_doctors_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_doctors_dept FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
    INDEX idx_doctors_dept (department_id),
    INDEX idx_doctors_spec (specialization)
) ENGINE=InnoDB;

-- 6. Doctor Schedules (Weekly recurring template)
CREATE TABLE IF NOT EXISTS doctor_schedules (
    id INT AUTO_INCREMENT PRIMARY KEY,
    doctor_id INT NOT NULL,
    day_of_week TINYINT NOT NULL COMMENT '0=Monday .. 6=Sunday',
    is_working BOOLEAN NOT NULL DEFAULT TRUE,
    start_time TIME NOT NULL,
    end_time TIME NOT NULL,
    lunch_start TIME NULL,
    lunch_end TIME NULL,
    slot_duration_minutes INT NOT NULL DEFAULT 20,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_sched_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    UNIQUE KEY uq_doctor_day (doctor_id, day_of_week),
    INDEX idx_sched_doctor_day (doctor_id, day_of_week)
) ENGINE=InnoDB;

-- 7. Availability (Date-specific overrides, extra free slots, or leave/unavailability)
CREATE TABLE IF NOT EXISTS availability (
    id INT AUTO_INCREMENT PRIMARY KEY,
    doctor_id INT NOT NULL,
    target_date DATE NOT NULL,
    status ENUM('available', 'extra_free', 'break', 'unavailable', 'leave') NOT NULL DEFAULT 'available',
    start_time TIME NULL,
    end_time TIME NULL,
    reason VARCHAR(255) NULL,
    created_by INT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_avail_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    CONSTRAINT fk_avail_creator FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_avail_doc_date (doctor_id, target_date)
) ENGINE=InnoDB;

-- 5. Appointments (Immutable historical record; status transitions instead of hard deletes)
CREATE TABLE IF NOT EXISTS appointments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    appointment_uid VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    department_id INT NOT NULL,
    appointment_date DATE NOT NULL,
    appointment_time TIME NOT NULL,
    end_time TIME NOT NULL,
    treatment_category VARCHAR(100) NOT NULL,
    problem_description TEXT NOT NULL,
    token_number INT NOT NULL,
    status ENUM('pending', 'confirmed', 'in_progress', 'completed', 'cancelled', 'rejected') NOT NULL DEFAULT 'confirmed',
    queue_status ENUM('waiting', 'checked_in', 'in_consultation', 'completed', 'skipped') NOT NULL DEFAULT 'waiting',
    priority_level ENUM('normal', 'priority') NOT NULL DEFAULT 'normal',
    rejection_or_cancel_reason VARCHAR(255) NULL,
    reminder_sent BOOLEAN NOT NULL DEFAULT FALSE,
    active_slot_key VARCHAR(120) NULL UNIQUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_appt_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_appt_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    CONSTRAINT fk_appt_dept FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
    INDEX idx_appt_doc_date (doctor_id, appointment_date),
    INDEX idx_appt_patient (patient_id, appointment_date),
    INDEX idx_appt_status (status)
) ENGINE=InnoDB;

-- 8. Medical Records
CREATE TABLE IF NOT EXISTS medical_records (
    id INT AUTO_INCREMENT PRIMARY KEY,
    patient_id INT NOT NULL,
    doctor_id INT NULL,
    appointment_id INT NULL,
    record_title VARCHAR(150) NOT NULL,
    treatment_details TEXT NOT NULL,
    doctor_notes TEXT NULL,
    report_file_path VARCHAR(255) NULL,
    record_date DATE NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_medrec_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_medrec_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE SET NULL,
    CONSTRAINT fk_medrec_appt FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE SET NULL,
    INDEX idx_medrec_patient (patient_id)
) ENGINE=InnoDB;

-- 9. Prescriptions
CREATE TABLE IF NOT EXISTS prescriptions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    prescription_uid VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    appointment_id INT NULL,
    diagnosis VARCHAR(255) NOT NULL,
    medicines TEXT NOT NULL,
    instructions TEXT NULL,
    follow_up_date DATE NULL,
    prescribed_date DATE NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_rx_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_rx_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    CONSTRAINT fk_rx_appt FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE SET NULL,
    INDEX idx_rx_patient (patient_id),
    INDEX idx_rx_doctor (doctor_id)
) ENGINE=InnoDB;

-- 11. Ambulances
CREATE TABLE IF NOT EXISTS ambulances (
    id INT AUTO_INCREMENT PRIMARY KEY,
    vehicle_number VARCHAR(40) NOT NULL UNIQUE,
    driver_name VARCHAR(120) NOT NULL,
    driver_phone VARCHAR(25) NOT NULL,
    ambulance_type ENUM('Basic Life Support', 'Advanced Cardiac', 'Maternity ICU', 'Trauma Unit') NOT NULL DEFAULT 'Basic Life Support',
    status ENUM('available', 'dispatched', 'maintenance') NOT NULL DEFAULT 'available',
    current_location VARCHAR(150) NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- 10. Emergency Requests
CREATE TABLE IF NOT EXISTS emergency_requests (
    id INT AUTO_INCREMENT PRIMARY KEY,
    request_uid VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NULL,
    patient_name VARCHAR(120) NOT NULL,
    contact_number VARCHAR(25) NOT NULL,
    emergency_category ENUM('Accident Emergency', 'Pregnancy / Maternity Emergency', 'Heart Emergency', 'Other Medical Emergency') NOT NULL,
    current_location VARCHAR(255) NOT NULL,
    description TEXT NOT NULL,
    emergency_contact VARCHAR(25) NOT NULL,
    ambulance_requested BOOLEAN NOT NULL DEFAULT FALSE,
    ambulance_id INT NULL,
    ambulance_dispatch_mode ENUM('simulated', 'external_api') NOT NULL DEFAULT 'simulated',
    assigned_doctor_id INT NULL,
    status ENUM('new', 'pending', 'assigned', 'in_progress', 'completed') NOT NULL DEFAULT 'new',
    requested_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_emg_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE SET NULL,
    CONSTRAINT fk_emg_amb FOREIGN KEY (ambulance_id) REFERENCES ambulances(id) ON DELETE SET NULL,
    CONSTRAINT fk_emg_doc FOREIGN KEY (assigned_doctor_id) REFERENCES doctors(id) ON DELETE SET NULL,
    INDEX idx_emg_status (status)
) ENGINE=InnoDB;

-- 12. Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,
    notification_type ENUM('confirmation', 'reminder', 'cancellation', 'schedule_update', 'early_slot', 'reschedule', 'emergency', 'system') NOT NULL DEFAULT 'system',
    channel ENUM('in_app', 'email', 'sms') NOT NULL DEFAULT 'in_app',
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    related_appointment_id INT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_notif_appt FOREIGN KEY (related_appointment_id) REFERENCES appointments(id) ON DELETE SET NULL,
    INDEX idx_notif_user_read (user_id, is_read)
) ENGINE=InnoDB;

-- 13. Payments / Billing
CREATE TABLE IF NOT EXISTS payments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    invoice_number VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    appointment_id INT NULL,
    description VARCHAR(255) NOT NULL,
    consultation_charge DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    treatment_charge DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    payment_method ENUM('Cash', 'Card (Demo)', 'UPI (Demo)', 'Insurance', 'Online (Demo)') NOT NULL DEFAULT 'UPI (Demo)',
    payment_status ENUM('unpaid', 'paid', 'refunded') NOT NULL DEFAULT 'unpaid',
    paid_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_pay_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_pay_appt FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE SET NULL,
    INDEX idx_pay_patient (patient_id),
    INDEX idx_pay_status (payment_status)
) ENGINE=InnoDB;

-- 14. Subscriptions
CREATE TABLE IF NOT EXISTS subscriptions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    plan_name ENUM('free', 'premium') NOT NULL DEFAULT 'free',
    monthly_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    status ENUM('active', 'cancelled', 'expired') NOT NULL DEFAULT 'active',
    payment_reference VARCHAR(100) NULL,
    started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NULL,
    CONSTRAINT fk_sub_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_sub_user (user_id, status)
) ENGINE=InnoDB;

-- 15. Staff
CREATE TABLE IF NOT EXISTS staff (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NULL UNIQUE,
    staff_code VARCHAR(30) NOT NULL UNIQUE,
    full_name VARCHAR(120) NOT NULL,
    staff_role ENUM('Receptionist', 'Nurse', 'Authorized Manager', 'Lab Technician', 'Pharmacist') NOT NULL,
    department_id INT NULL,
    phone VARCHAR(25) NOT NULL,
    email VARCHAR(150) NOT NULL,
    shift ENUM('Morning', 'Evening', 'Night', '24/7 Rotational') NOT NULL DEFAULT 'Morning',
    permissions JSON NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_staff_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_staff_dept FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- 16. Beds
CREATE TABLE IF NOT EXISTS beds (
    id INT AUTO_INCREMENT PRIMARY KEY,
    bed_number VARCHAR(30) NOT NULL UNIQUE,
    ward_name VARCHAR(80) NOT NULL,
    department_id INT NULL,
    bed_type ENUM('General', 'ICU', 'Emergency', 'Maternity', 'Private') NOT NULL DEFAULT 'General',
    status ENUM('available', 'occupied', 'maintenance') NOT NULL DEFAULT 'available',
    patient_id INT NULL,
    admitted_at DATETIME NULL,
    notes VARCHAR(255) NULL,
    CONSTRAINT fk_bed_dept FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL,
    CONSTRAINT fk_bed_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE SET NULL,
    INDEX idx_bed_status (status)
) ENGINE=InnoDB;

-- 17. Lab Reports
CREATE TABLE IF NOT EXISTS lab_reports (
    id INT AUTO_INCREMENT PRIMARY KEY,
    lab_uid VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    doctor_id INT NULL,
    test_name VARCHAR(150) NOT NULL,
    test_category VARCHAR(80) NOT NULL,
    test_details TEXT NULL,
    status ENUM('booked', 'sample_collected', 'processing', 'completed') NOT NULL DEFAULT 'booked',
    result_summary TEXT NULL,
    report_file_path VARCHAR(255) NULL,
    booked_date DATE NOT NULL,
    completed_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_lab_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_lab_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE SET NULL,
    INDEX idx_lab_patient (patient_id)
) ENGINE=InnoDB;

-- 18. Inventory (Pharmacy & Medical Equipment)
CREATE TABLE IF NOT EXISTS inventory (
    id INT AUTO_INCREMENT PRIMARY KEY,
    item_code VARCHAR(40) NOT NULL UNIQUE,
    item_name VARCHAR(150) NOT NULL,
    category ENUM('Medicine', 'Medical Equipment', 'Surgical Supply') NOT NULL DEFAULT 'Medicine',
    quantity INT NOT NULL DEFAULT 0,
    reorder_level INT NOT NULL DEFAULT 20,
    unit VARCHAR(30) NOT NULL DEFAULT 'Units',
    expiry_date DATE NULL,
    supplier VARCHAR(120) NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_inv_qty (quantity)
) ENGINE=InnoDB;

-- 19. Attendance (Doctor Attendance & Leave Tracking)
CREATE TABLE IF NOT EXISTS attendance (
    id INT AUTO_INCREMENT PRIMARY KEY,
    doctor_id INT NOT NULL,
    attendance_date DATE NOT NULL,
    check_in DATETIME NULL,
    check_out DATETIME NULL,
    status ENUM('present', 'checked_out', 'on_leave', 'absent') NOT NULL DEFAULT 'present',
    working_hours DECIMAL(5, 2) NOT NULL DEFAULT 0.00,
    leave_reason VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_att_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE,
    UNIQUE KEY uq_att_doc_date (doctor_id, attendance_date),
    INDEX idx_att_doc_date (doctor_id, attendance_date)
) ENGINE=InnoDB;

-- 20. Audit Logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    actor_user_id INT NULL,
    actor_role VARCHAR(30) NULL,
    action VARCHAR(100) NOT NULL,
    target_type VARCHAR(60) NULL,
    target_id INT NULL,
    details TEXT NULL,
    ip_address VARCHAR(64) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_actor FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_audit_created (created_at),
    INDEX idx_audit_action (action)
) ENGINE=InnoDB;

-- Additional Module Tables: Feedback & Discharge Summaries & Contact Messages
CREATE TABLE IF NOT EXISTS feedbacks (
    id INT AUTO_INCREMENT PRIMARY KEY,
    appointment_id INT NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    rating TINYINT NOT NULL,
    comments TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_fb_appt FOREIGN KEY (appointment_id) REFERENCES appointments(id) ON DELETE CASCADE,
    CONSTRAINT fk_fb_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_fb_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS discharge_summaries (
    id INT AUTO_INCREMENT PRIMARY KEY,
    discharge_uid VARCHAR(40) NOT NULL UNIQUE,
    patient_id INT NOT NULL,
    doctor_id INT NOT NULL,
    admission_date DATE NOT NULL,
    discharge_date DATE NOT NULL,
    diagnosis VARCHAR(255) NOT NULL,
    treatment_summary TEXT NOT NULL,
    discharge_prescriptions TEXT NULL,
    follow_up_date DATE NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_dis_patient FOREIGN KEY (patient_id) REFERENCES patients(id) ON DELETE CASCADE,
    CONSTRAINT fk_dis_doctor FOREIGN KEY (doctor_id) REFERENCES doctors(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS contact_messages (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    email VARCHAR(150) NOT NULL,
    phone VARCHAR(25) NULL,
    subject VARCHAR(180) NOT NULL,
    message TEXT NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;
