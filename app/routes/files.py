from datetime import datetime
import hashlib
import time
import traceback
import uuid
from flask import Blueprint, request, jsonify, current_app, send_file
from werkzeug.exceptions import RequestEntityTooLarge
from app.routes.chat import create_chat_window_from_session
from app.utils.auth import extract_user_data_from_token, login_required
from app.utils.file_handler import allowed_file, generate_pdf_thumbnail, is_real_pdf, is_valid_pdf_url, save_file
from app.utils.openai_handler import process_pdf_with_openai
from app.database.queries import DatabaseQueries
from openai import OpenAI
from app.database.mongodb import MongoDB
import os
from bson.objectid import ObjectId
from PyPDF2 import PdfReader
import requests
from urllib.parse import urlparse

files_bp = Blueprint('files', __name__)

# Define thresholds
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB
MAX_PAGES = 50  # Maximum number of pages

# TODO: create a new chat window here itself
@files_bp.route('/upload', methods=['POST'])
@login_required
def upload_file():
    """Upload a PDF file and create a new session"""
    try:
        current_app.logger.info("Received request to upload file")
        
        # Check if file was uploaded
        file = None
        original_filename = None
        file_path = None,
        file_size = None

        # --- Case 1: file upload via form ---
        if 'file' in request.files:
            file = request.files['file']
            if file.filename == '':
                current_app.logger.error("No file selected")
                return jsonify({"error": "No file selected"}), 400

            if not allowed_file(file.filename):
                current_app.logger.error("File type not allowed")
                return jsonify({"error": "File type not allowed. Only PDF files are accepted"}), 400

            original_filename = file.filename
            filename, original_filename, file_path, file_size = save_file(file, request.user['id'])
        
        elif request.is_json and 'url' in request.json:
            pdf_url = request.json['url']
            valid, error = is_valid_pdf_url(pdf_url)
            if not valid:
                current_app.logger.error(f"Invalid PDF URL: {error}")
                return jsonify({"error": f"Invalid PDF URL: {error}"}), 400

            # Download the file
            response = requests.get(pdf_url, stream=True, timeout=10)
            response.raise_for_status()

            filename = os.path.basename(urlparse(pdf_url).path)
            original_filename = filename
            # temp_path = os.path.join(SAVE_DIR, filename)

            unique_filename = f"{request.user['id']}_{uuid.uuid4().hex}.pdf"
    
    # Create the full file path
            file_path = os.path.join(current_app.config['UPLOAD_PDF_FOLDER'], unique_filename)

            total_size = 0
            with open(file_path, "wb") as f:
                for chunk in response.iter_content(4096):
                    if chunk:
                        total_size += len(chunk)
                        # if total_size > MAX_FILE_SIZE:
                        #     f.close()
                        #     os.remove(file_path)
                        #     return jsonify({"error": "File size exceeds limit"}), 400
                        f.write(chunk)

            if total_size == 0 or not is_real_pdf(file_path):
                os.remove(file_path)
                return jsonify({"error": "Downloaded file is not a valid PDF"}), 400

            # file = open(file_path, "rb")
            file_size = os.path.getsize(file_path)

        else:
            current_app.logger.error("No file or URL provided")
            return jsonify({"error": "No file or URL provided"}), 400
        
        # Save file and get file information
        
        # # Check file size
        # if file_size > MAX_FILE_SIZE:
        #     current_app.logger.error("File size exceeds the maximum limit of 10 MB")
        #     return jsonify({"error": "File size exceeds the maximum limit of 10 MB"}), 400

        # # Check number of pages
        # reader = PdfReader(file_path)
        # num_pages = len(reader.pages)
        # if num_pages > MAX_PAGES:
        #     current_app.logger.error(f"Number of pages exceeds the maximum limit of {MAX_PAGES}")
        #     return jsonify({f"error":   f"Number of pages exceeds the maximum limit of {MAX_PAGES}"}), 400

        thumbnail_path = generate_pdf_thumbnail(file_path, filename)
        # Create database record for PDF file
        file_data = {
            'filename': filename,
            'original_filename': original_filename,
            'file_path': file_path,
            'file_size': file_size,
            'user_id': request.user['id'],
            'thumbnail_path': thumbnail_path,
        }
        
        pdf_file = DatabaseQueries.save_pdf_file(file_data)
        
        # Create a new session for this PDF upload
        session = DatabaseQueries.create_session(request.user['id'], pdf_file['id'])
        
        chat_window = create_chat_window_from_session(session['session_id'], 'New Chat', 'basic', request.user['id'])
        current_app.logger.info(f"chat_window created with id: {chat_window['_id']} for user: {request.user['id']}")
        current_app.logger.info("File upload process completed")
        return jsonify({
            "message": "File uploaded successfully",
            "file": pdf_file,
            "session_id": session['session_id'],
            "chat_window_id": chat_window['_id'],
            "chat_window": [chat_window]
        }), 201
        
    except RequestEntityTooLarge:
        current_app.logger.error("File too large")
        return jsonify({"error": "File too large"}), 413
    except Exception as e:
        # log the full stack trace where the error is happening
        current_app.logger.error(f"Error during file upload: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        # current_app.logger.error(f"Error during file upload: {str(e)}")
        return jsonify({"error": str(e)}), 400

# Enhanced GET /api/sessions endpoint
@files_bp.route('/sessions', methods=['GET'])
@login_required
def list_sessions():
    """List all sessions for the current user with complete information"""
    try:
        current_app.logger.info("Fetching sessions")
        active_only = request.args.get('active_only', 'true').lower() == 'true'
        
        sessions = DatabaseQueries.get_user_sessions(request.user['id'], active_only)
        
        enhanced_sessions = []
        
        for session in sessions:
            # Get chat windows for this session
            # chat_windows = list(mongo_db.chat_windows.find({
            #     'session_id': session['session_id']
            # }))
            
            # # Convert ObjectId to string for JSON serialization
            # for window in chat_windows:
            #     window['_id'] = str(window['_id'])
            #     window['lesson_plan_ids'] = [str(lesson_plan_id) for lesson_plan_id in window['lesson_plan_ids']]
            
            # Get PDF file information
            pdf_file = DatabaseQueries.get_pdf_by_id(session['pdf_file_id'])
            
            # Convert local file path to URL
            thumbnail_filename = os.path.basename(pdf_file['thumbnail_path']) if pdf_file['thumbnail_path'] else None
            thumbnail_url = f"{request.url_root.rstrip('/')}/files/thumbnail/{thumbnail_filename}" if thumbnail_filename else None
            
            enhanced_sessions.append({
                'session_id': session['session_id'],
                'created_at': session['created_at'],
                'thumbnail_path': thumbnail_url,  # Use URL instead of file path
                'pdf_file_name': pdf_file['original_filename'],
                # 'pdf_file': {
                #     'id': pdf_file['id'],
                #     'filename': pdf_file['original_filename'],
                #     'file_size': pdf_file['file_size'],
                # },
                # 'chat_windows': chat_windows

                # how to send image in the response?

            })
        
        return jsonify({
            "sessions": enhanced_sessions
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching sessions: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400
    
    

@files_bp.route('/sessions/<session_id>', methods=['GET'])
def get_session(session_id):
    """Get detailed information about a specific session"""
    try:
        # Check if the user is logged in
        user_id = None
        token = request.headers.get('Authorization')
        print(f"token: {token}")
        if token:
            user_data = extract_user_data_from_token(token)
            print(f"user_data: {user_data}")
            if user_data:
                user_id = user_data['id']

        # Get session from SQL database
        session = DatabaseQueries.get_session_by_id(session_id)
        if not session:
            current_app.logger.error(f"Session not found for session_id: {session_id}")
            return jsonify({"error": "Session not found"}), 404

        # Handle unauthenticated users
        if not user_id:
            if session['user_id'] is not None:
                current_app.logger.error(f"user tried to access the assigned session_id: {session_id}")
                return jsonify({"error": "Unauthorized"}), 403

        # Handle authenticated users
        else:
            if session['user_id'] is not None and session['user_id'] != user_id:
                current_app.logger.error(f"Unauthorized for session_id: {session_id}")
                return jsonify({"error": "Unauthorized"}), 403
            # If session has no user_id, assign it to the logged-in user
            if session['user_id'] is None:
                session['user_id'] = user_id
                current_app.logger.error(f"Session {session_id} has no user_id, assigning it to the logged-in user: {user_id}")
                DatabaseQueries.update_session_user_id(session_id, user_id)

        # Get PDF file information
        # pdf_file = DatabaseQueries.get_pdf_by_id(session['pdf_file_id'])

        # Get chat windows from MongoDB
        mongo_db = MongoDB.get_db()
        chat_windows = list(mongo_db.chat_windows.find({
            'session_id': session_id
        }).sort('created_at', -1))

        # Convert ObjectId to string for JSON serialization
        for window in chat_windows:
            window['_id'] = str(window['_id'])
            window['lesson_plan_ids'] = [str(lesson_plan_id) for lesson_plan_id in window['lesson_plan_ids']]

        return jsonify({
            "session": {
                "session_id": session['session_id'],
                "created_at": session['created_at'],
                "chat_windows": chat_windows
            }
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching session: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400



# TODO: take session id inside route also.
@files_bp.route('/windows/<window_id>/messages', methods=['GET'])
def get_chat_messages(window_id):
    """Get all messages in a chat window with pagination"""
    try:
        # Check if the user is logged in
        user_id = None
        token = request.headers.get('Authorization')
        if token:
            user_data = extract_user_data_from_token(token)
            if user_data:
                user_id = user_data['id']

        page = int(request.args.get('page', 1))
        per_page = int(request.args.get('per_page', 50))

        db = MongoDB.get_db()

        # Verify chat window exists
        chat_window = db.chat_windows.find_one({
            '_id': ObjectId(window_id)
        })

        if not chat_window:
            current_app.logger.error(f"Chat window not found for window_id: {window_id}")
            return jsonify({"error": "Chat window not found"}), 404

        print(f"chat window: {chat_window}")
        # Handle unauthenticated users
        if not user_id:
            if chat_window['user_id'] is not None:
                current_app.logger.error(f"user tried to access the assigned chat window_id: {window_id}")
                return jsonify({"error": "Unauthorized"}), 403

        # Handle authenticated users
        else:
            if chat_window['user_id'] is not None and chat_window['user_id'] != user_id:
                current_app.logger.error(f"Unauthorized for chat window_id: {window_id}")
                return jsonify({"error": "Unauthorized"}), 403

        # Get messages with pagination
        total_messages = db.messages.count_documents({'window_id': window_id})
        messages = list(db.messages.find({
            'window_id': window_id
        }).sort('created_at', 1)
          .skip((page - 1) * per_page)
          .limit(per_page))

        # Convert ObjectId to string for JSON serialization
        for message in messages:
            message['_id'] = str(message['_id'])
            if 'assistant_message_id' in message:
                message['assistant_message_id'] = str(message['assistant_message_id'])

        return jsonify({
            "messages": messages,
            "pagination": {
                "current_page": page,
                "per_page": per_page,
                "total_messages": total_messages,
                "total_pages": (total_messages + per_page - 1) // per_page
            }
        })
    except Exception as e:
        current_app.logger.error(f"Error fetching chat messages: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400

@files_bp.route('/sessions/<session_id>/thumbnail', methods=['GET'])
@login_required
def get_thumbnail(session_id):
    """Download thumbnail for a PDF file"""
    try:
        # Get PDF file information and verify ownership
        session = DatabaseQueries.get_session_by_id(session_id)

        pdf_file = DatabaseQueries.get_pdf_by_id(session['pdf_file_id'])
        if not pdf_file:
            current_app.logger.error(f"File not found for session_id: {session_id}")
            return jsonify({"error": "File not found"}), 404
        if session['user_id'] != request.user['id']:
            current_app.logger.error(f"Unauthorized for session_id: {session_id}")
            return jsonify({"error": "Unauthorized"}), 403

        # Check if thumbnail exists
        if not pdf_file['thumbnail_path'] or not os.path.exists(pdf_file['thumbnail_path']):
            current_app.logger.error(f"Thumbnail not found for session_id: {session_id}")
            return jsonify({"error": "Thumbnail not found"}), 404

        return send_file(
            pdf_file['thumbnail_path'],
            mimetype='image/jpg',
            as_attachment=False,
            # download_name=f"{os.path.splitext(pdf_file['original_filename'])[0]}_thumbnail.png"
        )

    except Exception as e:
        current_app.logger.error(f"Error downloading thumbnail: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400

@files_bp.route('/sessions/<session_id>/pdf', methods=['GET'])
def get_pdf(session_id):
    """Download PDF file"""
    try:
        # Check if the user is logged in
        user_id = None
        token = request.headers.get('Authorization')
        if token:
            user_data = extract_user_data_from_token(token)
            if user_data:
                user_id = user_data['id']

        # Get session and PDF file information
        session = DatabaseQueries.get_session_by_id(session_id)
        if not session:
            current_app.logger.error(f"Session not found for session_id: {session_id}")
            return jsonify({"error": "Session not found"}), 404

        pdf_file = DatabaseQueries.get_pdf_by_id(session['pdf_file_id'])
        if not pdf_file:
            current_app.logger.error(f"pdf_file not found for session_id: {session_id}")
            current_app.logger.error(f"File not found for session_id: {session_id}")
            return jsonify({"error": "File not found"}), 404

        # Handle unauthenticated users
        if not user_id:
            if session['user_id'] is not None:
                current_app.logger.error(f"user tried to access the assigned session_id: {session_id}")
                return jsonify({"error": "Unauthorized"}), 403

        # Handle authenticated users
        else:
            if session['user_id'] is not None and session['user_id'] != user_id:
                current_app.logger.error(f"Unauthorized for session_id: {session_id}")
                return jsonify({"error": "Unauthorized"}), 403

        # Check if file exists
        if not pdf_file['file_path'] or not os.path.exists(pdf_file['file_path']):
            current_app.logger.error(f"PDF file not found for session_id: {session_id}")
            return jsonify({"error": "PDF file not found"}), 404

        return send_file(
            pdf_file['file_path'],
            mimetype='application/pdf',
            as_attachment=True,
            download_name=pdf_file['original_filename']
        )

    except Exception as e:
        current_app.logger.error(f"Error downloading PDF: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400

@files_bp.route('/share/<hash>', methods=['GET'])
def get_shared_session(hash):
    print(f"Getting shared session with hash: {hash}")
    """Get a shared session"""
    try:
        db = MongoDB.get_db()

        # Check for token in request headers
        token = request.headers.get('Authorization')
        user_id = None
        if token:
            user_data = extract_user_data_from_token(token)
            user_id = user_data['id']

        share_link = db.share_links.find_one({
            'hash': hash
        })
        if not share_link:
            current_app.logger.error(f"Share link not found for hash: {hash}")
            return jsonify({"error": "Share link not found"}), 404
        
        # find the session
        session = DatabaseQueries.get_session_by_id(share_link['session_id'])
        if not session:
            current_app.logger.error(f"Session {share_link['session_id']} not found for share link: {hash}")
            return jsonify({"error": "Session not found"}), 404
        
        # find the chat window
        chat_window = db.chat_windows.find_one({
            '_id': ObjectId(share_link['chat_window_id']),
        })
        print(f"Chat window found: {chat_window}")
        if not chat_window:
            current_app.logger.error(f"Chat window {share_link['chat_window_id']} not found for share link: {hash}")
            return jsonify({"error": "Chat window not found"}), 404
        
        # find the lesson plans in the shared chat window from the lesson plans present inside the chat window      
        lesson_plans = list(db.lesson_plans.find({
            '_id': {'$in': chat_window['lesson_plan_ids']}
        }))

        # create a new session for the shared session and new chat window
        # current_app.logger.error(f"Creating new session for the shared session: {session['session_id']}")
        new_session = DatabaseQueries.create_session(pdf_file_id=session['pdf_file_id'], user_id=user_id)
        current_app.logger.error(f"New session created: {new_session['session_id']}")

        # create a new chat window for the shared session
        new_chat_window = create_chat_window_from_session(new_session['session_id'], 'New Chat', 'basic', user_id, chat_window["window_state"])
        current_app.logger.error(f"New chat window created: {new_chat_window['_id']}")

        messages = list(db.messages.find({
            'window_id': share_link['chat_window_id']
        }))

        # for each message insert new message with the new chat window id
        for message in messages:
            db.messages.insert_one({
                'window_id': new_chat_window['_id'],
                'quote': message['quote'] if 'quote' in message else None,
                'content': message['content'],
                'role': message['role'],
                'created_at': datetime.utcnow()
            })
        
        # find all the lesson plans in chat window and create new lesson plans in the new chat window
        new_lesson_plans_ids = []
        for lesson_plan in lesson_plans:
            lesson_plan.pop('_id', None)
            lesson_plan['window_id'] = new_chat_window['_id']
            result = db.lesson_plans.insert_one(lesson_plan)
            new_lesson_plans_ids.append(str(result.inserted_id))
            print(f"lesson_plan: {lesson_plan}")
        

        
        print(f"new_lesson_plans_ids: {new_lesson_plans_ids}")
        # update the lesson plan ids in the new chat window
        db.chat_windows.update_one({
            '_id': new_chat_window['_id']
        }, {
            '$set': {'lesson_plan_ids': new_lesson_plans_ids}
        })

        # return the new session and chat window
        return jsonify({
            "session": new_session,
            "chat_window": new_chat_window
        }), 200
    
    except Exception as e:
        current_app.logger.error(f"Error getting shared session: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400

@files_bp.route('/share', methods=['POST'])
@login_required
def share_session():
    """Share a session with a user"""

    try:
        session_id = request.json.get('session_id')
        chat_window_id = request.json.get('chat_window_id')

        db = MongoDB.get_db()

        # Get the session
        session = DatabaseQueries.get_session_by_id(session_id)
        if not session:
            current_app.logger.error(f"Session {session_id} not found")
            return jsonify({"error": "Session not found"}), 404
        
        # Get the chat window
        chat_window = db.chat_windows.find_one({
            '_id': ObjectId(chat_window_id),
            'user_id': request.user['id']
        })
        if not chat_window:
            current_app.logger.error(f"Chat window {chat_window_id} not found")
            return jsonify({"error": "Chat window not found"}), 404
        
        hash = hashlib.sha256(f"{session_id}-session1234-{chat_window_id}-chat1234".encode()).hexdigest()
        current_app.logger.error(f"Hash created for session {session_id} and chat window {chat_window_id}: {hash}")
        db.share_links.insert_one({
            'hash': hash,
            'session_id': session_id,
            'chat_window_id': chat_window_id
        })
        
        # return the hash
        return jsonify({"hash": hash}), 200
    
    except Exception as e:
        current_app.logger.error(f"Error sharing session: {str(e)}")
        current_app.logger.error(traceback.format_exc())
        return jsonify({"error": str(e)}), 400


        
        
        
