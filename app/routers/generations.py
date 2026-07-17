"""Generation and retrieval routes for Tasks 5-7."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.generation import (
    GenerationCreateRequest,
    GenerationCreateResponse,
    GenerationLookupResponse,
    NodeGenerationLookupResponse,
)
from app.services.llm import (
    create_generation,
    get_generation_by_selection,
    get_generations_by_node,
)


router = APIRouter(prefix="/api/v1", tags=["generations"])


@router.post("/generations", response_model=GenerationCreateResponse)
def create_generation_route(
    payload: GenerationCreateRequest,
    db: Session = Depends(get_db),
) -> GenerationCreateResponse:
    """Generate test cases for a selection or reuse the cached result."""
    try:
        return create_generation(payload, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/generations/by-selection/{selection_id}",
    response_model=GenerationLookupResponse,
)
def get_generation_for_selection_route(
    selection_id: int,
    db: Session = Depends(get_db),
) -> GenerationLookupResponse:
    """Return the latest generation for a selection."""
    try:
        return get_generation_by_selection(selection_id, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/generations/by-node/{node_id}",
    response_model=NodeGenerationLookupResponse,
)
def get_generations_for_node_route(
    node_id: int,
    db: Session = Depends(get_db),
) -> NodeGenerationLookupResponse:
    """Return all generations that reference a node."""
    try:
        return get_generations_by_node(node_id, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

