"""Document models for Task 1."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base

if TYPE_CHECKING:
    pass


class DocumentVersion(Base):
    """Represents a version of a document."""
    
    __tablename__ = "document_versions"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_slug: Mapped[str] = mapped_column(String(255), index=True)
    version_number: Mapped[int] = mapped_column(Integer)
    source_filename: Mapped[str] = mapped_column(String(255))
    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC)
    )
    raw_text: Mapped[str] = mapped_column(Text, nullable=True)
    
    # Relationships
    nodes: Mapped[list[Node]] = relationship(
        "Node",
        back_populates="document_version",
        cascade="all, delete-orphan"
    )
    
    # Constraints
    __table_args__ = (
        UniqueConstraint("document_slug", "version_number", name="uq_document_version"),
    )
    
    def __repr__(self) -> str:
        return f"<DocumentVersion(id={self.id}, slug={self.document_slug}, version={self.version_number})>"


class Node(Base):
    """Represents a node in the document tree."""
    
    __tablename__ = "nodes"
    
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_version_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        index=True
    )
    parent_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("nodes.id", ondelete="CASCADE"),
        nullable=True,
        index=True
    )
    heading: Mapped[str] = mapped_column(String(500))
    level: Mapped[int] = mapped_column(Integer)
    order_index: Mapped[int] = mapped_column(Integer)
    body_text: Mapped[str] = mapped_column(Text, nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    path: Mapped[str] = mapped_column(String(1000), nullable=True)
    
    # Relationships
    document_version: Mapped[DocumentVersion] = relationship(
        "DocumentVersion",
        back_populates="nodes"
    )
    parent: Mapped[Node | None] = relationship(
        "Node",
        remote_side=[id],
        back_populates="children"
    )
    children: Mapped[list[Node]] = relationship(
        "Node",
        back_populates="parent",
        cascade="all, delete-orphan"
    )
    
    def __repr__(self) -> str:
        return f"<Node(id={self.id}, heading='{self.heading}', level={self.level})>"