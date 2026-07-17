"""Initialize the database with tables."""

from app.db import Base, engine
from app.models.document import DocumentVersion, Node


def init_db() -> None:
    """Create all tables in the database."""
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully.")


if __name__ == "__main__":
    init_db()
