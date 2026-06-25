# filepath: app/server/models/adoption_request.py
import re
import secrets
from datetime import datetime
from enum import Enum
from sqlalchemy import Index, text
from sqlalchemy.orm import validates
from . import db
from .base import BaseModel

# Basic, pragmatic email format check (not full RFC 5322 — sufficient for this app).
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


class RequestStatus(Enum):
    # name == value keeps DDL (partial index) and JSON serialization unambiguous.
    SUBMITTED = 'SUBMITTED'
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'


class AdoptionRequest(BaseModel):
    __tablename__ = 'adoption_requests'

    id = db.Column(db.Integer, primary_key=True)
    dog_id = db.Column(db.Integer, db.ForeignKey('dogs.id'), nullable=False, index=True)
    applicant_name = db.Column(db.String(100), nullable=False)
    applicant_email = db.Column(db.String(255), nullable=False, index=True)
    applicant_phone = db.Column(db.String(30), nullable=True)
    message = db.Column(db.Text, nullable=True)

    status = db.Column(
        db.Enum(RequestStatus),
        default=RequestStatus.SUBMITTED,
        nullable=False,
        index=True,
    )
    reference_code = db.Column(db.String(16), nullable=False, unique=True, index=True)
    created_at = db.Column(db.DateTime, default=datetime.now, nullable=False)
    decided_at = db.Column(db.DateTime, nullable=True)

    __table_args__ = (
        # Invariant I3: at most one active (SUBMITTED) request per dog.
        Index(
            'uq_adoption_request_one_active_per_dog',
            'dog_id',
            unique=True,
            sqlite_where=text("status = 'SUBMITTED'"),
        ),
    )

    @validates('applicant_name')
    def validate_applicant_name(self, key, name):
        return self.validate_string_length('Applicant name', name, min_length=2)

    @validates('applicant_email')
    def validate_applicant_email(self, key, email):
        if email is None or not isinstance(email, str):
            raise ValueError('Email is required')
        normalized = email.strip().lower()
        if not _EMAIL_RE.match(normalized):
            raise ValueError('Email format is invalid')
        return normalized

    @staticmethod
    def generate_reference_code():
        """ADOPT- + 10 uppercase hex chars (16 total, fits String(16)).

        Unguessable (40 bits). Callers persist with a UNIQUE constraint and should
        retry on the rare collision (handled in the submit endpoint, Story 1.2).
        """
        return f"ADOPT-{secrets.token_hex(5).upper()}"

    def __repr__(self):
        return f'<AdoptionRequest {self.reference_code} dog={self.dog_id} status={self.status.value}>'

    def to_dict(self):
        return {
            'id': self.id,
            'dog_id': self.dog_id,
            'applicant_name': self.applicant_name,
            'applicant_email': self.applicant_email,
            'applicant_phone': self.applicant_phone,
            'message': self.message,
            'status': self.status.name if self.status else None,
            'reference_code': self.reference_code,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'decided_at': self.decided_at.isoformat() if self.decided_at else None,
        }
