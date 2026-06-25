# filepath: app/server/auth.py
"""Stateless staff auth tokens (ADR-1).

Tokens are signed (not encrypted) with the app SECRET_KEY via itsdangerous'
URLSafeTimedSerializer, which embeds an issue timestamp so expiry is checked on
load. No server-side session store — verification is pure signature + age check.
"""
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import current_app, request, jsonify, g
from itsdangerous import URLSafeTimedSerializer, BadData

TOKEN_TTL_SECONDS = 8 * 60 * 60  # 8 hours
_SALT = 'staff-auth-v1'


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt=_SALT)


def generate_staff_token(staff_id: int, email: str):
    """Return (token, expires_at_iso) for a staff user."""
    token = _serializer().dumps({'sid': staff_id, 'email': email})
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=TOKEN_TTL_SECONDS)
    return token, expires_at.isoformat()


def verify_staff_token(token: str, max_age: int = TOKEN_TTL_SECONDS):
    """Return the token payload dict if valid and unexpired, else None.

    Returns None on missing/garbage/tampered/expired tokens — BadData covers
    both BadSignature and SignatureExpired.
    """
    if not token or not isinstance(token, str):
        return None
    try:
        return _serializer().loads(token, max_age=max_age)
    except BadData:
        return None


def _bearer_token() -> str | None:
    header = request.headers.get('Authorization', '')
    if header.startswith('Bearer '):
        return header[len('Bearer '):].strip()
    return None


def require_staff(fn):
    """Protect a route: require a valid staff Bearer token, else 401 (FR7, I4).

    On success, the verified token payload is available as ``g.staff``.
    """
    @wraps(fn)
    def wrapper(*args, **kwargs):
        payload = verify_staff_token(_bearer_token())
        if payload is None:
            return jsonify({'error': 'Authentication required'}), 401
        g.staff = payload
        return fn(*args, **kwargs)
    return wrapper
