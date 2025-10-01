from flask import Blueprint, jsonify
from datetime import datetime

main_bp = Blueprint('main', __name__)

@main_bp.route('/')
def index():
    return jsonify({
        'message': 'Kenya Brew Trails API',
        'version': '1.0.0',
        'endpoints': {
            'auth': '/api/auth',
            'breweries': '/api/breweries',
            'tours': '/api/tours',
            'bookings': '/api/bookings',
            'payments': '/api/payments',
            'admin': '/api/admin'
        }
    })

@main_bp.route('/health')
def health_check():
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.utcnow().isoformat()
    })
