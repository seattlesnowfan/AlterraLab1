import os
import json
import tempfile
import unittest

# Bind to a throwaway DB before importing the app, so this builds a fresh schema
# (with the image_url column) and never touches the committed dogshelter.db.
_FD, _DB = tempfile.mkstemp(suffix='.db', prefix='dogphotos_it_')
os.close(_FD)
os.environ['DATABASE_PATH'] = _DB

from app import app  # noqa: E402
from models import db, Breed, Dog  # noqa: E402
from models.dog import AdoptionStatus  # noqa: E402


class TestDogPhotoContract(unittest.TestCase):
    """Regression guard for Epic 6: the API must surface a stored Dog.image_url on
    both the list and detail endpoints. This is the failure mode behind a broken
    photo ("Photo unavailable" = the frontend fell back because image_url was
    missing/null in the response). Deterministic — no network to Dog CEO."""

    IMAGE_URL = 'https://images.dog.ceo/breeds/labrador/n02099712_1024.jpg'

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
                      status=AdoptionStatus.AVAILABLE, image_url=self.IMAGE_URL)
            no_photo = Dog(name='Rex', breed_id=breed.id, gender='Male',
                           status=AdoptionStatus.AVAILABLE, image_url=None)
            db.session.add_all([dog, no_photo])
            db.session.commit()
            self.dog_id = dog.id
            self.no_photo_id = no_photo.id

    def test_list_includes_image_url_key(self):
        # The key must always be present so the frontend can read dog.image_url.
        dogs = json.loads(self.client.get('/api/dogs').data)['dogs']
        self.assertTrue(dogs)
        for d in dogs:
            self.assertIn('image_url', d)

    def test_list_surfaces_stored_url(self):
        dogs = json.loads(self.client.get('/api/dogs?per_page=100').data)['dogs']
        by_id = {d['id']: d for d in dogs}
        self.assertEqual(by_id[self.dog_id]['image_url'], self.IMAGE_URL)
        # A dog without a photo reports null (frontend then shows the SVG fallback).
        self.assertIsNone(by_id[self.no_photo_id]['image_url'])

    def test_detail_surfaces_stored_url(self):
        body = json.loads(self.client.get(f'/api/dogs/{self.dog_id}').data)
        self.assertIn('image_url', body)
        self.assertEqual(body['image_url'], self.IMAGE_URL)


if __name__ == '__main__':
    unittest.main()
