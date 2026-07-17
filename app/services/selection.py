"""Selection service for Task 4."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import DocumentVersion, Node
from app.models.selection import Selection, SelectionNode
from app.schemas.selection import SelectionCreateRequest, SelectionSchema


def _selection_to_schema(selection: Selection) -> SelectionSchema:
    node_ids = [selection_node.node_id for selection_node in sorted(
        selection.nodes, key=lambda item: item.position_index
    )]
    return SelectionSchema(
        id=selection.id,
        name=selection.name,
        version_id=selection.version_id,
        node_ids=node_ids,
        created_at=selection.created_at,
    )


def create_selection(payload: SelectionCreateRequest, db: Session) -> SelectionSchema:
    """Create a version-pinned selection of node ids."""
    if not payload.node_ids:
        raise ValueError("At least one node_id is required")
    if len(set(payload.node_ids)) != len(payload.node_ids):
        raise ValueError("node_ids must be unique")

    version = db.execute(
        select(DocumentVersion).where(DocumentVersion.id == payload.version_id)
    ).scalars().first()
    if version is None:
        raise LookupError("Document version not found")

    nodes = db.execute(
        select(Node).where(Node.id.in_(payload.node_ids))
    ).scalars().all()
    if len(nodes) != len(payload.node_ids):
        raise LookupError("One or more nodes not found")

    node_by_id = {node.id: node for node in nodes}
    mismatched = [
        node_id
        for node_id in payload.node_ids
        if node_by_id[node_id].document_version_id != payload.version_id
    ]
    if mismatched:
        raise ValueError("All selected nodes must belong to the supplied version_id")

    selection = Selection(name=payload.name, version_id=payload.version_id)
    db.add(selection)
    db.flush()

    for index, node_id in enumerate(payload.node_ids):
        db.add(
            SelectionNode(
                selection_id=selection.id,
                node_id=node_id,
                position_index=index,
            )
        )

    db.commit()
    db.refresh(selection)
    return _selection_to_schema(selection)


def get_selection(selection_id: int, db: Session) -> SelectionSchema:
    """Load a selection by id."""
    selection = db.execute(
        select(Selection).where(Selection.id == selection_id)
    ).scalars().first()
    if selection is None:
        raise LookupError("Selection not found")
    return _selection_to_schema(selection)

