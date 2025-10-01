from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db
from app.models import Booking, Tour, User, Payment
from datetime import datetime
import json

bookings_bp = Blueprint('bookings', __name__)

@bookings_bp.route('/', methods=['GET'])
@jwt_required()
def get_user_bookings():
    """
    Get all bookings for the current user
    """
    try:
        user_id = get_jwt_identity()
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)
        status = request.args.get('status')
        
        # Build query
        query = Booking.query.filter_by(user_id=user_id)
        
        # Filter by status if provided
        if status:
            query = query.filter_by(status=status)
        
        # Order by creation date (newest first)
        query = query.order_by(Booking.created_at.desc())
        
        # Paginate results
        pagination = query.paginate(
            page=page, 
            per_page=per_page, 
            error_out=False
        )
        
        bookings = pagination.items
        
        return jsonify({
            'bookings': [booking.to_dict() for booking in bookings],
            'pagination': {
                'page': page,
                'per_page': per_page,
                'total': pagination.total,
                'pages': pagination.pages,
                'has_next': pagination.has_next,
                'has_prev': pagination.has_prev
            }
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/', methods=['POST'])
@jwt_required()
def create_booking():
    """
    Create a new booking
    """
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['tour_id', 'booking_date', 'participants']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        # Get tour
        tour = Tour.query.get(data.get('tour_id'))
        if not tour:
            return jsonify({'error': 'Tour not found'}), 404
        
        if not tour.is_active:
            return jsonify({'error': 'Tour is not available'}), 400
        
        # Validate participants
        participants = data.get('participants', 1)
        if participants < 1:
            return jsonify({'error': 'Number of participants must be at least 1'}), 400
        
        if participants > tour.max_participants:
            return jsonify({'error': f'Maximum participants for this tour is {tour.max_participants}'}), 400
        
        # Parse booking date
        try:
            booking_date = datetime.fromisoformat(data.get('booking_date').replace('Z', '+00:00'))
        except (ValueError, TypeError):
            return jsonify({'error': 'Invalid booking date format. Use ISO format.'}), 400
        
        # Check if booking date is in the future
        if booking_date < datetime.utcnow():
            return jsonify({'error': 'Booking date must be in the future'}), 400
        
        # Calculate total price
        total_price = tour.price * participants
        
        # Create booking
        booking = Booking(
            user_id=user_id,
            tour_id=tour.id,
            booking_date=booking_date,
            participants=participants,
            total_price=total_price,
            special_requests=data.get('special_requests', ''),
            status='pending'  # Will be confirmed after payment
        )
        
        db.session.add(booking)
        db.session.commit()
        
        return jsonify({
            'message': 'Booking created successfully. Please complete payment to confirm.',
            'booking': booking.to_dict()
        }), 201
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/<int:booking_id>', methods=['GET'])
@jwt_required()
def get_booking(booking_id):
    """
    Get specific booking details
    """
    try:
        user_id = get_jwt_identity()
        booking = Booking.query.get_or_404(booking_id)
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        return jsonify({'booking': booking.to_dict()}), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/<int:booking_id>', methods=['PUT'])
@jwt_required()
def update_booking(booking_id):
    """
    Update booking details
    """
    try:
        user_id = get_jwt_identity()
        booking = Booking.query.get_or_404(booking_id)
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        # Check if booking can be modified
        if booking.status not in ['pending', 'confirmed']:
            return jsonify({'error': 'Cannot modify cancelled or completed booking'}), 400
        
        data = request.get_json()
        
        # Update participants if provided
        if 'participants' in data:
            participants = data.get('participants')
            if participants < 1:
                return jsonify({'error': 'Number of participants must be at least 1'}), 400
            
            if participants > booking.tour.max_participants:
                return jsonify({'error': f'Maximum participants for this tour is {booking.tour.max_participants}'}), 400
            
            booking.participants = participants
            booking.total_price = booking.tour.price * participants
        
        # Update special requests if provided
        if 'special_requests' in data:
            booking.special_requests = data.get('special_requests')
        
        db.session.commit()
        
        return jsonify({
            'message': 'Booking updated successfully',
            'booking': booking.to_dict()
        }), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/<int:booking_id>', methods=['DELETE'])
@jwt_required()
def cancel_booking(booking_id):
    """
    Cancel a booking
    """
    try:
        user_id = get_jwt_identity()
        booking = Booking.query.get_or_404(booking_id)
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        # Check if booking can be cancelled
        if booking.status in ['cancelled', 'completed']:
            return jsonify({'error': f'Booking is already {booking.status}'}), 400
        
        # Check if booking date is too close (within 24 hours)
        time_until_booking = booking.booking_date - datetime.utcnow()
        if time_until_booking.total_seconds() < 24 * 3600:  # 24 hours
            return jsonify({'error': 'Cannot cancel booking within 24 hours of tour date'}), 400
        
        booking.status = 'cancelled'
        db.session.commit()
        
        return jsonify({'message': 'Booking cancelled successfully'}), 200
        
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/<int:booking_id>/payment-status', methods=['GET'])
@jwt_required()
def get_booking_payment_status(booking_id):
    """
    Get payment status for a booking
    """
    try:
        user_id = get_jwt_identity()
        booking = Booking.query.get_or_404(booking_id)
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        payment = Payment.query.filter_by(booking_id=booking_id).first()
        
        return jsonify({
            'booking_id': booking_id,
            'booking_status': booking.status,
            'payment': payment.to_dict() if payment else None
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@bookings_bp.route('/upcoming', methods=['GET'])
@jwt_required()
def get_upcoming_bookings():
    """
    Get upcoming bookings for the current user
    """
    try:
        user_id = get_jwt_identity()
        
        upcoming_bookings = Booking.query.filter(
            Booking.user_id == user_id,
            Booking.booking_date > datetime.utcnow(),
            Booking.status.in_(['confirmed', 'pending'])
        ).order_by(Booking.booking_date.asc()).all()
        
        return jsonify({
            'upcoming_bookings': [booking.to_dict() for booking in upcoming_bookings]
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500