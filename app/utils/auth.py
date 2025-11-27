from functools import wraps
import time
from flask import current_app, request, jsonify
import jwt
from datetime import datetime, timedelta
from app.config.config import Config

def create_jwt_token(user_data):
    """Create a JWT token with user data"""
    expiration = datetime.utcnow() + timedelta(days=60)  # Token expires in 1 day
    return jwt.encode(
        {
            **user_data,
            'exp': expiration
        },
        Config.JWT_SECRET_KEY,
        algorithm='HS256'
    )

def verify_jwt_token(token):
    """Verify JWT token and return user data"""
    try:
        return jwt.decode(token, Config.JWT_SECRET_KEY, algorithms=['HS256'])
    except jwt.ExpiredSignatureError:
        current_app.logger.info(f"Token expired")
        return None
    except jwt.InvalidTokenError:
        current_app.logger.info(f"Invalid Token")
        return None

def login_required(f):
    """Decorator to protect routes that require authentication"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Skip authentication for OPTIONS requests
        if request.method == 'OPTIONS':
            return {'status': 'ok'}, 200
            
        auth_header = request.headers.get('Authorization')

        print(auth_header)
        if not auth_header or not auth_header.startswith('Bearer '):
            current_app.logger.info(f"auth token not present in the header")
            return jsonify({"error": "No token provided"}), 401
        
        # token = auth_header.split(' ')[1]
        user_data = extract_user_data_from_token(auth_header)
        
        if not user_data:
            return jsonify({"error": "Invalid or expired token"}), 401
        
        # Add user data to request context
        request.user = user_data
        return f(*args, **kwargs)
    return decorated_function



def measure_latency(f):
    """Decorator to measure and log API request latency"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        start_time = time.time()
        response = f(*args, **kwargs)
        end_time = time.time()
        latency = (end_time - start_time) * 1000  # Convert to milliseconds
        
        # Log the latency with request ID and endpoint
        current_app.logger.info(
            f"API Request Latency - Endpoint: {request.endpoint}, "
            f"Method: {request.method}, "
            f"Latency: {latency:.2f}ms"
        )
        
        return response
    return decorated_function

def extract_user_data_from_token(auth_header):
    """Extract user data from token"""
    # print(f"--------------------------------auth_header: {auth_header}")
    token = auth_header.split(' ')[1]
    return verify_jwt_token(token)