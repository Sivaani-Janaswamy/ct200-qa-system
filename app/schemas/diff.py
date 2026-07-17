"""Diff schemas for Task 3."""

from __future__ import annotations

from pydantic import BaseModel, Field


class NodeComparisonSchema(BaseModel):
    """Comparison between two matching nodes."""

    status: str
    left_node_id: int | None = None
    right_node_id: int | None = None
    left_heading: str | None = None
    right_heading: str | None = None


class VersionComparisonSchema(BaseModel):
    """Document version diff response."""

    document_slug: str
    left_version_number: int
    right_version_number: int
    counts: dict[str, int]
    node_comparisons: list[NodeComparisonSchema] = Field(default_factory=list)
