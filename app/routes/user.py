from flask import Blueprint, current_app, jsonify, request
from app.utils.auth import login_required
from app.database.queries import DatabaseQueries

user_bp = Blueprint('user', __name__)

@user_bp.route('/profile')
@login_required
def profile():
    """Get user profile from database"""
    user = DatabaseQueries.get_user_by_id(request.user['id'])
    if not user:
        current_app.logger.error(f"user with user id {request.user['id']} not found")
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": user})

@user_bp.route('/profile', methods=['PUT'])
@login_required
def update_profile():
    """Update user profile"""
    data = request.json
    update_data = {}
    
    if 'name' in data:
        update_data['name'] = data['name']
    if 'picture' in data:
        update_data['picture'] = data['picture']
    
    if update_data:
        success = DatabaseQueries.update_user_profile(request.user['id'], update_data)
        if not success:
            return jsonify({"error": "Failed to update profile"}), 400
        
        # Get updated user data
        user = DatabaseQueries.get_user_by_google_id(request.user['google_id'])
        return jsonify({"user": user})
    
    return jsonify({"message": "No changes to update"}) 