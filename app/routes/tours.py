from flask import Blueprint, request, jsonify
from app import db
from app.models import Tour

tours_bp = Blueprint('tours', __name__)

@tours_bp.route('/', methods=['GET'])
def get_tours():
    try:
        tours = Tour.query.filter_by(is_active=True).all()
        return jsonify({
            'tours': [tour.to_dict() for tour in tours]
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@tours_bp.route('/<int:tour_id>', methods=['GET'])
def get_tour(tour_id):
    try:
        tour = Tour.query.get_or_404(tour_id)
        return jsonify({'tour': tour.to_dict()}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500