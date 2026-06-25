# filepath: app/server/models/staff_user.py
import re
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy.orm import validates
from . import db
from .base import BaseModel

# Pragmatic email format check (same shape used for applicant emails).
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')

# Minimum password length policy for staff accounts.
MIN_PASSWORD_LENGTH = 8


class StaffUser(BaseModel):
    __tablename__ = 'staff_users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)

    @validates('email')
    def validate_email(self, key, email):
        if email is None or not isinstance(email, str):
            raise ValueError('Email is required')
        normalized = email.strip().lower()
        if not _EMAIL_RE.match(normalized):
            raise ValueError('Email format is invalid')
        return normalized

    def set_password(self, password: str) -> None:
        """Hash and store the password. Never stores plaintext."""
        if not password or not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f'Password must be at least {MIN_PASSWORD_LENGTH} characters')
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        """Verify a candidate password against the stored hash."""
        if not self.password_hash or not isinstance(password, str):
            return False
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<StaffUser {self.email}>'
