import os
import json
import tempfile
import unittest

_FD, _DB = tempfile.mkstemp(suffix='.db', prefix='staffreq_it_')
os.close(_FD)
os.environ['DATABASE_PATH'] = _DB
os.environ.setdefault('SECRET_KEY', 'test-secret-key')

from app import app  # noqa: E402
from models import db, Breed, Dog, StaffUser, AdoptionRequest, RequestStatus  # noqa: E402
from models.dog import AdoptionStatus  # noqa: E402
from auth import generate_staff_token  # noqa: E402


class TestStaffRequestEndpoints(unittest.TestCase):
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
            d1 = Dog(name='Buddy', breed_id=breed.id, gender='Male', status=AdoptionStatus.PENDING)
            d2 = Dog(name='Luna', breed_id=breed.id, gender='Female', status=AdoptionStatus.ADOPTED)
            db.session.add_all([d1, d2])
            db.session.flush()
            r1 = AdoptionRequest(dog_id=d1.id, applicant_name='Jane Doe',
                                 applicant_email='jane@example.com', applicant_phone='555-1',
                                 message='Please let me adopt Buddy',
                                 status=RequestStatus.SUBMITTED,
                                 reference_code=AdoptionRequest.generate_reference_code())
            r2 = AdoptionRequest(dog_id=d2.id, applicant_name='Bob Smith',
                                 applicant_email='bob@example.com',
                                 status=RequestStatus.APPROVED,
                                 reference_code=AdoptionRequest.generate_reference_code())
            db.session.add_all([r1, r2])
            db.session.commit()
            self.r1_id, self.r2_id = r1.id, r2.id
            self.token, _ = generate_staff_token(1, 'staff@example.com')

    def _auth(self):
        return {'Authorization': f'Bearer {self.token}'}

    # --- auth (AC3) ---
    def test_list_requires_auth(self):
        self.assertEqual(self.client.get('/api/staff/adoption-requests').status_code, 401)

    def test_detail_requires_auth(self):
        self.assertEqual(
            self.client.get(f'/api/staff/adoption-requests/{self.r1_id}').status_code, 401)

    # --- list (AC1) ---
    def test_list_returns_all(self):
        resp = self.client.get('/api/staff/adoption-requests', headers=self._auth())
        self.assertEqual(resp.status_code, 200)
        reqs = json.loads(resp.data)['requests']
        self.assertEqual(len(reqs), 2)
        item = reqs[0]
        self.assertEqual(set(item.keys()), {'id', 'reference_code', 'status', 'created_at', 'dog', 'applicant'})
        self.assertEqual(set(item['dog'].keys()), {'id', 'name'})
        self.assertEqual(set(item['applicant'].keys()), {'name', 'email'})

    def test_list_status_filter(self):
        resp = self.client.get('/api/staff/adoption-requests?status=submitted', headers=self._auth())
        reqs = json.loads(resp.data)['requests']
        self.assertEqual(len(reqs), 1)
        self.assertEqual(reqs[0]['status'], 'SUBMITTED')

    def test_list_invalid_status_400(self):
        resp = self.client.get('/api/staff/adoption-requests?status=bogus', headers=self._auth())
        self.assertEqual(resp.status_code, 400)

    # --- detail (AC2) ---
    def test_detail_full_record(self):
        resp = self.client.get(f'/api/staff/adoption-requests/{self.r1_id}', headers=self._auth())
        self.assertEqual(resp.status_code, 200)
        body = json.loads(resp.data)
        self.assertEqual(body['applicant']['message'], 'Please let me adopt Buddy')
        self.assertEqual(body['applicant']['phone'], '555-1')
        self.assertEqual(body['dog']['name'], 'Buddy')
        self.assertEqual(body['dog']['breed'], 'Labrador')
        self.assertEqual(body['status'], 'SUBMITTED')

    def test_detail_unknown_404(self):
        resp = self.client.get('/api/staff/adoption-requests/999999', headers=self._auth())
        self.assertEqual(resp.status_code, 404)


if __name__ == '__main__':
    unittest.main()
