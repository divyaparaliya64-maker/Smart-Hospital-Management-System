import os
from datetime import timedelta
from urllib.parse import quote_plus
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _build_database_uri() -> str:
    """Build SQLAlchemy database URI from environment variables without hardcoding credentials."""
    explicit_url = os.environ.get("DATABASE_URL")
    if explicit_url:
        return explicit_url

    engine = os.environ.get("DB_ENGINE", "sqlite").strip().lower()
    if engine == "mysql":
        host = os.environ.get("DB_HOST", "127.0.0.1")
        port = os.environ.get("DB_PORT", "3306")
        name = os.environ.get("DB_NAME", "smart_hospital_db")
        user = quote_plus(os.environ.get("DB_USER", "root"))
        password = quote_plus(os.environ.get("DB_PASSWORD", ""))
        return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4"

    instance_dir = os.path.join(BASE_DIR, "instance")
    os.makedirs(instance_dir, exist_ok=True)
    sqlite_path = os.path.join(instance_dir, "smart_hospital.db")
    return f"sqlite:///{sqlite_path}"


class Config:
    """Base application configuration."""

    SECRET_KEY = os.environ.get("SECRET_KEY") or os.urandom(32).hex()
    SQLALCHEMY_DATABASE_URI = _build_database_uri()
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # Session & CSRF security
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("FLASK_ENV") == "production"
    REMEMBER_COOKIE_HTTPONLY = True
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # File upload settings
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "instance", "uploads")
    BACKUP_FOLDER = os.path.join(BASE_DIR, "instance", "backups")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB max upload
    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}

    # Hospital operational settings
    HOSPITAL_NAME = os.environ.get("HOSPITAL_NAME", "CarePulse Smart Hospital")
    HOSPITAL_PHONE = os.environ.get("HOSPITAL_PHONE", "+91-1800-102-9911")
    HOSPITAL_EMERGENCY_PHONE = os.environ.get("HOSPITAL_EMERGENCY_PHONE", "108 / +91-1800-911-0108")
    HOSPITAL_EMAIL = os.environ.get("HOSPITAL_EMAIL", "care@carepulseshms.org")
    HOSPITAL_ADDRESS = os.environ.get(
        "HOSPITAL_ADDRESS",
        "24/7 Medical Avenue, Knowledge Park, Sector 12, Metro City - 400001",
    )

    # Optional external integrations
    ENABLE_EMAIL_NOTIFICATIONS = os.environ.get("ENABLE_EMAIL_NOTIFICATIONS", "false").lower() == "true"
    ENABLE_SMS_NOTIFICATIONS = os.environ.get("ENABLE_SMS_NOTIFICATIONS", "false").lower() == "true"
    AMBULANCE_DISPATCH_API_URL = os.environ.get("AMBULANCE_DISPATCH_API_URL", "").strip()
    PAYMENT_GATEWAY_ENABLED = os.environ.get("PAYMENT_GATEWAY_ENABLED", "false").lower() == "true"

    # Reminder scheduler interval (seconds)
    REMINDER_CHECK_INTERVAL_SECONDS = int(os.environ.get("REMINDER_CHECK_INTERVAL_SECONDS", "60"))


class TestConfig(Config):
    """Configuration for automated pytest runs."""

    TESTING = True
    WTF_CSRF_ENABLED = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_ENGINE_OPTIONS = {}
