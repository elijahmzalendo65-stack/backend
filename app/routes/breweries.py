from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db
from app.models import Brewery, Review

breweries_bp = Blueprint('breweries', __name__)

@breweries_bp.route('/', methods=['GET'])
def get_breweries():
    try:
        breweries = Brewery.query.filter_by(is_active=True).all()
        return jsonify({
            'breweries': [brewery.to_dict() for brewery in breweries]
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@breweries_bp.route('/<int:brewery_id>', methods=['GET'])
def get_brewery(brewery_id):
    try:
        brewery = Brewery.query.get_or_404(brewery_id)
        return jsonify({'brewery': brewery.to_dict()}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@breweries_bp.route('/<int:brewery_id>/reviews', methods=['GET'])
def get_brewery_reviews(brewery_id):
    try:
        reviews = Review.query.filter_by(brewery_id=brewery_id).all()
        return jsonify({
            'reviews': [review.to_dict() for review in reviews]
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@breweries_bp.route('/<int:brewery_id>/reviews', methods=['POST'])
@jwt_required()
def create_review(brewery_id):
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        review = Review(
            user_id=user_id,
            brewery_id=brewery_id,
            rating=data.get('rating'),
            comment=data.get('comment')
        )
        
        db.session.add(review)
        db.session.commit()
        
        return jsonify({
            'message': 'Review created successfully',
            'review': review.to_dict()
        }), 201
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500