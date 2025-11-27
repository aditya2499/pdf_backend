from flask import Flask, g, request, has_request_context
from flask_cors import CORS
from sqlalchemy import Select, literal
from app.config.config import Config
from app.routes.auth import auth_bp
from app.routes.user import user_bp
from app.routes.files import files_bp
from app.routes.chat import chat_bp
from app.database import db
from app.database.mongodb import MongoDB
from pymongo.errors import ConnectionFailure
import logging
from logging.handlers import TimedRotatingFileHandler
import os
import sys
import uuid

def create_app(config_class=Config):
    """Application factory function"""
    app = Flask(__name__)
    
    # Configure app
    app.config.from_object(config_class)
    
    # Setup logging
    # if not app.debug:
    # Ensure the log directory exists before setting up the handler
    if not os.path.exists('logs'):
        os.makedirs('logs')

    log_filename = 'logs/learnai.log'  # Use a static filename initially
    file_handler = TimedRotatingFileHandler(log_filename, when='midnight', interval=1, backupCount=10)
    file_handler.suffix = '%Y-%m-%d'  # Ensure the date is appended to the log file name upon rotation
    
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s [%(request_id)s]: %(message)s [in %(pathname)s:%(lineno)d]',
        defaults={'request_id': 'no-request-id'}  # Provide a default value for request_id
    ))
    file_handler.setLevel(logging.INFO)
    app.logger.addHandler(file_handler)
    
    app.logger.setLevel(logging.INFO)
    app.logger.info('LearnAI startup')
    app.logger.debug('Logger setup complete. This is a test debug message.')
    
    # Middleware to add request ID
    @app.before_request
    def start_request():
        g.request_id = str(uuid.uuid4())
        request_id = g.request_id
        app.logger.info(f'Starting request {request_id}')

    # Add request ID to log records
    class RequestIDFilter(logging.Filter):
        def filter(self, record):
            if has_request_context():
                record.request_id = getattr(g, 'request_id', 'unknown')
            else:
                record.request_id = 'no-request-context'
            return True
    
    app.logger.addFilter(RequestIDFilter())

    # Initialize extensions
    try:
        db.init_app(app)
        app.logger.info('Successfully initialized MySQL connection')
    except Exception as e:
        app.logger.error(f'Failed to initialize MySQL: {str(e)}')
        sys.exit(1)  # Exit if MySQL connection fails
        
    try:
        MongoDB.init_app(app)
        app.logger.info('Successfully initialized MongoDB connection')
    except ConnectionFailure as e:
        app.logger.error(f'Failed to connect to MongoDB: {str(e)}')
        sys.exit(1)  # Exit if MongoDB connection fails
    except Exception as e:
        app.logger.error(f'Unexpected error initializing MongoDB: {str(e)}')
        sys.exit(1)
    
    # Setup CORS
    CORS(app, 
         resources={
             r"/*": {
                 "origins": ["https://www.0xlearn.ai", "http://localhost:3002"],
                 "methods": ["GET", "HEAD", "POST", "OPTIONS", "PUT", "DELETE"],
                 "allow_headers": ["Content-Type", "Authorization", "Accept", "Origin", 
                                 "X-Requested-With", "Access-Control-Request-Method",
                                 "Access-Control-Request-Headers"],
                 "expose_headers": ["Content-Range", "X-Content-Range"],
                 "supports_credentials": True,
                 "send_wildcard": False,
                 "vary_header": True,
                 "max_age": 3600
             }
         }
    )
    
    # Add CORS headers to all responses
    # @app.after_request
    # def after_request(response):
    #     response.headers.add('Access-Control-Allow-Origin', 'http://localhost:3002')
    #     response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    #     response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    #     response.headers.add('Access-Control-Allow-Credentials', 'true')
    #     return response
    
    # Register blueprints
    app.register_blueprint(auth_bp, url_prefix='/auth')
    app.register_blueprint(user_bp, url_prefix='/user')
    app.register_blueprint(files_bp, url_prefix='/files')
    app.register_blueprint(chat_bp, url_prefix='/chat')
    
    # Health check route with database status
    @app.route('/health')
    def health_check():
        health_status = {
            'status': 'healthy',
            'mysql': True,
            'mongodb': True
        }
        
        # Check MySQL
        try:
            with app.app_context():
                db.session.execute(Select(literal(1)))
        except Exception as e:
            app.logger.error(f'MySQL health check failed: {str(e)}')
            health_status['mysql'] = False
            health_status['status'] = 'degraded'
            
        # Check MongoDB
        try:
            with app.app_context():
                MongoDB.check_connection()
        except Exception as e:
            app.logger.error(f'MongoDB health check failed: {str(e)}')
            health_status['mongodb'] = False
            health_status['status'] = 'degraded'
            
        return health_status
    
    # Create database tables
    with app.app_context():
        try:
            db.create_all()
            app.logger.info('Database tables created successfully')
        except Exception as e:
            app.logger.error(f'Error creating database tables: {str(e)}')
    
    # Configure SQLAlchemy logging
    logging.getLogger('sqlalchemy.engine').setLevel(logging.INFO)
    logging.getLogger('sqlalchemy.engine').addHandler(file_handler)

    # Configure MongoDB logging
    logging.getLogger('pymongo').setLevel(logging.INFO)
    logging.getLogger('pymongo').addHandler(file_handler)
    
    # Custom error handler to log uncaught exceptions
    @app.errorhandler(Exception)
    def handle_exception(e):
        # Log the full stack trace
        app.logger.error('Unhandled Exception', exc_info=e)
        # Return a generic error response
        return {'error': 'An unexpected error occurred. Please try again later.'}, 500
    
    return app 