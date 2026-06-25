import os
import json
import tempfile
import unittest
from unittest.mock import patch
from sqlalchemy.exc import OperationalError

# Bind to a throwaway file-based SQLite DB BEFORE importing the app, so this
# integration test uses a real DB and never touches the committed dogshelter.db.
_TMP_DB_FD, _TMP_DB_PATH = tempfile.mkstemp(suffix='.db', prefix='adoption_it_')
os.close(_TMP_DB_FD)
os.environ['DATABASE_PATH'] = _TMP_DB_PATH

from app import app  # noqa: E402
from models import db, Breed, Dog, AdoptionRequest, RequestStatus  # noqa: E402
from models.dog import AdoptionStatus  # noqa: E402


class TestSubmitAdoptionRequest(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        try:
            os.remove(_TMP_DB_PATH)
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
            self.breed_id = breed.id
            available = Dog(name='Buddy', breed_id=breed.id, gender='Male',
                            status=AdoptionStatus.AVAILABLE)
            adopted = Dog(name='Rex', breed_id=breed.id, gender='Male',
                          status=AdoptionStatus.ADOPTED)
            db.session.add_all([available, adopted])
            db.session.commit()
            self.available_id = available.id
            self.adopted_id = adopted.id

    def _post(self, payload):
        return self.client.post('/api/adoption-requests', json=payload)

    def _valid(self, dog_id):
        return {'dog_id': dog_id, 'name': 'Jane Doe', 'email': 'Jane@Example.com',
                'phone': '555-1234', 'message': 'I would love to adopt!'}

    def test_submit_success(self):
        resp = self._post(self._valid(self.available_id))
        self.assertEqual(resp.status_code, 201)
        body = json.loads(resp.data)
        self.assertEqual(body['status'], 'SUBMITTED')
        self.assertRegex(body['reference_code'], r'^ADOPT-[0-9A-F]{10}$')
        with app.app_context():
            dog = db.session.get(Dog, self.available_id)
            self.assertEqual(dog.status, AdoptionStatus.PENDING)  # I1
            reqs = AdoptionRequest.query.filter_by(dog_id=self.available_id).all()
            self.assertEqual(len(reqs), 1)
            self.assertEqual(reqs[0].status, RequestStatus.SUBMITTED)
            self.assertEqual(reqs[0].applicant_email, 'jane@example.com')  # normalized

    def test_second_submit_same_dog_conflicts(self):
        self.assertEqual(self._post(self._valid(self.available_id)).status_code, 201)
        resp = self._post(self._valid(self.available_id))
        self.assertEqual(resp.status_code, 409)  # I3 / compare-and-set guard
        with app.app_context():
            self.assertEqual(
                AdoptionRequest.query.filter_by(dog_id=self.available_id).count(), 1)
            self.assertEqual(
                db.session.get(Dog, self.available_id).status, AdoptionStatus.PENDING)

    def test_submit_unknown_dog_404(self):
        self.assertEqual(self._post(self._valid(999999)).status_code, 404)

    def test_submit_unavailable_dog_409(self):
        resp = self._post(self._valid(self.adopted_id))
        self.assertEqual(resp.status_code, 409)

    def test_validation_errors_400(self):
        resp = self._post({'dog_id': 'nope', 'name': 'A', 'email': 'bad'})
        self.assertEqual(resp.status_code, 400)
        fields = json.loads(resp.data)['fields']
        self.assertIn('dog_id', fields)
        self.assertIn('name', fields)
        self.assertIn('email', fields)

    def test_db_lock_contention_returns_503_not_500(self):
        # CR-1: a persistent "database is locked" must degrade to a clean, retryable
        # 503 — never an unhandled 500. The dog exists (404 check passes via session.get),
        # then the compare-and-set update raises OperationalError on every retry.
        import app as app_module
        lock_error = OperationalError('UPDATE', {}, Exception('database is locked'))
        with patch.object(app_module.db.session, 'query', side_effect=lock_error):
            resp = self._post(self._valid(self.available_id))
        self.assertEqual(resp.status_code, 503)
        # The dog must remain AVAILABLE (no partial write leaked through).
        with app.app_context():
            self.assertEqual(
                db.session.get(Dog, self.available_id).status, AdoptionStatus.AVAILABLE)


if __name__ == '__main__':
    unittest.main()
