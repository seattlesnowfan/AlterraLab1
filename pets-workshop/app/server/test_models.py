import re
import unittest

from flask import Flask
from sqlalchemy.exc import IntegrityError

from models import db, Breed, Dog, AdoptionRequest, RequestStatus
from models.dog import AdoptionStatus


def make_app():
    """Minimal app bound to an in-memory SQLite DB for model tests."""
    app = Flask(__name__)
    app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    db.init_app(app)
    return app


class TestRequestStatusEnum(unittest.TestCase):
    def test_members(self):
        self.assertEqual(
            {s.name for s in RequestStatus},
            {'SUBMITTED', 'APPROVED', 'REJECTED'},
        )

    def test_name_equals_value(self):
        for s in RequestStatus:
            self.assertEqual(s.name, s.value)


class TestAdoptionRequestValidation(unittest.TestCase):
    def test_name_too_short_raises(self):
        with self.assertRaises(ValueError):
            AdoptionRequest(applicant_name='A')

    def test_valid_name_passes(self):
        r = AdoptionRequest(applicant_name='Jane')
        self.assertEqual(r.applicant_name, 'Jane')

    def test_invalid_email_raises(self):
        for bad in ['not-an-email', 'a@b', 'a@b.', '@x.com', 'x y@z.com']:
            with self.subTest(email=bad):
                with self.assertRaises(ValueError):
                    AdoptionRequest(applicant_email=bad)

    def test_email_normalized(self):
        r = AdoptionRequest(applicant_email='  Jane.Doe@Example.COM ')
        self.assertEqual(r.applicant_email, 'jane.doe@example.com')


class TestReferenceCode(unittest.TestCase):
    def test_format(self):
        code = AdoptionRequest.generate_reference_code()
        self.assertRegex(code, r'^ADOPT-[0-9A-F]{10}$')
        self.assertLessEqual(len(code), 16)

    def test_uniqueness(self):
        codes = {AdoptionRequest.generate_reference_code() for _ in range(1000)}
        self.assertEqual(len(codes), 1000)


class TestPartialUniqueConstraint(unittest.TestCase):
    def setUp(self):
        self.app = make_app()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()
        breed = Breed(name='Labrador', description='A friendly retriever breed.')
        db.session.add(breed)
        db.session.flush()
        self.dog = Dog(name='Buddy', breed_id=breed.id, gender='Male',
                       status=AdoptionStatus.AVAILABLE)
        db.session.add(self.dog)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _request(self, status):
        return AdoptionRequest(
            dog_id=self.dog.id,
            applicant_name='Jane Doe',
            applicant_email='jane@example.com',
            status=status,
            reference_code=AdoptionRequest.generate_reference_code(),
        )

    def test_two_submitted_for_same_dog_rejected(self):
        db.session.add(self._request(RequestStatus.SUBMITTED))
        db.session.commit()
        db.session.add(self._request(RequestStatus.SUBMITTED))
        with self.assertRaises(IntegrityError):
            db.session.commit()
        db.session.rollback()

    def test_rejected_then_new_submitted_allowed(self):
        db.session.add(self._request(RequestStatus.REJECTED))
        db.session.commit()
        # A fresh SUBMITTED request for the same dog must be allowed.
        db.session.add(self._request(RequestStatus.SUBMITTED))
        db.session.commit()
        self.assertEqual(AdoptionRequest.query.filter_by(dog_id=self.dog.id).count(), 2)


if __name__ == '__main__':
    unittest.main()
