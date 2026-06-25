import os
from datetime import datetime
from typing import Dict, List, Any, Optional
from flask import Flask, jsonify, request, Response, g
from sqlalchemy.exc import IntegrityError, OperationalError
from models import init_db, db, Dog, Breed, AdoptionRequest, RequestStatus, StaffUser
from models.dog import AdoptionStatus
from models.adoption_request import _EMAIL_RE
from auth import generate_staff_token, require_staff

# Get the server directory path
base_dir: str = os.path.abspath(os.path.dirname(__file__))

app: Flask = Flask(__name__)
db_path: str = os.environ.get('DATABASE_PATH', os.path.join(base_dir, 'dogshelter.db'))
app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# Signing key for stateless staff tokens (ADR-1). Set SECRET_KEY in any real env.
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-insecure-secret-change-me')

# Initialize the database with the app
init_db(app)

@app.route('/api/dogs', methods=['GET'])
def get_dogs() -> Response:
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 6, type=int)
    page = max(1, page)
    per_page = max(1, min(per_page, 100))

    query = db.session.query(
        Dog.id, 
        Dog.name, 
        Breed.name.label('breed')
    ).join(Breed, Dog.breed_id == Breed.id)
    
    total = query.count()
    dogs_query = query.offset((page - 1) * per_page).limit(per_page).all()
    
    dogs_list: List[Dict[str, Any]] = [
        {
            'id': dog.id,
            'name': dog.name,
            'breed': dog.breed
        }
        for dog in dogs_query
    ]
    
    return jsonify({
        'dogs': dogs_list,
        'page': page,
        'per_page': per_page,
        'total': total,
        'total_pages': max(1, -(-total // per_page))
    })

@app.route('/api/dogs/<int:id>', methods=['GET'])
def get_dog(id: int) -> tuple[Response, int] | Response:
    # Query the specific dog by ID and join with breed to get breed name
    dog_query = db.session.query(
        Dog.id,
        Dog.name,
        Breed.name.label('breed'),
        Dog.age,
        Dog.description,
        Dog.gender,
        Dog.status
    ).join(Breed, Dog.breed_id == Breed.id).filter(Dog.id == id).first()
    
    # Return 404 if dog not found
    if not dog_query:
        return jsonify({"error": "Dog not found"}), 404
    
    # Convert the result to a dictionary
    dog: Dict[str, Any] = {
        'id': dog_query.id,
        'name': dog_query.name,
        'breed': dog_query.breed,
        'age': dog_query.age,
        'description': dog_query.description,
        'gender': dog_query.gender,
        'status': dog_query.status.name
    }
    
    return jsonify(dog)

## HERE

@app.route('/api/adoption-requests', methods=['POST'])
def create_adoption_request() -> tuple[Response, int]:
    data: Dict[str, Any] = request.get_json(silent=True) or {}

    dog_id = data.get('dog_id')
    name = (data.get('name') or '').strip()
    email = (data.get('email') or '').strip()
    phone = data.get('phone')
    message = data.get('message')

    # Collect all field errors so the client gets a complete 400 (FR2).
    errors: Dict[str, str] = {}
    if not isinstance(dog_id, int) or isinstance(dog_id, bool):
        errors['dog_id'] = 'dog_id is required and must be an integer'
    if len(name) < 2:
        errors['name'] = 'Name must be at least 2 characters'
    if not _EMAIL_RE.match(email.lower()):
        errors['email'] = 'A valid email is required'
    if phone is not None and len(str(phone)) > 30:
        errors['phone'] = 'Phone must be at most 30 characters'
    if errors:
        return jsonify({'error': 'Validation failed', 'fields': errors}), 400

    # Dog must exist (AC2).
    dog: Optional[Dog] = db.session.get(Dog, dog_id)
    if dog is None:
        return jsonify({'error': 'Dog not found'}), 404

    # Atomic submit (I1/I2): compare-and-set the dog AVAILABLE -> PENDING, create the
    # request, and generate a unique reference code — all in one transaction. Retry the
    # whole transaction on the rare reference-code collision (rollback restores the dog).
    for _attempt in range(5):
        try:
            flipped = (
                db.session.query(Dog)
                .filter(Dog.id == dog_id, Dog.status == AdoptionStatus.AVAILABLE)
                .update({Dog.status: AdoptionStatus.PENDING}, synchronize_session=False)
            )
            if flipped == 0:
                # Dog is not AVAILABLE (already pending/adopted, or taken concurrently).
                db.session.rollback()
                return jsonify({'error': 'Dog is not available for adoption'}), 409

            adoption_request = AdoptionRequest(
                dog_id=dog_id,
                applicant_name=name,
                applicant_email=email,  # normalized (trim+lowercase) in the model
                applicant_phone=phone,
                message=message,
                status=RequestStatus.SUBMITTED,
                reference_code=AdoptionRequest.generate_reference_code(),
            )
            db.session.add(adoption_request)
            db.session.commit()

            return jsonify({
                'reference_code': adoption_request.reference_code,
                'status': adoption_request.status.name,
            }), 201
        except IntegrityError:
            # Reference-code collision (unique) or the partial-unique backstop (I3).
            db.session.rollback()
            continue
        except OperationalError:
            # SQLite write contention ("database is locked") under concurrent submits.
            # Roll back and retry: once the lock clears, either the compare-and-set
            # finds the dog no longer AVAILABLE (clean 409) or it succeeds (CR-1).
            db.session.rollback()
            continue

    # Retries exhausted (persistent collision or lock contention) — transient, retryable.
    return jsonify({'error': 'Could not create adoption request, please retry'}), 503

@app.route('/api/adoption-requests/lookup', methods=['GET'])
def lookup_adoption_request() -> tuple[Response, int]:
    # Public self-service status check (FR14). Anti-enumeration (FR15): every miss —
    # wrong reference, wrong email, or missing params — returns the SAME neutral 200 body,
    # so nothing reveals whether a reference or email exists.
    reference = (request.args.get('reference') or '').strip().upper()
    email = (request.args.get('email') or '').strip().lower()
    not_found: tuple[Response, int] = (jsonify({'found': False, 'status': None}), 200)

    if not reference or not email:
        return not_found

    row = (
        db.session.query(AdoptionRequest, Dog.name.label('dog_name'))
        .join(Dog, AdoptionRequest.dog_id == Dog.id)
        .filter(AdoptionRequest.reference_code == reference,
                AdoptionRequest.applicant_email == email)
        .first()
    )
    if row is None:
        return not_found

    req, dog_name = row
    return jsonify({
        'found': True,
        'status': req.status.name,
        'dog': {'id': req.dog_id, 'name': dog_name},
        'created_at': req.created_at.isoformat() if req.created_at else None,
    }), 200

@app.route('/api/staff/login', methods=['POST'])
def staff_login() -> tuple[Response, int]:
    data: Dict[str, Any] = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    password = data.get('password') or ''

    staff: Optional[StaffUser] = StaffUser.query.filter_by(email=email).first()
    # Generic failure for both unknown email and wrong password (no enumeration, NFR2).
    if staff is None or not staff.check_password(password):
        return jsonify({'error': 'Invalid email or password'}), 401

    token, expires_at = generate_staff_token(staff.id, staff.email)
    return jsonify({'token': token, 'expires_at': expires_at}), 200

@app.route('/api/staff/me', methods=['GET'])
@require_staff
def staff_me() -> tuple[Response, int]:
    # Session check for the BFF/staff UI; guarded by require_staff (FR7, I4).
    return jsonify({'email': g.staff.get('email'), 'sid': g.staff.get('sid')}), 200

@app.route('/api/staff/adoption-requests', methods=['GET'])
@require_staff
def staff_list_adoption_requests() -> tuple[Response, int]:
    # Optional status filter (FR9).
    status_param = request.args.get('status')
    status_filter: Optional[RequestStatus] = None
    if status_param:
        try:
            status_filter = RequestStatus[status_param.upper()]
        except KeyError:
            return jsonify({'error': 'Invalid status filter'}), 400

    query = (
        db.session.query(AdoptionRequest, Dog.name.label('dog_name'))
        .join(Dog, AdoptionRequest.dog_id == Dog.id)
    )
    if status_filter is not None:
        query = query.filter(AdoptionRequest.status == status_filter)
    query = query.order_by(AdoptionRequest.created_at.desc())

    requests_list: List[Dict[str, Any]] = [
        {
            'id': req.id,
            'reference_code': req.reference_code,
            'status': req.status.name,
            'created_at': req.created_at.isoformat() if req.created_at else None,
            'dog': {'id': req.dog_id, 'name': dog_name},
            'applicant': {'name': req.applicant_name, 'email': req.applicant_email},
        }
        for req, dog_name in query.all()
    ]
    return jsonify({'requests': requests_list}), 200

@app.route('/api/staff/adoption-requests/<int:id>', methods=['GET'])
@require_staff
def staff_get_adoption_request(id: int) -> tuple[Response, int]:
    row = (
        db.session.query(
            AdoptionRequest,
            Dog.name.label('dog_name'),
            Dog.status.label('dog_status'),
            Breed.name.label('breed'),
        )
        .join(Dog, AdoptionRequest.dog_id == Dog.id)
        .join(Breed, Dog.breed_id == Breed.id)
        .filter(AdoptionRequest.id == id)
        .first()
    )
    if row is None:
        return jsonify({'error': 'Adoption request not found'}), 404

    req, dog_name, dog_status, breed = row
    detail: Dict[str, Any] = {
        'id': req.id,
        'reference_code': req.reference_code,
        'status': req.status.name,
        'created_at': req.created_at.isoformat() if req.created_at else None,
        'decided_at': req.decided_at.isoformat() if req.decided_at else None,
        'dog': {
            'id': req.dog_id,
            'name': dog_name,
            'breed': breed,
            'status': dog_status.name if dog_status else None,
        },
        'applicant': {
            'name': req.applicant_name,
            'email': req.applicant_email,
            'phone': req.applicant_phone,
            'message': req.message,
        },
    }
    return jsonify(detail), 200

@app.route('/api/staff/adoption-requests/<int:id>/approve', methods=['POST'])
@require_staff
def staff_approve_request(id: int) -> tuple[Response, int]:
    req: Optional[AdoptionRequest] = db.session.get(AdoptionRequest, id)
    if req is None:
        return jsonify({'error': 'Adoption request not found'}), 404

    dog_id = req.dog_id
    try:
        # Guard + transition the request atomically (I2): only SUBMITTED -> APPROVED.
        decided = (
            db.session.query(AdoptionRequest)
            .filter(AdoptionRequest.id == id,
                    AdoptionRequest.status == RequestStatus.SUBMITTED)
            .update({AdoptionRequest.status: RequestStatus.APPROVED,
                     AdoptionRequest.decided_at: datetime.now()},
                    synchronize_session=False)
        )
        if decided == 0:
            db.session.rollback()
            return jsonify({'error': 'Request is not awaiting a decision'}), 409

        # Dog follows the request (I1): PENDING -> ADOPTED, same transaction.
        db.session.query(Dog).filter(
            Dog.id == dog_id, Dog.status == AdoptionStatus.PENDING
        ).update({Dog.status: AdoptionStatus.ADOPTED}, synchronize_session=False)
        db.session.commit()

        return jsonify({'id': id, 'status': 'APPROVED', 'dog_status': 'ADOPTED'}), 200
    except (IntegrityError, OperationalError):
        db.session.rollback()
        return jsonify({'error': 'Could not approve request, please retry'}), 503

@app.route('/api/staff/adoption-requests/<int:id>/reject', methods=['POST'])
@require_staff
def staff_reject_request(id: int) -> tuple[Response, int]:
    req: Optional[AdoptionRequest] = db.session.get(AdoptionRequest, id)
    if req is None:
        return jsonify({'error': 'Adoption request not found'}), 404

    dog_id = req.dog_id
    try:
        # Guard + transition the request atomically (I2): only SUBMITTED -> REJECTED.
        decided = (
            db.session.query(AdoptionRequest)
            .filter(AdoptionRequest.id == id,
                    AdoptionRequest.status == RequestStatus.SUBMITTED)
            .update({AdoptionRequest.status: RequestStatus.REJECTED,
                     AdoptionRequest.decided_at: datetime.now()},
                    synchronize_session=False)
        )
        if decided == 0:
            db.session.rollback()
            return jsonify({'error': 'Request is not awaiting a decision'}), 409

        # Dog follows the request (I1): PENDING -> AVAILABLE, freeing it for new requests (I3).
        db.session.query(Dog).filter(
            Dog.id == dog_id, Dog.status == AdoptionStatus.PENDING
        ).update({Dog.status: AdoptionStatus.AVAILABLE}, synchronize_session=False)
        db.session.commit()

        return jsonify({'id': id, 'status': 'REJECTED', 'dog_status': 'AVAILABLE'}), 200
    except (IntegrityError, OperationalError):
        db.session.rollback()
        return jsonify({'error': 'Could not reject request, please retry'}), 503

# Note (IR F1): logout is intentionally client-side only — the Astro BFF clears the
# cookie. A stateless token has nothing to invalidate server-side, so there is no
# /api/staff/logout route.

if __name__ == '__main__':
    app.run(debug=True, port=5100) # Port 5100 to avoid macOS conflicts
