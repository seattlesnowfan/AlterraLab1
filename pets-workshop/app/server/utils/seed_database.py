import csv
import os
import sys
import json
import hashlib
import random
import urllib.request
from datetime import datetime, timedelta
from collections import defaultdict

# Add the parent directory to sys.path to allow importing from models
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask
from models import init_db, db, Breed, Dog
from models.dog import AdoptionStatus

# --- Dog photos (Epic 6) -------------------------------------------------
# Map shelter breed names to Dog CEO breed paths (master or master/sub).
DOG_CEO_BASE = 'https://dog.ceo/api'
BREED_SLUGS = {
    'Labrador Retriever': 'labrador',
    'French Bulldog': 'bulldog/french',
    'Golden Retriever': 'retriever/golden',
    'German Shepherd': 'germanshepherd',
    'Bulldog (English Bulldog)': 'bulldog/english',
    'Poodle': 'poodle/standard',
    'Beagle': 'beagle',
    'Rottweiler': 'rottweiler',
    'Yorkshire Terrier (Yorkie)': 'terrier/yorkshire',
    'Dachshund': 'dachshund',
    'Pembroke Welsh Corgi': 'corgi/cardigan',
    'Boxer': 'boxer',
    'Shih Tzu': 'shihtzu',
    'Chihuahua': 'chihuahua',
    'Siberian Husky': 'husky',
    'Australian Shepherd': 'australian/shepherd',
    'Doberman Pinscher': 'doberman',
    'Miniature Schnauzer': 'schnauzer/miniature',
    'American Staffordshire Terrier': 'terrier/american',
    'Pit Bull': 'pitbull',
}


def _get_json(url, timeout=10):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


def _fetch_breed_images(slug):
    """All Dog CEO image URLs for a breed path, or [] on failure."""
    if not slug:
        return []
    data = _get_json(f'{DOG_CEO_BASE}/breed/{slug}/images')
    if data and data.get('status') == 'success' and isinstance(data.get('message'), list):
        return data['message']
    return []


def _fetch_generic_images(n=12):
    """Fallback pool of random dog photos for unmapped/unavailable breeds."""
    urls = []
    for _ in range(n):
        data = _get_json(f'{DOG_CEO_BASE}/breeds/image/random')
        if data and data.get('status') == 'success':
            urls.append(data['message'])
    return urls


def _pick_for(key, urls):
    """Deterministic pick from a URL list, keyed by the dog (stable across reseeds)."""
    if not urls:
        return None
    h = int(hashlib.md5(key.encode()).hexdigest(), 16)
    return urls[h % len(urls)]


def populate_dog_images():
    """Assign each dog a breed-accurate Dog CEO photo URL. Resilient: any network
    failure leaves image_url = None (the frontend falls back to a local SVG)."""
    app = create_app()
    with app.app_context():
        breed_names = {b.id: b.name for b in Breed.query.all()}
        dogs = Dog.query.all()
        cache = {}          # slug -> [urls]
        generic = None
        for dog in dogs:
            if dog.image_url:
                continue
            slug = BREED_SLUGS.get(breed_names.get(dog.breed_id))
            if slug not in cache:
                cache[slug] = _fetch_breed_images(slug)
            urls = cache[slug]
            if not urls:
                if generic is None:
                    generic = _fetch_generic_images()
                urls = generic
            dog.image_url = _pick_for(f'{dog.id}-{dog.name}', urls)
        db.session.commit()
        filled = sum(1 for d in dogs if d.image_url)
        print(f"Populated photos for {filled}/{len(dogs)} dogs.")

def create_app():
    """Create and configure Flask app for database operations"""
    app = Flask(__name__)
    
    # Get the server directory path (one level up from utils)
    server_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    
    db_path = os.environ.get('DATABASE_PATH', os.path.join(server_dir, 'dogshelter.db'))
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    
    # Initialize the database with the app
    init_db(app)
    
    return app

