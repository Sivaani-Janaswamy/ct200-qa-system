"""Selection API routes for Task 4."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.selection import SelectionCreateRequest, SelectionSchema
from app.services.selection import create_selection, get_selection


router = APIRouter(prefix="/api/v1", tags=["selections"])


@router.post("/selections", response_model=SelectionSchema)
def create_selection_route(
    payload: SelectionCreateRequest,
    db: Session = Depends(get_db),
) -> SelectionSchema:
    """Create a version-pinned selection."""
    try:
        return create_selection(payload, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/selections/{selection_id}", response_model=SelectionSchema)
def get_selection_route(
    selection_id: int,
    db: Session = Depends(get_db),
) -> SelectionSchema:
    """Return a stored selection."""
    try:
        return get_selection(selection_id, db)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

