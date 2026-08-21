"""
Database connection — PostgreSQL, matching the deck's tech stack line:
"Python FastAPI -- PostgreSQL -- Flutter -- Rule-Based Compensation Engine"

Week 1 scope: plain SQLAlchemy metadata.create_all() on startup.
Week 2 upgrades this to proper Alembic migrations (see README).
"""

import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://voltclaim:voltclaim@localhost:5432/voltclaim",
)

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """FastAPI dependency — yields a DB session per request, closes it after."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
