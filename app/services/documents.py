"""Read-side document service helpers for Task 1 routes."""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.document import DocumentVersion, Node
from app.schemas.document import (
    DocumentVersionListItem,
    DocumentVersionSchema,
    NodeSchema,
)


def _node_to_schema(node: Node) -> NodeSchema:
    """Convert a Node ORM object into a recursive Pydantic schema."""
    children = sorted(node.children, key=lambda child: child.order_index)
    return NodeSchema(
        id=node.id,
        document_version_id=node.document_version_id,
        parent_id=node.parent_id,
        heading=node.heading,
        level=node.level,
        order_index=node.order_index,
        body_text=node.body_text,
        content_hash=node.content_hash,
        path=node.path,
        children=[_node_to_schema(child) for child in children],
    )


def _document_version_to_schema(document_version: DocumentVersion) -> DocumentVersionSchema:
    """Convert a DocumentVersion ORM object into a recursive schema."""
    nodes = sorted(document_version.nodes, key=lambda node: node.order_index)
    return DocumentVersionSchema(
        id=document_version.id,
        document_slug=document_version.document_slug,
        version_number=document_version.version_number,
        source_filename=document_version.source_filename,
        ingested_at=document_version.ingested_at,
        raw_text=document_version.raw_text,
        nodes=[_node_to_schema(node) for node in nodes],
    )


def list_document_versions(
    document_slug: str,
    db: Session,
) -> list[DocumentVersionListItem]:
    """Return all versions for a document slug ordered by version number."""
    stmt = (
        select(DocumentVersion)
        .where(DocumentVersion.document_slug == document_slug)
        .order_by(DocumentVersion.version_number.asc())
    )
    versions = db.execute(stmt).scalars().all()
    return [
        DocumentVersionListItem(
            id=version.id,
            version_number=version.version_number,
            ingested_at=version.ingested_at,
        )
        for version in versions
    ]


def get_document_version_tree(
    document_slug: str,
    db: Session,
    version: int | None = None,
) -> DocumentVersionSchema:
    """Return a document version with its nested node tree."""
    stmt = select(DocumentVersion).where(DocumentVersion.document_slug == document_slug)
    if version is None:
        stmt = stmt.order_by(desc(DocumentVersion.version_number)).limit(1)
    else:
        stmt = stmt.where(DocumentVersion.version_number == version).limit(1)

    document_version = db.execute(stmt).scalars().first()
    if document_version is None:
        raise LookupError("Document version not found")

    return _document_version_to_schema(document_version)


def get_node_tree(node_id: int, db: Session) -> NodeSchema:
    """Return a node with its recursive children tree."""
    node = db.execute(select(Node).where(Node.id == node_id)).scalars().first()
    if node is None:
        raise LookupError("Node not found")
    return _node_to_schema(node)
