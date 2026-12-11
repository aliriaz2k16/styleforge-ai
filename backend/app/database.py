"""
=====================================================================
SECTION: DATABASE (SQLAlchemy 2.x)
=====================================================================
* `engine`        – the connection pool to PostgreSQL (or SQLite locally).
* `SessionLocal`  – factory that creates a DB session per request.
* `Base`          – parent class for every ORM model in models.py.
* `get_db()`      – FastAPI dependency: opens a session, closes it after
                    the request even if an error happens.

Tip: For a capstone, `Base.metadata.create_all()` (called in main.py) is
enough. When the schema starts changing often, add Alembic migrations
(see DEVELOPMENT_PLAN.md, Day 4 stretch task).
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

# SQLite needs this flag because FastAPI may use the session from another thread.
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,   # drops dead connections (useful when Postgres restarts)
)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """All ORM models inherit from this."""


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency – `db: Session = Depends(get_db)`."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """Create all tables. Import models first so they register on Base."""
    from app import models  # noqa: F401  (import needed for side effect)

    Base.metadata.create_all(bind=engine)
