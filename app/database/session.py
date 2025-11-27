from contextlib import contextmanager
from threading import local
from sqlalchemy.orm import scoped_session, sessionmaker
from app.database import db

# Thread-local storage for database sessions
thread_local = local()

def get_session():
    """Get or create a database session for the current thread"""
    if not hasattr(thread_local, "session"):
        thread_local.session = scoped_session(
            sessionmaker(bind=db.get_engine())
        )
    return thread_local.session

@contextmanager
def session_scope():
    """Provide a transactional scope around a series of operations."""
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception as e:
        session.rollback()
        raise e
    finally:
        session.remove()

def cleanup_sessions():
    """Clean up any lingering sessions"""
    if hasattr(thread_local, "session"):
        thread_local.session.remove()
        del thread_local.session 