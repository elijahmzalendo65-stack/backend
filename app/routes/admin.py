from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, create_access_token
from app import db, bcrypt
from app.models import Admin, User, Brewery, Tour, Booking, Review, Payment
from datetime import datetime, timedelta
from sqlalchemy import func, desc

admin_bp = Blueprint('admin', __name__)

# --- Decorators ---

def require_admin():
    """Decorator to require admin privileges"""
    def wrapper(fn):
        @jwt_required()
        def decorator(*args, **kwargs):
            admin_id = get_jwt_identity()
            admin = Admin.query.get(admin_id)
            if not admin or not admin.is_active:
                return jsonify({'error': 'Admin access required'}), 403
            return fn(*args, **kwargs)
        return decorator
    return wrapper

def require_super_admin():
    """Decorator to require super admin privileges"""
    def wrapper(fn):
        @jwt_required()
        def decorator(*args, **kwargs):
            admin_id = get_jwt_identity()
            admin = Admin.query.get(admin_id)
            if not admin or not admin.is_active or admin.role != 'super_admin':
                return jsonify({'error': 'Super admin access required'}), 403
            return fn(*args, **kwargs)
        return decorator
    return wrapper

# --- Admin Authentication ---

@admin_bp.route('/register', methods=['POST'])
def admin_register():
    """Register initial super admin"""
    try:
        if Admin.query.first():
            return jsonify({'error': 'Admin registration is closed.'}), 403
        data = request.get_json()
        required_fields = ['username', 'email', 'password', 'first_name', 'last_name']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        admin = Admin(
            username=data['username'],
            email=data['email'],
            first_name=data['first_name'],
            last_name=data['last_name'],
            role='super_admin'
        )
        admin.set_password(data['password'])
        db.session.add(admin)
        db.session.commit()

        access_token = create_access_token(identity=admin.id)
        return jsonify({'message': 'Super admin registered successfully', 'admin': admin.to_dict(), 'access_token': access_token}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/login', methods=['POST'])
def admin_login():
    try:
        data = request.get_json()
        if not data.get('email') or not data.get('password'):
            return jsonify({'error': 'Email and password are required'}), 400
        admin = Admin.query.filter_by(email=data['email']).first()
        if admin and admin.check_password(data['password']):
            if not admin.is_active:
                return jsonify({'error': 'Admin account is deactivated'}), 403
            access_token = create_access_token(identity=admin.id)
            admin.update_login_time()
            return jsonify({'message': 'Admin login successful', 'admin': admin.to_dict(), 'access_token': access_token}), 200
        return jsonify({'error': 'Invalid email or password'}), 401
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/profile', methods=['GET'])
@require_admin()
def admin_profile():
    admin_id = get_jwt_identity()
    admin = Admin.query.get(admin_id)
    if not admin:
        return jsonify({'error': 'Admin not found'}), 404
    return jsonify({'admin': admin.to_dict()}), 200

@admin_bp.route('/change-password', methods=['POST'])
@require_admin()
def admin_change_password():
    try:
        admin = Admin.query.get(get_jwt_identity())
        if not admin:
            return jsonify({'error': 'Admin not found'}), 404
        data = request.get_json()
        if not data.get('current_password') or not data.get('new_password'):
            return jsonify({'error': 'Current and new passwords required'}), 400
        if not admin.check_password(data['current_password']):
            return jsonify({'error': 'Current password is incorrect'}), 400
        if len(data['new_password']) < 8:
            return jsonify({'error': 'New password must be at least 8 characters'}), 400
        admin.set_password(data['new_password'])
        db.session.commit()
        return jsonify({'message': 'Password changed successfully'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

# --- Dashboard & Statistics ---

@admin_bp.route('/dashboard/stats', methods=['GET'])
@require_admin()
def get_dashboard_stats():
    try:
        total_users = User.query.count()
        total_bookings = Booking.query.count()
        total_breweries = Brewery.query.filter_by(is_active=True).count()
        total_tours = Tour.query.filter_by(is_active=True).count()

        booking_status = {
            'pending': Booking.query.filter_by(status='pending').count(),
            'confirmed': Booking.query.filter_by(status='confirmed').count(),
            'cancelled': Booking.query.filter_by(status='cancelled').count(),
            'completed': Booking.query.filter_by(status='completed').count()
        }

        payment_status = {
            'completed': Payment.query.filter_by(status='completed').count(),
            'pending': Payment.query.filter_by(status='pending').count(),
            'failed': Payment.query.filter_by(status='failed').count()
        }

        total_revenue = db.session.query(func.sum(Payment.amount)).filter_by(status='completed').scalar() or 0
        thirty_days_ago = datetime.utcnow() - timedelta(days=30)
        recent_revenue = db.session.query(func.sum(Payment.amount)).filter(
            Payment.status == 'completed', Payment.created_at >= thirty_days_ago
        ).scalar() or 0

        return jsonify({
            'stats': {
                'total_users': total_users,
                'total_bookings': total_bookings,
                'total_breweries': total_breweries,
                'total_tours': total_tours,
                'booking_status': booking_status,
                'payment_status': payment_status,
                'financial': {'total_revenue': float(total_revenue), 'recent_revenue': float(recent_revenue)}
            }
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/dashboard/chart-data', methods=['GET'])
@require_admin()
def get_chart_data():
    try:
        six_months_ago = datetime.utcnow() - timedelta(days=180)
        monthly_revenue = db.session.query(
            func.date_trunc('month', Payment.created_at).label('month'),
            func.sum(Payment.amount).label('revenue')
        ).filter(Payment.status == 'completed', Payment.created_at >= six_months_ago
        ).group_by('month').order_by('month').all()

        monthly_bookings = db.session.query(
            func.date_trunc('month', Booking.created_at).label('month'),
            func.count(Booking.id).label('bookings')
        ).filter(Booking.created_at >= six_months_ago).group_by('month').order_by('month').all()

        popular_breweries = db.session.query(
            Brewery.name,
            func.count(Booking.id).label('bookings')
        ).join(Tour, Brewery.id == Tour.brewery_id
        ).join(Booking, Tour.id == Booking.tour_id
        ).group_by(Brewery.id, Brewery.name
        ).order_by(desc('bookings')).limit(10).all()

        return jsonify({
            'monthly_revenue': [{'month': row.month.strftime('%Y-%m'), 'revenue': float(row.revenue or 0)} for row in monthly_revenue],
            'monthly_bookings': [{'month': row.month.strftime('%Y-%m'), 'bookings': row.bookings} for row in monthly_bookings],
            'popular_breweries': [{'brewery': row.name, 'bookings': row.bookings} for row in popular_breweries]
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# --- User Management ---

@admin_bp.route('/users', methods=['GET'])
@require_admin()
def get_all_users():
    try:
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 20, type=int)
        search = request.args.get('search')
        query = User.query
        if search:
            query = query.filter(
                (User.username.ilike(f'%{search}%')) |
                (User.email.ilike(f'%{search}%')) |
                (User.first_name.ilike(f'%{search}%')) |
                (User.last_name.ilike(f'%{search}%'))
            )
        pagination = query.order_by(User.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
        return jsonify({
            'users': [user.to_dict() for user in pagination.items],
            'pagination': {'page': page, 'per_page': per_page, 'total': pagination.total, 'pages': pagination.pages}
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/users/<int:user_id>', methods=['GET'])
@require_admin()
def get_user(user_id):
    try:
        user = User.query.get_or_404(user_id)
        return jsonify({'user': user.to_dict()}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/users/<int:user_id>', methods=['PUT'])
@require_admin()
def update_user(user_id):
    try:
        user = User.query.get_or_404(user_id)
        data = request.get_json()
        if 'is_active' in data:
            user.is_active = data['is_active']
        if 'email_verified' in data:
            user.email_verified = data['email_verified']
        db.session.commit()
        return jsonify({'message': 'User updated successfully', 'user': user.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/users/<int:user_id>/bookings', methods=['GET'])
@require_admin()
def get_user_bookings(user_id):
    try:
        user = User.query.get_or_404(user_id)
        bookings = Booking.query.filter_by(user_id=user_id).order_by(Booking.created_at.desc()).all()
        return jsonify({'user': user.to_dict(), 'bookings': [b.to_dict() for b in bookings]}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# --- Brewery Management ---

@admin_bp.route('/breweries', methods=['POST'])
@require_admin()
def create_brewery():
    try:
        data = request.get_json()
        required_fields = ['name', 'description', 'location']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        brewery = Brewery(**{key: data.get(key) for key in ['name','description','location','latitude','longitude','contact_email','contact_phone','website','opening_hours','image_url']})
        db.session.add(brewery)
        db.session.commit()
        return jsonify({'message': 'Brewery created successfully', 'brewery': brewery.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/breweries', methods=['GET'])
@require_admin()
def get_all_breweries():
    try:
        breweries = Brewery.query.order_by(Brewery.name).all()
        return jsonify({'breweries': [b.to_dict() for b in breweries]}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@admin_bp.route('/breweries/<int:brewery_id>', methods=['PUT'])
@require_admin()
def update_brewery(brewery_id):
    try:
        brewery = Brewery.query.get_or_404(brewery_id)
        data = request.get_json()
        for field in ['name','description','location','latitude','longitude','contact_email','contact_phone','website','opening_hours','image_url']:
            if field in data:
                setattr(brewery, field, data[field])
        db.session.commit()
        return jsonify({'message': 'Brewery updated successfully', 'brewery': brewery.to_dict()}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'error': str(e)}), 500
