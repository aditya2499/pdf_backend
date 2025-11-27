from app.database import db, TimestampMixin
import os

class PDFFile(db.Model, TimestampMixin):
    """Model for storing PDF file information"""
    __tablename__ = 'pdf_files'

    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(512), nullable=False)
    file_size = db.Column(db.Integer, nullable=False)  # Size in bytes
    thumbnail_path = db.Column(db.String(512), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    # openai_file_id = db.Column(db.String(255), nullable = False)
    
    # Relationship with User model
    user = db.relationship('User', backref=db.backref('pdf_files', lazy=True))

    def to_dict(self):
        """Convert PDF file object to dictionary"""
        return {
            'id': self.id,
            'filename': self.filename,
            'original_filename': self.original_filename,
            'file_size': self.file_size,
            'thumbnail_path': self.thumbnail_path,
            'user_id': self.user_id,
            'file_path': self.file_path,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            # 'openai_file_id': self.openai_file_id
        }

    def delete_file(self):
        """Delete the actual file from storage"""
        if os.path.exists(self.file_path):
            os.remove(self.file_path) 