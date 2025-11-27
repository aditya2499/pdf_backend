from sqlalchemy import text
from sqlalchemy.orm import joinedload
from app.models.user import User
from app.models.pdf_file import PDFFile
from app.models.session import Session
from app.database.session import session_scope
import uuid

class DatabaseQueries:
    """Optimized database queries with connection pooling and concurrent execution support"""
    
    @staticmethod
    def get_user_by_google_id(google_id):
        """Get user by Google ID with optimized query"""
        with session_scope() as session:
            user = session.query(User).filter(User.google_id == google_id).first()
            return user.to_dict() if user else None
        
    @staticmethod
    def get_user_by_id(id):
        with session_scope() as session:
            user = session.query(User).filter(User.id == id).first()
            return user.to_dict() if user else None
    
    @staticmethod
    def get_file_by_id(id):
        with session_scope() as session:
            file = session.query(PDFFile).filter(PDFFile.id == id).first()
            return file.to_dict() if file else None


    @staticmethod
    def create_user(user_data):
        """Create a new user with optimized session handling"""
        with session_scope() as session:
            user = User(**user_data)
            session.add(user)
            session.flush()  # Flush without committing to get the ID
            return user.to_dict()
    
    @staticmethod
    def get_user_files(user_id, page=1, per_page=10):
        """Get user files with pagination and eager loading"""
        with session_scope() as session:
            query = session.query(PDFFile)\
                .options(joinedload(PDFFile.user))\
                .filter(PDFFile.user_id == user_id)\
                .order_by(PDFFile.created_at.desc())\
                .offset((page - 1) * per_page)\
                .limit(per_page)
            files = query.all()
            return [file.to_dict() for file in files]
    
    @staticmethod
    def save_pdf_file(file_data):
        """Save PDF file with optimized transaction handling"""
        with session_scope() as session:
            pdf_file = PDFFile(**file_data)
            session.add(pdf_file)
            session.flush()
            return pdf_file.to_dict()
    
    @staticmethod
    def delete_pdf_file(file_id, user_id):
        """Delete PDF file with optimized query"""
        with session_scope() as session:
            return session.query(PDFFile)\
                .filter(PDFFile.id == file_id, PDFFile.user_id == user_id)\
                .delete(synchronize_session=False)
    
    @staticmethod
    def find_or_create_user(google_data):
        """Find existing user or create new one with optimized transaction"""
        with session_scope() as session:
            user = session.query(User).filter(User.google_id == google_data['google_id']).first()
            if not user:
                user = User(
                    google_id=google_data['google_id'],
                    email=google_data['email'],
                    name=google_data['name'],
                    picture=google_data.get('picture'),
                )
                session.add(user)
                session.flush()
            return user.to_dict()
    
    @staticmethod
    def update_user_profile(user_id, update_data):
        """Update user profile with optimized query"""
        with session_scope() as session:
            result = session.query(User)\
                .filter(User.id == user_id)\
                .update(update_data, synchronize_session=False)
            if result > 0:
                # Fetch and return the updated user data
                user = session.query(User).filter(User.id == user_id).first()
                return user.to_dict() if user else None
            return None

    @staticmethod
    def create_session(user_id=None, pdf_file_id=None):
        """Create a new session for a user"""
        with session_scope() as session:
            new_session = Session(
                session_id=str(uuid.uuid4()),
                user_id=user_id,
                pdf_file_id=pdf_file_id,
                is_active=True
            )
            session.add(new_session)
            session.flush()
            return new_session.to_dict()
    
    # @staticmethod
    # def update_user_id_in_session(user_id, session_id):
    #     # write a query to 


    @staticmethod
    def get_user_sessions(user_id, active_only=True):
        """Get all sessions for a user"""
        with session_scope() as session:
            query = session.query(Session)\
                .options(joinedload(Session.pdf_file))\
                .filter(Session.user_id == user_id)
            
            # if active_only:
            #     query = query.filter(Session.is_active == True)
            
            sessions = query.order_by(Session.last_accessed.desc()).all()
            return [s.to_dict() for s in sessions]

    @staticmethod
    def get_session_by_id(session_id):
        """Get session by session_id"""
        with session_scope() as session:
            session_obj = session.query(Session)\
                .options(joinedload(Session.pdf_file))\
                .filter(Session.session_id == session_id)\
                .first()
            return session_obj.to_dict() if session_obj else None
        
    @staticmethod
    def get_pdf_by_id(pdf_file_id):
        """Get pdf by id"""
        with session_scope() as session:
            pdf_obj = session.query(PDFFile)\
                .filter(PDFFile.id == pdf_file_id)\
                .first()
            return pdf_obj.to_dict() if pdf_obj else None

    @staticmethod
    def deactivate_session(session_id):
        """Deactivate a session"""
        with session_scope() as session:
            result = session.query(Session)\
                .filter(Session.session_id == session_id)\
                .update({"is_active": False}, synchronize_session=False)
            return result > 0 

    @staticmethod
    def update_session_user_id(session_id, user_id):
        """Update the user_id of a session"""
        with session_scope() as session:
            result = session.query(Session)\
                .filter(Session.session_id == session_id)\
                .update({Session.user_id: user_id}, synchronize_session=False)
            return result > 0 