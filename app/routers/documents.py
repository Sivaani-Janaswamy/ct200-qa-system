"""Task 1 document routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.document import (
    DocumentIngestRequest,
    DocumentVersionListItem,
    DocumentVersionSchema,
    IngestionResponse,
    NodeSchema,
)
from app.services.documents import (
    get_document_version_tree,
    get_node_tree,
    list_document_versions,
)
from app.services.ingestion import ingest_document


router = APIRouter(prefix="/api/v1", tags=["documents"])


@router.post("/documents/{document_slug}/ingest", response_model=IngestionResponse)
def ingest_document_route(
    document_slug: str,
    payload: DocumentIngestRequest,
    db: Session = Depends(get_db),
) -> IngestionResponse:
    """Ingest a document file from the configured data directory."""
    try:
        return ingest_document(document_slug=document_slug, filename=payload.filename, db=db)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # pragma: no cover - defensive route-level guard
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.get(
    "/documents/{document_slug}/versions",
    response_model=list[DocumentVersionListItem],
)
def get_document_versions(
    document_slug: str,
    db: Session = Depends(get_db),
) -> list[DocumentVersionListItem]:
    """List all versions for a document slug."""
    return list_document_versions(document_slug=document_slug, db=db)


@router.get("/documents/{document_slug}/tree", response_model=DocumentVersionSchema)
def get_document_tree(
    document_slug: str,
    version: int | None = None,
    db: Session = Depends(get_db),
) -> DocumentVersionSchema:
    """Return the full nested tree for a document version."""
    try:
        return get_document_version_tree(document_slug=document_slug, db=db, version=version)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/nodes/{node_id}", response_model=NodeSchema)
def get_node(
    node_id: int,
    db: Session = Depends(get_db),
) -> NodeSchema:
    """Return a single node and its nested children."""
    try:
        return get_node_tree(node_id=node_id, db=db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
