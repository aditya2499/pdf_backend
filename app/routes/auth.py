import traceback
from flask import Blueprint, request, jsonify, current_app
from google.oauth2 import id_token
from google.auth.transport import requests
from app.utils.auth import create_jwt_token
from app.config.config import Config
from app.database.queries import DatabaseQueries
from openai import OpenAI
import logging

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/google', methods=['POST'])
def google_auth():
    """
    Endpoint to verify Google OAuth token from frontend
    Expected request body: {
        "token": "Google OAuth token"
    }
    """
    try:
        current_app.logger.info("Received request for Google authentication")
        
        # Get token from request
        token = request.json.get('token')
        if not token:
            current_app.logger.error("No token provided in request")
            return jsonify({"error": "No token provided"}), 400

        current_app.logger.info("Verifying Google token...")
        
        # Verify the token
        try:
            idinfo = id_token.verify_oauth2_token(
                token, requests.Request(), Config.GOOGLE_CLIENT_ID)
        except ValueError as ve:
            current_app.logger.error(f"Token verification failed: {str(ve)}")
            current_app.logger.error(traceback.format_exc())
            return jsonify({"error": f"Token verification failed: {str(ve)}"}), 401
        except Exception as e:
            current_app.logger.error(f"Unexpected error during token verification: {str(e)}")
            current_app.logger.error(traceback.format_exc())
            return jsonify({"error": "Token verification failed"}), 401

        current_app.logger.info("Token verified successfully")

        # Check if user exists in database
        user = DatabaseQueries.get_user_by_google_id(idinfo['sub'])
        if user:
            current_app.logger.info(f"Existing user found: {user['id']}")
            
        else:
            current_app.logger.info("No existing user found, will create new user")
            # Create user data
            google_data = {
                "google_id": idinfo['sub'],
                "email": idinfo['email'],
                "name": idinfo['name'],
                "picture": idinfo.get('picture', '')
            }

            current_app.logger.info(f"Finding or creating user for email: {google_data['email']}")

            try:
                # Find or create user in database using optimized query
                user_data = DatabaseQueries.find_or_create_user(google_data)
                if not user_data:
                    current_app.logger.error("Failed to create/find user in database")
                    return jsonify({"error": "Failed to create user"}), 500
                else:
                    user = user_data
            except Exception as e:
                current_app.logger.error(f"Database error during user creation: {str(e)}")
                current_app.logger.error(traceback.format_exc())
                return jsonify({"error": "Database error"}), 500

            current_app.logger.info(f"User found/created successfully: {user_data['id']}")

        # Create JWT token
        try:
            access_token = create_jwt_token(user)
        except Exception as e:
            current_app.logger.error(f"Failed to create JWT token: {str(e)}")
            current_app.logger.error(traceback.format_exc())
            return jsonify({"error": "Failed to create authentication token"}), 500

        current_app.logger.info("Authentication successful")
        current_app.logger.info("Google token verification process completed")

        return jsonify({
            "token": access_token,
            "user": user
        })

    except ValueError as e:
        current_app.logger.error(f"Invalid token error: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": "Invalid token"}), 401
    except Exception as e:
        current_app.logger.error(f"Unexpected error in google_auth: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400 