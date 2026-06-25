import unittest

from flask import Flask
from sqlalchemy.exc import IntegrityError

from models import db, StaffUser


def make_app():
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    return app


class TestStaffUserPassword(unittest.TestCase):
    def test_set_password_hashes_not_plaintext(self):
        u = StaffUser(email='staff@example.com')
        u.set_password('secret123')
        self.assertIsNotNone(u.password_hash)
        self.assertNotEqual(u.password_hash, 'secret123')
        self.assertNotIn('secret123', u.password_hash)

    def test_check_password_roundtrip(self):
        u = StaffUser(email='staff@example.com')
        u.set_password('secret123')
        self.assertTrue(u.check_password('secret123'))
        self.assertFalse(u.check_password('wrong-password'))

    def test_short_password_rejected(self):
        u = StaffUser(email='staff@example.com')
        with self.assertRaises(ValueError):
            u.set_password('short')

    def test_check_password_false_when_unset(self):
        u = StaffUser(email='staff@example.com')
        self.assertFalse(u.check_password('anything'))


class TestStaffUserEmail(unittest.TestCase):
    def test_email_normalized(self):
        u = StaffUser(email='  Staff@Example.COM ')
        self.assertEqual(u.email, 'staff@example.com')

    def test_invalid_email_raises(self):
        for bad in ['nope', 'a@b', '@x.com']:
            with self.subTest(email=bad):
                with self.assertRaises(ValueError):
                    StaffUser(email=bad)


class TestStaffUserPersistence(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _staff(self, email):
        u = StaffUser(email=email)
        u.set_password('secret123')
        return u

    def test_no_plaintext_persisted(self):
        db.session.add(self._staff('staff@example.com'))
        db.session.commit()
        row = StaffUser.query.first()
        self.assertNotIn('secret123', row.password_hash)
        self.assertTrue(row.check_password('secret123'))

    def test_unique_email_constraint(self):
        db.session.add(self._staff('staff@example.com'))
        db.session.commit()
        db.session.add(self._staff('staff@example.com'))
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()


if __name__ == '__main__':
    unittest.main()
