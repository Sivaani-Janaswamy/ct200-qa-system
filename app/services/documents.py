"""Read-side document service helpers for Task 1 routes."""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.models.document import DocumentVersion, Node
from app.schemas.document import (
    DocumentSearchResponse,
    DocumentVersionListItem,
    DocumentVersionSchema,
    NodeSchema,
    SearchResultSchema,
)
from app.schemas.diff import NodeComparisonSchema, VersionComparisonSchema
from app.services.diffing import compare_document_versions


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


def _load_document_version_for_read(
    document_slug: str,
    db: Session,
    version: int | None = None,
) -> DocumentVersion:
    stmt = select(DocumentVersion).where(DocumentVersion.document_slug == document_slug)
    if version is None:
        stmt = stmt.order_by(desc(DocumentVersion.version_number)).limit(1)
    else:
        stmt = stmt.where(DocumentVersion.version_number == version).limit(1)

    document_version = db.execute(stmt).scalars().first()
    if document_version is None:
        raise LookupError("Document version not found")
    return document_version


def search_document(
    document_slug: str,
    query: str,
    db: Session,
    version: int | None = None,
) -> DocumentSearchResponse:
    """Search a document version across heading and body text."""
    document_version = _load_document_version_for_read(document_slug, db, version=version)
    needle = query.casefold().strip()
    if not needle:
        return DocumentSearchResponse(
            document_slug=document_slug,
            version_number=document_version.version_number,
            query=query,
            results=[],
        )

    nodes = db.execute(
        select(Node).where(Node.document_version_id == document_version.id)
    ).scalars().all()
    nodes.sort(key=lambda node: (node.order_index, node.id))

    results: list[SearchResultSchema] = []
    for node in nodes:
        heading_text = node.heading or ""
        body_text = node.body_text or ""
        haystack = f"{heading_text}\n{body_text}".casefold()
        if needle not in haystack:
            continue

        snippet_source = body_text if needle in body_text.casefold() else heading_text
        snippet = _make_snippet(snippet_source, query)
        results.append(
            SearchResultSchema(
                id=node.id,
                document_version_id=node.document_version_id,
                parent_id=node.parent_id,
                heading=node.heading,
                level=node.level,
                order_index=node.order_index,
                body_text=node.body_text,
                content_hash=node.content_hash,
                path=node.path,
                snippet=snippet,
            )
        )

    return DocumentSearchResponse(
        document_slug=document_slug,
        version_number=document_version.version_number,
        query=query,
        results=results,
    )


def _make_snippet(text: str, query: str, radius: int = 50) -> str:
    """Create a short search snippet around the first query match."""
    if not text:
        return ""

    lowered = text.casefold()
    needle = query.casefold().strip()
    index = lowered.find(needle)
    if index < 0:
        return text[: radius * 2].strip()

    start = max(0, index - radius)
    end = min(len(text), index + len(query) + radius)
    snippet = text[start:end].strip()
    if start > 0:
        snippet = f"...{snippet}"
    if end < len(text):
        snippet = f"{snippet}..."
    return snippet


def compare_versions(
    document_slug: str,
    left_version: int,
    right_version: int,
    db: Session,
) -> VersionComparisonSchema:
    """Wrap the Task 2 diffing helper in a response schema."""
    comparison = compare_document_versions(
        document_slug=document_slug,
        left_version_number=left_version,
        right_version_number=right_version,
        db=db,
    )
    counts = {"unchanged": 0, "changed": 0, "new": 0, "removed": 0}
    node_comparisons: list[NodeComparisonSchema] = []
    for item in comparison.node_comparisons:
        counts[item.status] += 1
        node_comparisons.append(
            NodeComparisonSchema(
                status=item.status,
                left_node_id=item.left_node_id,
                right_node_id=item.right_node_id,
                left_heading=item.left_heading,
                right_heading=item.right_heading,
            )
        )

    return VersionComparisonSchema(
        document_slug=comparison.document_slug,
        left_version_number=comparison.left_version_number,
        right_version_number=comparison.right_version_number,
        counts=counts,
        node_comparisons=node_comparisons,
    )
