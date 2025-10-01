from flask import Blueprint, request, jsonify
from flask_jwt_extended import create_access_token, jwt_required, get_jwt_identity
from app import db, bcrypt
from app.models import User, Brewery, Tour
from datetime import datetime
import re

# ------------------------------
# Main Routes
# ------------------------------
main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    return jsonify({'message': 'Kenya Brew Trails API', 'version': '1.0.0'})


# ------------------------------
# Auth Routes
# ------------------------------
auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/register', methods=['POST'])
def register():
    try:
        data = request.get_json()

        if not data.get("email") or not data.get("password"):
            return jsonify({"error": "Email and password required"}), 400

        # Check if user already exists
        existing_user = User.query.filter_by(email=data["email"]).first()
        if existing_user:
            return jsonify({"error": "User already exists"}), 409

        # Hash password
        hashed_password = bcrypt.generate_password_hash(data["password"]).decode("utf-8")

        new_user = User(
            name=data.get("name"),
            email=data["email"],
            password=hashed_password,
            created_at=datetime.utcnow()
        )
        db.session.add(new_user)
        db.session.commit()

        return jsonify({"message": "User registered successfully"}), 201

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@auth_bp.route('/login', methods=['POST'])
def login():
    try:
        data = request.get_json()
        user = User.query.filter_by(email=data.get("email")).first()

        if not user or not bcrypt.check_password_hash(user.password, data.get("password", "")):
            return jsonify({"error": "Invalid credentials"}), 401

        token = create_access_token(identity=user.id)
        return jsonify({"token": token, "message": "Login successful"}), 200

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ------------------------------
# Breweries Routes
# ------------------------------
breweries_bp = Blueprint('breweries', __name__)

@breweries_bp.route('/', methods=['GET'])
def get_breweries():
    breweries = Brewery.query.all()
    return jsonify([{"id": b.id, "name": b.name, "location": b.location} for b in breweries]), 200


# ------------------------------
# Tours Routes
# ------------------------------
tours_bp = Blueprint('tours', __name__)

@tours_bp.route('/', methods=['GET'])
def get_tours():
    tours = Tour.query.all()
    return jsonify([{"id": t.id, "name": t.name, "price": t.price} for t in tours]), 200


# ------------------------------
# Bookings Routes
# ------------------------------
bookings_bp = Blueprint('bookings', __name__)

@bookings_bp.route('/', methods=['GET'])
@jwt_required()
def get_bookings():
    user_id = get_jwt_identity()
    # Here you'd normally query Booking model with user_id
    return jsonify({'message': f'Bookings for user {user_id}'}), 200


# ------------------------------
# Payments Routes
# ------------------------------
payments_bp = Blueprint('payments', __name__)

@payments_bp.route('/initiate', methods=['POST'])
@jwt_required()
def initiate_payment():
    user_id = get_jwt_identity()
    # Payment initiation logic (e.g., M-Pesa integration)
    return jsonify({'message': f'Payment initiated by user {user_id}'}), 200


# ------------------------------
# Admin Routes
# ------------------------------
admin_bp = Blueprint('admin', __name__)

@admin_bp.route('/login', methods=['POST'])
def admin_login():
    data = request.get_json()
    # Simple admin login logic placeholder
    if data.get("username") == "admin" and data.get("password") == "admin123":
        token = create_access_token(identity="admin")
        return jsonify({"token": token, "message": "Admin login successful"}), 200
    return jsonify({"error": "Invalid admin credentials"}), 401
