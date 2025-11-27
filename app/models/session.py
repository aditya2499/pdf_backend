from app.database import db, TimestampMixin

class Session(db.Model, TimestampMixin):
    """Model for storing user sessions with PDF files"""
    __tablename__ = 'sessions'

    id = db.Column(db.Integer, primary_key=True)
    session_id = db.Column(db.String(36), unique=True, nullable=False)  # UUID for session
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    pdf_file_id = db.Column(db.Integer, db.ForeignKey('pdf_files.id'), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    last_accessed = db.Column(db.DateTime, default=db.func.now(), onupdate=db.func.now())

    # Relationships
    user = db.relationship('User', backref=db.backref('sessions', lazy=True))
    pdf_file = db.relationship('PDFFile', backref=db.backref('session', uselist=False, lazy=True))

    def to_dict(self):
        """Convert session object to dictionary"""
        return {
            'id': self.id,
            'session_id': self.session_id,
            'user_id': self.user_id,
            'pdf_file_id': self.pdf_file_id,
            'is_active': self.is_active,
            'last_accessed': self.last_accessed.isoformat() if self.last_accessed else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        } 