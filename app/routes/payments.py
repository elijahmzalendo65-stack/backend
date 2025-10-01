from flask import Blueprint, request, jsonify, current_app
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db
from app.models import Booking, Payment, Tour
from app.utils.mpesa import MpesaGateway
from app.utils.validators import validate_phone_number
from datetime import datetime
import json

payments_bp = Blueprint('payments', __name__)

@payments_bp.route('/initiate', methods=['POST'])
@jwt_required()
def initiate_payment():
    """
    Initiate M-Pesa payment for a booking
    """
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        # Validate required fields
        required_fields = ['booking_id', 'phone_number']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'error': f'{field} is required'}), 400
        
        booking_id = data.get('booking_id')
        phone_number = data.get('phone_number')
        
        # Get booking
        booking = Booking.query.get(booking_id)
        if not booking:
            return jsonify({'error': 'Booking not found'}), 404
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        # Check booking status
        if booking.status == 'cancelled':
            return jsonify({'error': 'Cannot pay for cancelled booking'}), 400
        
        if booking.status == 'completed':
            return jsonify({'error': 'Booking is already completed'}), 400
        
        # Check if payment already exists and is completed
        existing_payment = Payment.query.filter_by(booking_id=booking_id).first()
        if existing_payment and existing_payment.status == 'completed':
            return jsonify({'error': 'Payment already completed for this booking'}), 400
        
        # Validate phone number format
        is_valid_phone, formatted_phone = validate_phone_number(phone_number)
        if not is_valid_phone:
            return jsonify({'error': formatted_phone}), 400
        
        # Initialize M-Pesa gateway
        mpesa = MpesaGateway()
        amount = int(booking.total_price)  # M-Pesa requires integer amount
        
        # Initiate STK push
        response, message = mpesa.stk_push(
            phone_number=formatted_phone,
            amount=amount,
            account_reference=f"BOOK{booking_id}",
            transaction_desc="Kenya Brew Trails Booking"
        )
        
        if not response:
            return jsonify({'error': message}), 500
        
        # Create or update payment record
        if existing_payment:
            payment = existing_payment
        else:
            payment = Payment(booking_id=booking_id)
        
        payment.phone_number = formatted_phone
        payment.amount = booking.total_price
        payment.merchant_request_id = response.get('MerchantRequestID')
        payment.checkout_request_id = response.get('CheckoutRequestID')
        payment.transaction_date = datetime.utcnow()
        
        if response.get('ResponseCode') == '0':
            payment.status = 'pending'
            db.session.add(payment)
            db.session.commit()
            
            return jsonify({
                'message': 'Payment initiated successfully',
                'checkout_request_id': response.get('CheckoutRequestID'),
                'merchant_request_id': response.get('MerchantRequestID'),
                'payment': payment.to_dict()
            }), 200
        else:
            payment.status = 'failed'
            payment.result_desc = response.get('ResponseDescription')
            db.session.add(payment)
            db.session.commit()
            
            return jsonify({'error': response.get('ResponseDescription')}), 400
            
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Payment initiation error: {str(e)}")
        return jsonify({'error': 'Failed to initiate payment'}), 500

@payments_bp.route('/callback', methods=['POST'])
def payment_callback():
    """
    M-Pesa payment callback endpoint
    """
    try:
        data = request.get_json()
        current_app.logger.info(f"M-Pesa Callback Received: {json.dumps(data, indent=2)}")
        
        callback_data = data.get('Body', {}).get('stkCallback', {})
        checkout_request_id = callback_data.get('CheckoutRequestID')
        result_code = callback_data.get('ResultCode')
        result_desc = callback_data.get('ResultDesc')
        
        if not checkout_request_id:
            current_app.logger.error("No CheckoutRequestID in callback")
            return jsonify({'ResultCode': 1, 'ResultDesc': 'Missing CheckoutRequestID'}), 400
        
        # Find payment by checkout request ID
        payment = Payment.query.filter_by(checkout_request_id=checkout_request_id).first()
        if not payment:
            current_app.logger.error(f"Payment not found for checkout_request_id: {checkout_request_id}")
            return jsonify({'ResultCode': 1, 'ResultDesc': 'Payment not found'}), 404
        
        current_app.logger.info(f"Processing callback for payment ID: {payment.id}, ResultCode: {result_code}")
        
        if result_code == 0:
            # Successful payment
            callback_metadata = callback_data.get('CallbackMetadata', {}).get('Item', [])
            mpesa_receipt_number = None
            transaction_date = None
            
            for item in callback_metadata:
                if item.get('Name') == 'MpesaReceiptNumber':
                    mpesa_receipt_number = item.get('Value')
                elif item.get('Name') == 'TransactionDate':
                    transaction_date_str = str(item.get('Value'))
                    # Convert M-Pesa date format (YYYYMMDDHHMMSS) to datetime
                    try:
                        transaction_date = datetime.strptime(transaction_date_str, '%Y%m%d%H%M%S')
                    except ValueError:
                        transaction_date = datetime.utcnow()
            
            payment.status = 'completed'
            payment.mpesa_receipt_number = mpesa_receipt_number
            payment.transaction_date = transaction_date or datetime.utcnow()
            payment.result_code = result_code
            payment.result_desc = result_desc
            
            # Update booking status
            booking = payment.booking
            booking.status = 'confirmed'
            
            current_app.logger.info(f"Payment completed successfully for booking {booking.id}, M-Pesa receipt: {mpesa_receipt_number}")
            
        else:
            # Failed payment
            payment.status = 'failed'
            payment.result_code = result_code
            payment.result_desc = result_desc
            
            current_app.logger.warning(f"Payment failed for booking {payment.booking_id}: {result_desc}")
        
        db.session.commit()
        
        return jsonify({'ResultCode': 0, 'ResultDesc': 'Success'}), 200
        
    except Exception as e:
        current_app.logger.error(f"Callback processing error: {str(e)}")
        db.session.rollback()
        return jsonify({'ResultCode': 1, 'ResultDesc': 'Callback processing failed'}), 500