def create_breeds():
    """Seed the database with breeds from the CSV file"""
    app = create_app()
    
    # Path to the CSV file
    csv_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
                           'models', 'breeds.csv')
    
    with app.app_context():
        # Check if breeds already exist
        existing_breeds = Breed.query.count()
        if existing_breeds > 0:
            print(f"Database already contains {existing_breeds} breeds. Skipping seed.")
            return
        
        # Read the CSV file and add breeds to the database
        with open(csv_path, 'r') as file:
            csv_reader = csv.DictReader(file)
            for row in csv_reader:
                breed = Breed(name=row['Breed'], description=row['Description'])
                db.session.add(breed)
            
            # Commit the changes
            db.session.commit()
            
        # Verify the seeding
        breed_count = Breed.query.count()
        print(f"Successfully seeded {breed_count} breeds to the database.")

def create_dogs():
    """Seed the database with dogs from the CSV file, ensuring at least 3 dogs per breed"""
    app = create_app()
    
    # Path to the CSV file
    csv_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 
                           'models', 'dogs.csv')
    
    with app.app_context():
        # Check if dogs already exist
        existing_dogs = Dog.query.count()
        if existing_dogs > 0:
            print(f"Database already contains {existing_dogs} dogs. Skipping seed.")
            return
        
        # Get all breeds from the database
        breeds = Breed.query.all()
        if not breeds:
            print("No breeds found in database. Please seed breeds first.")
            return
        
        # Track how many dogs are assigned to each breed
        breed_counts = defaultdict(int)

        # Guarantee a minimum number of AVAILABLE dogs so the homepage's first
        # page (PAGE_SIZE = 6) is fully populated with adoptable dogs and the
        # adoption-request flow is demoable. The rest keep a random status.
        MIN_AVAILABLE_DOGS = 6
        available_created = [0]

        # Read the CSV file
        dogs_data = []
        with open(csv_path, 'r') as file:
            csv_reader = csv.DictReader(file)
            for row in csv_reader:
                dogs_data.append(row)

        def create_dog(dog_info, breed_id):
            """Helper function to create a dog with consistent attributes"""
            # Force the first MIN_AVAILABLE_DOGS dogs to AVAILABLE, then randomize.
            if available_created[0] < MIN_AVAILABLE_DOGS:
                status = AdoptionStatus.AVAILABLE
            else:
                status = random.choice(list(AdoptionStatus))
            if status == AdoptionStatus.AVAILABLE:
                available_created[0] += 1

            dog = Dog(
                name=dog_info['Name'],
                description=dog_info['Description'],
                breed_id=breed_id,
                age=int(dog_info['Age']),
                gender=dog_info['Gender'],
                status=status,
                intake_date=datetime.now() - timedelta(days=random.randint(1, 365))
            )
            db.session.add(dog)
            breed_counts[breed_id] += 1
            return dog
        
        # First pass: assign at least 3 dogs to each breed
        for breed in breeds:
            # Get 3 random dogs that haven't been assigned yet
            for _ in range(3):
                if not dogs_data:
                    break
                
                dog_info = random.choice(dogs_data)
                dogs_data.remove(dog_info)
                
                create_dog(dog_info, breed.id)
        
        # Second pass: assign remaining dogs randomly
        for dog_info in dogs_data:
            breed = random.choice(breeds)
            create_dog(dog_info, breed.id)
        
        # Commit all the changes
        db.session.commit()
        
        # Verify the seeding
        dog_count = Dog.query.count()
        print(f"Successfully seeded {dog_count} dogs to the database.")
        
        # Print distribution of dogs across breeds
        for breed in breeds:
            count = breed_counts[breed.id]
            print(f"Breed '{breed.name}': {count} dogs")

def seed_database():
    """Run all seeding functions in the correct order"""
    create_breeds()
    create_dogs()
    populate_dog_images()

if __name__ == '__main__':
    seed_database()