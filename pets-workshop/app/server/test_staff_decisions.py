import os
import json
import tempfile
import unittest

_FD, _DB = tempfile.mkstemp(suffix='.db', prefix='staffdec_it_')
os.close(_FD)
os.environ['DATABASE_PATH'] = _DB
os.environ.setdefault('SECRET_KEY', 'test-secret-key')

from app import app  # noqa: E402
from models import db, Breed, Dog, AdoptionRequest, RequestStatus  # noqa: E402
from models.dog import AdoptionStatus  # noqa: E402
from auth import generate_staff_token  # noqa: E402


class TestApproveRequest(unittest.TestCase):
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
            # Dog is PENDING because a request was submitted for it.
            dog = Dog(name='Buddy', breed_id=breed.id, gender='Male',
                      status=AdoptionStatus.PENDING)
            db.session.add(dog)
            db.session.flush()
            req = AdoptionRequest(dog_id=dog.id, applicant_name='Jane Doe',
                                  applicant_email='jane@example.com',
                                  status=RequestStatus.SUBMITTED,
                                  reference_code=AdoptionRequest.generate_reference_code())
            db.session.add(req)
            db.session.commit()
            self.dog_id, self.req_id = dog.id, req.id
            self.token, _ = generate_staff_token(1, 'staff@example.com')

    def _approve(self, rid):
        return self.client.post(f'/api/staff/adoption-requests/{rid}/approve',
                                headers={'Authorization': f'Bearer {self.token}'})

    def test_approve_requires_auth(self):
        resp = self.client.post(f'/api/staff/adoption-requests/{self.req_id}/approve')
        self.assertEqual(resp.status_code, 401)

    def test_approve_success_transitions(self):
        resp = self._approve(self.req_id)
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.data)
        self.assertEqual(body['status'], 'APPROVED')
        self.assertEqual(body['dog_status'], 'ADOPTED')
        with app.app_context():
            self.assertEqual(db.session.get(AdoptionRequest, self.req_id).status,
                             RequestStatus.APPROVED)
            self.assertIsNotNone(db.session.get(AdoptionRequest, self.req_id).decided_at)
            self.assertEqual(db.session.get(Dog, self.dog_id).status, AdoptionStatus.ADOPTED)

    def test_approve_twice_conflicts(self):
        self.assertEqual(self._approve(self.req_id).status_code, 200)
        resp = self._approve(self.req_id)
        self.assertEqual(resp.status_code, 409)  # FR13 guard
        with app.app_context():
            # Still APPROVED / ADOPTED — no double processing.
            self.assertEqual(db.session.get(AdoptionRequest, self.req_id).status,
                             RequestStatus.APPROVED)
            self.assertEqual(db.session.get(Dog, self.dog_id).status, AdoptionStatus.ADOPTED)

    def test_approve_unknown_404(self):
        self.assertEqual(self._approve(999999).status_code, 404)


class TestRejectRequest(unittest.TestCase):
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
            req = AdoptionRequest(dog_id=dog.id, applicant_name='Jane Doe',
                                  applicant_email='jane@example.com',
                                  status=RequestStatus.SUBMITTED,
                                  reference_code=AdoptionRequest.generate_reference_code())
            db.session.add(req)
            db.session.commit()
            self.dog_id, self.req_id = dog.id, req.id
            self.token, _ = generate_staff_token(1, 'staff@example.com')

    def _auth(self):
        return {'Authorization': f'Bearer {self.token}'}

    def _reject(self, rid):
        return self.client.post(f'/api/staff/adoption-requests/{rid}/reject', headers=self._auth())

    def test_reject_requires_auth(self):
        resp = self.client.post(f'/api/staff/adoption-requests/{self.req_id}/reject')
        self.assertEqual(resp.status_code, 401)

    def test_reject_success_transitions(self):
        resp = self._reject(self.req_id)
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.data)
        self.assertEqual(body['status'], 'REJECTED')
        self.assertEqual(body['dog_status'], 'AVAILABLE')
        with app.app_context():
            self.assertEqual(db.session.get(AdoptionRequest, self.req_id).status,
                             RequestStatus.REJECTED)
            self.assertIsNotNone(db.session.get(AdoptionRequest, self.req_id).decided_at)
            self.assertEqual(db.session.get(Dog, self.dog_id).status, AdoptionStatus.AVAILABLE)

    def test_reject_twice_conflicts(self):
        self.assertEqual(self._reject(self.req_id).status_code, 200)
        self.assertEqual(self._reject(self.req_id).status_code, 409)

    def test_reject_unknown_404(self):
        self.assertEqual(self._reject(999999).status_code, 404)

    def test_dog_requestable_again_after_reject(self):
        # I3 loop: a rejected dog returns to AVAILABLE and can take a fresh request.
        self.assertEqual(self._reject(self.req_id).status_code, 200)
        resp = self.client.post('/api/adoption-requests',
                                json={'dog_id': self.dog_id, 'name': 'New Person',
                                      'email': 'new@example.com'})
        self.assertEqual(resp.status_code, 201)
        with app.app_context():
            self.assertEqual(db.session.get(Dog, self.dog_id).status, AdoptionStatus.PENDING)


if __name__ == '__main__':
    unittest.main()
