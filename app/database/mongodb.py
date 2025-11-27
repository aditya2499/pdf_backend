from flask import current_app
from pymongo import MongoClient
from pymongo.errors import ConnectionFailure
from datetime import datetime

class MongoDB:
    _client = None
    _db = None

    @classmethod
    def get_db(cls):
        """Get MongoDB database instance"""
        if cls._db is None:
            cls._client = MongoClient(current_app.config['MONGODB_URI'])
            cls._db = cls._client.get_default_database()
        return cls._db

    @classmethod
    def close(cls):
        """Close MongoDB connection"""
        if cls._client:
            cls._client.close()
            cls._client = None
            cls._db = None

    @classmethod
    def check_connection(cls):
        """Test MongoDB connection by executing a simple command"""
        try:
            # The ping command is a cheap way to verify connection
            cls.get_db().command('ping')
            current_app.logger.info("Successfully connected to MongoDB")
            return True
        except ConnectionFailure as e:
            current_app.logger.error(f"Failed to connect to MongoDB: {str(e)}")
            raise ConnectionFailure("MongoDB connection failed")
        except Exception as e:
            current_app.logger.error(f"Unexpected error connecting to MongoDB: {str(e)}")
            raise

    @classmethod
    def init_app(cls, app):
        """Initialize MongoDB with the app"""
        # Test connection during initialization
        with app.app_context():
            cls.check_connection()
            
        # Close MongoDB connection when the app context tears down
        app.teardown_appcontext(lambda _: cls.close()) 