from app.database import db, TimestampMixin

class User(db.Model, TimestampMixin):
    """User model for storing user data"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    google_id = db.Column(db.String(100), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    picture = db.Column(db.String(255))
    is_active = db.Column(db.Boolean, default=True)

    def to_dict(self):
        """Convert user object to dictionary"""
        return {
            'id': self.id,
            'google_id': self.google_id,
            'email': self.email,
            'name': self.name,
            'picture': self.picture,
            'is_active': self.is_active,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
        }

    @classmethod
    def find_or_create_by_google_id(cls, google_data):
        """Find existing user or create new one from Google data"""
        user = cls.query.filter_by(google_id=google_data['google_id']).first()
        
        if not user:
            user = cls(
                google_id=google_data['google_id'],
                email=google_data['email'],
                name=google_data['name'],
                picture=google_data.get('picture')
            )
            db.session.add(user)
            db.session.commit()
        
        return user 