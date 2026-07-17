"""Document schemas for Task 1."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class DocumentIngestRequest(BaseModel):
    """Request body for document ingestion."""

    filename: str


class NodeSchema(BaseModel):
    """Pydantic schema for Node."""
    
    id: int
    document_version_id: int
    parent_id: int | None = None
    heading: str
    level: int
    order_index: int
    body_text: str | None = None
    content_hash: str
    path: str | None = None
    children: list[NodeSchema] = Field(default_factory=list)
    
    model_config = {"from_attributes": True}


class DocumentVersionListItem(BaseModel):
    """Lightweight document version listing item."""

    id: int
    version_number: int
    ingested_at: datetime

    model_config = {"from_attributes": True}


class DocumentVersionSchema(BaseModel):
    """Pydantic schema for DocumentVersion."""
    
    id: int
    document_slug: str
    version_number: int
    source_filename: str
    ingested_at: datetime
    raw_text: str | None = None
    nodes: list[NodeSchema] = Field(default_factory=list)
    
    model_config = {"from_attributes": True}


class IngestionResponse(BaseModel):
    """Response schema for document ingestion."""

    document_version: DocumentVersionSchema
    total_node_count: int
    root_node_count: int


class SearchResultSchema(BaseModel):
    """Result item for document search."""

    id: int
    document_version_id: int
    parent_id: int | None = None
    heading: str
    level: int
    order_index: int
    body_text: str | None = None
    content_hash: str
    path: str | None = None
    snippet: str


class DocumentSearchResponse(BaseModel):
    """Response schema for search across a document version."""

    document_slug: str
    version_number: int
    query: str
    results: list[SearchResultSchema] = Field(default_factory=list)
