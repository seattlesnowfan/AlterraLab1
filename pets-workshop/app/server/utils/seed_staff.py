import os
import sys

# Add the parent directory to sys.path to allow importing from models
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask
from models import init_db, db, StaffUser

# Dev defaults — override via STAFF_EMAIL / STAFF_PASSWORD env vars.
DEFAULT_STAFF_EMAIL = 'staff@tailspin.example'
DEFAULT_STAFF_PASSWORD = 'changeme123'


def create_app():
    """Create and configure Flask app for database operations."""
    app = Flask(__name__)
    server_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.environ.get('DATABASE_PATH', os.path.join(server_dir, 'dogshelter.db'))
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    init_db(app)
    return app


def seed_staff():
    """Provision an initial staff account. Idempotent (skip if any staff exist)."""
    app = create_app()

    email = os.environ.get('STAFF_EMAIL', DEFAULT_STAFF_EMAIL)
    password = os.environ.get('STAFF_PASSWORD', DEFAULT_STAFF_PASSWORD)
    using_defaults = (
        'STAFF_EMAIL' not in os.environ or 'STAFF_PASSWORD' not in os.environ
    )

    with app.app_context():
        existing = StaffUser.query.count()
        if existing > 0:
            print(f"Database already contains {existing} staff user(s). Skipping seed.")
            return

        staff = StaffUser(email=email)
        staff.set_password(password)
        db.session.add(staff)
        db.session.commit()

        print(f"Seeded staff account: {staff.email}")
        if using_defaults:
            print("WARNING: using DEV DEFAULT staff credentials. "
                  "Set STAFF_EMAIL and STAFF_PASSWORD env vars for anything real.")


if __name__ == '__main__':
    seed_staff()
