import os
import json
import tempfile
import unittest

# Bind to a throwaway DB before importing the app (never touches dogshelter.db).
_FD, _DB = tempfile.mkstemp(suffix='.db', prefix='staffauth_it_')
os.close(_FD)
os.environ['DATABASE_PATH'] = _DB
os.environ.setdefault('SECRET_KEY', 'test-secret-key')

from app import app  # noqa: E402
from models import db, StaffUser  # noqa: E402
from auth import generate_staff_token, verify_staff_token  # noqa: E402


class TestStaffLogin(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(_DB)
        except OSError:
            pass

    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            db.drop_all()
            db.create_all()
            u = StaffUser(email='staff@example.com')
            u.set_password('secret123')
            db.session.add(u)
            db.session.commit()

    def test_login_success(self):
        resp = self.client.post('/api/staff/login',
                                json={'email': 'STAFF@example.com', 'password': 'secret123'})
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.data)
        self.assertIn('token', body)
        self.assertIn('expires_at', body)
        self.assertTrue(body['token'])

    def test_wrong_password_401_generic(self):
        resp = self.client.post('/api/staff/login',
                                json={'email': 'staff@example.com', 'password': 'wrong'})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(json.loads(resp.data)['error'], 'Invalid email or password')

    def test_unknown_email_401_identical(self):
        resp = self.client.post('/api/staff/login',
                                json={'email': 'nobody@example.com', 'password': 'secret123'})
        self.assertEqual(resp.status_code, 401)
        # Identical body to wrong-password case → no enumeration.
        self.assertEqual(json.loads(resp.data)['error'], 'Invalid email or password')

    def test_missing_fields_401(self):
        self.assertEqual(self.client.post('/api/staff/login', json={}).status_code, 401)

    def test_no_logout_route(self):
        # IR F1: logout is client-side only; the route must not exist.
        self.assertEqual(self.client.post('/api/staff/logout').status_code, 404)


class TestRequireStaffGuard(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        with app.app_context():
            db.drop_all()
            db.create_all()
            u = StaffUser(email='staff@example.com')
            u.set_password('secret123')
            db.session.add(u)
            db.session.commit()
            self.staff_id = u.id

    def _token(self):
        with app.app_context():
            token, _ = generate_staff_token(self.staff_id, 'staff@example.com')
            return token

    def test_me_requires_token(self):
        resp = self.client.get('/api/staff/me')
        self.assertEqual(resp.status_code, 401)

    def test_me_rejects_bad_token(self):
        resp = self.client.get('/api/staff/me',
                               headers={'Authorization': 'Bearer not-a-token'})
        self.assertEqual(resp.status_code, 401)

    def test_me_rejects_non_bearer(self):
        resp = self.client.get('/api/staff/me',
                               headers={'Authorization': self._token()})  # no "Bearer "
        self.assertEqual(resp.status_code, 401)

    def test_me_accepts_valid_token(self):
        resp = self.client.get('/api/staff/me',
                               headers={'Authorization': f'Bearer {self._token()}'})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(json.loads(resp.data)['email'], 'staff@example.com')


class TestTokenHelpers(unittest.TestCase):
    def test_generate_then_verify(self):
        with app.app_context():
            token, expires_at = generate_staff_token(42, 'staff@example.com')
            payload = verify_staff_token(token)
            self.assertEqual(payload['sid'], 42)
            self.assertEqual(payload['email'], 'staff@example.com')
            self.assertTrue(expires_at)

    def test_garbage_token_returns_none(self):
        with app.app_context():
            self.assertIsNone(verify_staff_token('not-a-real-token'))
            self.assertIsNone(verify_staff_token(''))
            self.assertIsNone(verify_staff_token(None))

    def test_expired_token_returns_none(self):
        with app.app_context():
            token, _ = generate_staff_token(1, 'staff@example.com')
            self.assertIsNone(verify_staff_token(token, max_age=-1))


if __name__ == '__main__':
    unittest.main()
