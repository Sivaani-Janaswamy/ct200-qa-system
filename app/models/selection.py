"""Selection models for Task 4."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Selection(Base):
    """A version-pinned selection of nodes."""

    __tablename__ = "selections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    version_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("document_versions.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
    )

    nodes: Mapped[list[SelectionNode]] = relationship(
        "SelectionNode",
        back_populates="selection",
        cascade="all, delete-orphan",
        order_by="SelectionNode.position_index",
    )


class SelectionNode(Base):
    """Join table storing selected node ids in explicit order."""

    __tablename__ = "selection_nodes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    selection_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("selections.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    node_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("nodes.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    position_index: Mapped[int] = mapped_column(Integer, nullable=False)

    selection: Mapped[Selection] = relationship(
        "Selection",
        back_populates="nodes",
    )
    node: Mapped["Node"] = relationship("Node")

    __table_args__ = (
        UniqueConstraint("selection_id", "node_id", name="uq_selection_node"),
    )
