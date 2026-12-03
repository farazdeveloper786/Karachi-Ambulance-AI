"""Database engine and session handling (PostgreSQL via SQLAlchemy + psycopg 3)."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from . import config

engine = None
SessionLocal = None
db_error: str | None = None


def init_engine() -> bool:
    """Create the engine and check the connection. Returns True when the DB is usable."""
    global engine, SessionLocal, db_error
    if not config.DATABASE_URL:
        db_error = "DATABASE_URL is not set. Run setup.bat (or scripts/setup_database.py) first."
        return False
    try:
        engine = create_engine(config.DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=10)
        with engine.connect() as conn:
            conn.execute(text("SELECT 1 FROM hospitals LIMIT 1"))
        SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
        db_error = None
        return True
    except Exception as exc:  # wrong password, DB missing, tables missing ...
        msg = str(exc).splitlines()[0]
        db_error = f"Database not ready: {msg}. Run setup.bat (or scripts/setup_database.py)."
        engine = None
        SessionLocal = None
        return False


def get_db():
    if SessionLocal is None and not init_engine():
        raise HTTPException(status_code=503, detail=db_error)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def session():
    """Plain session for background jobs (caller must close)."""
    if SessionLocal is None and not init_engine():
        return None
    return SessionLocal()