@payments_bp.route('/status/<string:checkout_request_id>', methods=['GET'])
@jwt_required()
def check_payment_status(checkout_request_id):
    """
    Check payment status by checkout request ID
    """
    try:
        user_id = get_jwt_identity()
        payment = Payment.query.filter_by(checkout_request_id=checkout_request_id).first()
        
        if not payment:
            return jsonify({'error': 'Payment not found'}), 404
        
        # Check if user owns the booking associated with this payment
        if payment.booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        # If payment is still pending, check with M-Pesa
        if payment.status == 'pending':
            mpesa = MpesaGateway()
            response, message = mpesa.check_transaction_status(checkout_request_id)
            
            if response and response.get('ResultCode') == 0:
                # Payment completed via status check
                payment.status = 'completed'
                payment.result_code = response.get('ResultCode')
                payment.result_desc = response.get('ResultDesc')
                
                # Update booking status
                booking = payment.booking
                booking.status = 'confirmed'
                
                db.session.commit()
        
        return jsonify({
            'payment': payment.to_dict(),
            'booking_status': payment.booking.status
        }), 200
        
    except Exception as e:
        current_app.logger.error(f"Payment status check error: {str(e)}")
        return jsonify({'error': 'Failed to check payment status'}), 500

@payments_bp.route('/history', methods=['GET'])
@jwt_required()
def get_payment_history():
    """
    Get payment history for the current user
    """
    try:
        user_id = get_jwt_identity()
        page = request.args.get('page', 1, type=int)
        per_page = request.args.get('per_page', 10, type=int)
        status = request.args.get('status')
        
        # Build query through bookings
        query = Payment.query.join(Booking).filter(Booking.user_id == user_id)
        
        # Filter by status if provided
        if status:
            query = query.filter(Payment.status == status)
        
        # Order by creation date (newest first)
        query = query.order_by(Payment.created_at.desc())
        
        # Paginate results
        pagination = query.paginate(
            page=page, 
            per_page=per_page, 
            error_out=False
        )
        
        payments = pagination.items
        
        return jsonify({
            'payments': [payment.to_dict() for payment in payments],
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

@payments_bp.route('/booking/<int:booking_id>', methods=['GET'])
@jwt_required()
def get_booking_payment(booking_id):
    """
    Get payment details for a specific booking
    """
    try:
        user_id = get_jwt_identity()
        booking = Booking.query.get_or_404(booking_id)
        
        # Check if user owns the booking
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        payment = Payment.query.filter_by(booking_id=booking_id).first()
        
        if not payment:
            return jsonify({'error': 'No payment found for this booking'}), 404
        
        return jsonify({
            'payment': payment.to_dict()
        }), 200
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@payments_bp.route('/resend-stk', methods=['POST'])
@jwt_required()
def resend_stk_push():
    """
    Resend STK push for a pending payment
    """
    try:
        user_id = get_jwt_identity()
        data = request.get_json()
        
        booking_id = data.get('booking_id')
        if not booking_id:
            return jsonify({'error': 'booking_id is required'}), 400
        
        # Get booking and payment
        booking = Booking.query.get(booking_id)
        if not booking:
            return jsonify({'error': 'Booking not found'}), 404
        
        if booking.user_id != user_id:
            return jsonify({'error': 'Unauthorized'}), 403
        
        payment = Payment.query.filter_by(booking_id=booking_id).first()
        if not payment:
            return jsonify({'error': 'No payment found for this booking'}), 404
        
        if payment.status != 'pending':
            return jsonify({'error': 'Cannot resend STK for completed or failed payment'}), 400
        
        # Resend STK push
        mpesa = MpesaGateway()
        amount = int(payment.amount)
        
        response, message = mpesa.stk_push(
            phone_number=payment.phone_number,
            amount=amount,
            account_reference=f"BOOK{booking_id}",
            transaction_desc="Kenya Brew Trails Booking"
        )
        
        if not response or response.get('ResponseCode') != '0':
            return jsonify({'error': message or 'Failed to resend STK push'}), 400
        
        # Update payment with new request IDs
        payment.merchant_request_id = response.get('MerchantRequestID')
        payment.checkout_request_id = response.get('CheckoutRequestID')
        payment.transaction_date = datetime.utcnow()
        
        db.session.commit()
        
        return jsonify({
            'message': 'STK push resent successfully',
            'checkout_request_id': payment.checkout_request_id
        }), 200
        
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Resend STK error: {str(e)}")
        return jsonify({'error': 'Failed to resend STK push'}), 500