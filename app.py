import atexit
import os
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask, render_template
from flask_login import LoginManager, current_user
from flask_wtf.csrf import CSRFProtect
from config import Config
from models import db, Notification, User
from routes.admin import admin_bp
from routes.appointment import appointment_bp
from routes.auth import auth_bp
from routes.doctor import doctor_bp
from routes.emergency import emergency_bp
from routes.main import main_bp
from routes.patient import patient_bp
from services.notification_service import process_due_reminders
from services.seed_service import seed_initial_data

csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)

    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["BACKUP_FOLDER"], exist_ok=True)

    db.init_app(app)
    csrf.init_app(app)
    login_manager.init_app(app)

    # Register blueprints
    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(patient_bp)
    app.register_blueprint(doctor_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(appointment_bp)
    app.register_blueprint(emergency_bp)

    @app.context_processor
    def inject_globals():
        unread = 0
        if current_user.is_authenticated:
            unread = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
        return {
            "hospital_name": app.config["HOSPITAL_NAME"],
            "hospital_phone": app.config["HOSPITAL_PHONE"],
            "hospital_emergency_phone": app.config["HOSPITAL_EMERGENCY_PHONE"],
            "hospital_email": app.config["HOSPITAL_EMAIL"],
            "hospital_address": app.config["HOSPITAL_ADDRESS"],
            "unread_notif_count": unread,
        }

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/error.html", code=403, title="Access Denied", message="You do not have permission to access this medical or management resource."), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/error.html", code=404, title="Page Not Found", message="The requested hospital page or record could not be found."), 404

    @app.errorhandler(500)
    def server_error(_err):
        db.session.rollback()
        return render_template("errors/error.html", code=500, title="System Error", message="An unexpected server error occurred. Please try again."), 500

    with app.app_context():
        db.create_all()
        if not app.config.get("TESTING", False):
            seed_initial_data(app.instance_path)

    # Background reminder scheduler (works even when patient closes the website)
    if not app.config.get("TESTING", False):
        if not app.debug or os.environ.get("WERKZEUG_RUN_MAIN") == "true":
            scheduler = BackgroundScheduler(daemon=True)
            scheduler.add_job(
                func=lambda: process_due_reminders(app),
                trigger="interval",
                seconds=app.config.get("REMINDER_CHECK_INTERVAL_SECONDS", 60),
                id="appointment_reminder_job",
                replace_existing=True,
            )
            scheduler.start()
            atexit.register(lambda: scheduler.shutdown(wait=False))

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(host="0.0.0.0", port=5000, debug=True)
