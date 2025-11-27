import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

class Config:
    """Base configuration"""
    SECRET_KEY = os.getenv('SECRET_KEY')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'your-secret-key')
    GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID')
    
    # MongoDB configuration
    MONGODB_URI = os.getenv('MONGODB_URI', 'mongodb://localhost:27017/learnai')
    
    # Database configuration
    MYSQL_HOST = os.getenv('MYSQL_HOST', '0.0.0.0')  # Changed to 0.0.0.0 for Docker
    MYSQL_PORT = os.getenv('MYSQL_PORT', '3306')
    MYSQL_USER = os.getenv('MYSQL_USER', 'root')
    MYSQL_PASSWORD = os.getenv('MYSQL_PASSWORD', '')
    MYSQL_DATABASE = os.getenv('MYSQL_DATABASE', 'learnai')
    
    # SQLAlchemy configuration with connection pooling
    SQLALCHEMY_DATABASE_URI = f"mysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    
    # Connection Pool Settings optimized for concurrency
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_size': int(os.getenv('DB_POOL_SIZE', '5')),
        'pool_timeout': int(os.getenv('DB_POOL_TIMEOUT', '30')),
        'pool_recycle': int(os.getenv('DB_POOL_RECYCLE', '1800')),
        'max_overflow': int(os.getenv('DB_MAX_OVERFLOW', '40')),
        'pool_pre_ping': True,
        'echo_pool': True,
        'pool_use_lifo': True,
        'execution_options': {
            "isolation_level": "READ_COMMITTED"
        }
    }
    
    # File Upload Configuration
    UPLOAD_PDF_FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'storage', 'pdfs')
    UPLOAD_THUMBNAIL_FOLDER = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'storage', 'thumbnails')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max file size
    ALLOWED_EXTENSIONS = {'pdf'}
    
    # CORS settings
    CORS_ORIGINS = ["http://localhost:3002", "http://127.0.0.1:3002"]  # Add your frontend URL here
    CORS_METHODS = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    CORS_HEADERS = ["Content-Type", "Authorization"]
    
    # Development flag
    DEBUG = False
    
    # Server settings
    HOST = '0.0.0.0'
    PORT = 9000

    # OpenAI Configuration
    OPENAI_API_KEY = os.getenv('OPENAI_API_KEY') 
