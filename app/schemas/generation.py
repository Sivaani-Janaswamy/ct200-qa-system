"""Generation schemas for Tasks 5-7."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class GenerationTestCaseSchema(BaseModel):
    """Structured test case generated from a selection."""

    title: str
    steps: list[str] = Field(default_factory=list)
    expected_result: str


class GenerationCreateRequest(BaseModel):
    """Request body for generating test cases from a selection."""

    selection_id: int
    force_regenerate: bool = False


class GenerationSchema(BaseModel):
    """Persisted generation metadata and structured output."""

    id: str
    selection_id: int
    selection_name: str
    version_id: int
    provider: str
    generated_at: datetime
    source_node_ids: list[int] = Field(default_factory=list)
    test_cases: list[GenerationTestCaseSchema] = Field(default_factory=list)
    stale: bool = False


class GenerationCreateResponse(BaseModel):
    """Response for generation creation."""

    reused: bool
    generation: GenerationSchema


class GenerationLookupResponse(BaseModel):
    """Response for retrieval endpoints."""

    generation: GenerationSchema


class NodeGenerationLookupResponse(BaseModel):
    """Response containing generations that reference a node."""

    generations: list[GenerationSchema] = Field(default_factory=list)
