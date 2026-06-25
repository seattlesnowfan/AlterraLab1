import os
import json
import tempfile
import unittest

_FD, _DB = tempfile.mkstemp(suffix='.db', prefix='lookup_it_')
os.close(_FD)
os.environ['DATABASE_PATH'] = _DB
os.environ.setdefault('SECRET_KEY', 'test-secret-key')

from app import app  # noqa: E402
from models import db, Breed, Dog, AdoptionRequest, RequestStatus  # noqa: E402
from models.dog import AdoptionStatus  # noqa: E402


class TestLookup(unittest.TestCase):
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
            breed = Breed(name='Labrador', description='A friendly retriever breed.')
            db.session.add(breed)
            db.session.flush()
            dog = Dog(name='Buddy', breed_id=breed.id, gender='Male',
                      status=AdoptionStatus.PENDING)
            db.session.add(dog)
            db.session.flush()
            self.ref = AdoptionRequest.generate_reference_code()
            req = AdoptionRequest(dog_id=dog.id, applicant_name='Jane Doe',
                                  applicant_email='jane@example.com',
                                  status=RequestStatus.SUBMITTED,
                                  reference_code=self.ref)
            db.session.add(req)
            db.session.commit()
            self.dog_id = dog.id

    def _lookup(self, reference, email):
        return self.client.get('/api/adoption-requests/lookup',
                               query_string={'reference': reference, 'email': email})

    def test_match_returns_status(self):
        # Mixed-case email + reference should still match (normalized).
        resp = self._lookup(self.ref.lower(), 'JANE@Example.com')
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.data)
        self.assertTrue(body['found'])
        self.assertEqual(body['status'], 'SUBMITTED')
        self.assertEqual(body['dog'], {'id': self.dog_id, 'name': 'Buddy'})
        self.assertIn('created_at', body)

    def test_wrong_email_not_found(self):
        resp = self._lookup(self.ref, 'bob@example.com')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(json.loads(resp.data)['found'])

    def test_wrong_reference_not_found(self):
        resp = self._lookup('ADOPT-DEADBEEF99', 'jane@example.com')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(json.loads(resp.data)['found'])

    def test_anti_enumeration_identical_bodies(self):
        # Wrong reference vs wrong email must be byte-identical (FR15).
        wrong_ref = self._lookup('ADOPT-DEADBEEF99', 'jane@example.com').data
        wrong_email = self._lookup(self.ref, 'nobody@example.com').data
        missing = self._lookup('', '').data
        self.assertEqual(wrong_ref, wrong_email)
        self.assertEqual(wrong_ref, missing)


if __name__ == '__main__':
    unittest.main()
