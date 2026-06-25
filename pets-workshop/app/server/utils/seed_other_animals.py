import os
import sys

# Allow importing from models (sibling of utils' parent).
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from flask import Flask
from models import init_db, db, Breed, Dog
from models.dog import AdoptionStatus

# Breeds to ensure exist (descriptions must be >= 10 chars per model validation).
CAT_BREEDS = {
    'Domestic Shorthair': 'A common, friendly short-haired cat breed.',
    'Siamese': 'A vocal, affectionate cat breed with striking points.',
    'Maine Coon': 'A large, gentle long-haired cat breed.',
}
GOAT_BREEDS = {
    'Nigerian Dwarf': 'A small, friendly dairy goat breed.',
    'Pygmy Goat': 'A compact, hardy companion goat breed.',
}

# (name, breed, age, gender, description, species). Kittens = cats with age 0.
ANIMALS = [
    ('Whiskers', 'Domestic Shorthair', 4, 'Female', 'A calm lap cat who loves sunny windows.', 'cat'),
    ('Mochi', 'Siamese', 3, 'Male', 'A chatty Siamese who follows you everywhere.', 'cat'),
    ('Cleo', 'Maine Coon', 5, 'Female', 'A majestic, gentle giant of a cat.', 'cat'),
    ('Pebble', 'Domestic Shorthair', 0, 'Male', 'A playful kitten still learning to pounce.', 'cat'),
    ('Luna', 'Domestic Shorthair', 0, 'Female', 'A tiny kitten who purrs at the slightest touch.', 'cat'),
    ('Biscuit', 'Siamese', 0, 'Male', 'A curious kitten with endless energy.', 'cat'),
    ('Billy', 'Nigerian Dwarf', 2, 'Male', 'A friendly goat who loves head scratches.', 'goat'),
    ('Daisy', 'Pygmy Goat', 3, 'Female', 'A curious goat with a big personality.', 'goat'),
    ('Gruff', 'Nigerian Dwarf', 4, 'Male', 'A sturdy goat who enjoys climbing on everything.', 'goat'),
]


def create_app():
    app = Flask(__name__)
    server_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.environ.get('DATABASE_PATH', os.path.join(server_dir, 'dogshelter.db'))
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    init_db(app)
    return app


def _ensure_breeds(breed_map):
    for name, desc in breed_map.items():
        if not Breed.query.filter_by(name=name).first():
            db.session.add(Breed(name=name, description=desc))
    db.session.commit()


def seed_other_animals():
    """Add cats (incl. kittens) and goats. Idempotent: skips if non-dogs exist."""
    app = create_app()
    with app.app_context():
        existing = Dog.query.filter(Dog.species.in_(['cat', 'goat'])).count()
        if existing > 0:
            print(f"Database already contains {existing} cats/goats. Skipping seed.")
            return

        _ensure_breeds(CAT_BREEDS)
        _ensure_breeds(GOAT_BREEDS)
        breed_id = {b.name: b.id for b in Breed.query.all()}

        for name, breed, age, gender, desc, species in ANIMALS:
            db.session.add(Dog(
                name=name,
                breed_id=breed_id.get(breed),
                age=age,
                gender=gender,
                description=desc,
                species=species,
                status=AdoptionStatus.AVAILABLE,
                # No Dog CEO photos for cats/goats; frontend shows the SVG fallback.
                image_url=None,
            ))
        db.session.commit()

        cats = Dog.query.filter_by(species='cat').count()
        kittens = Dog.query.filter(Dog.species == 'cat', Dog.age == 0).count()
        goats = Dog.query.filter_by(species='goat').count()
        print(f"Seeded {cats} cats ({kittens} kittens) and {goats} goats.")


if __name__ == '__main__':
    seed_other_animals()
