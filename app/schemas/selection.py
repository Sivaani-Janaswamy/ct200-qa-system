"""Selection schemas for Task 4."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class SelectionCreateRequest(BaseModel):
    """Request body for creating a version-pinned selection."""

    name: str
    version_id: int
    node_ids: list[int] = Field(default_factory=list)


class SelectionSchema(BaseModel):
    """Selection response schema."""

    id: int
    name: str
    version_id: int
    node_ids: list[int] = Field(default_factory=list)
    created_at: datetime

    model_config = {"from_attributes": True}
