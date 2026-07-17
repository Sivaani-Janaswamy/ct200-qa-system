"""Ingestion service for Task 1 — orchestrates parse -> persist."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.document import DocumentVersion, Node
from app.parsing.heading_detect import classify_headings
from app.parsing.pdf_extract import extract_pdf
from app.parsing.tree_builder import Node as ParserNode, build_tree
from app.utils.hashing import content_hash

if TYPE_CHECKING:
    from app.schemas.document import IngestionResponse


def ingest_document(
    document_slug: str,
    filename: str,
    db: Session
) -> IngestionResponse:
    """Orchestrate the ingestion pipeline for a document.
    
    Args:
        document_slug: The document slug (e.g., "ct200_manual")
        filename: The PDF filename in DATA_DIR
        db: SQLAlchemy database session
    
    Returns:
        IngestionResponse with created DocumentVersion and node counts
    
    Raises:
        FileNotFoundError: If the PDF file doesn't exist
        Exception: If parsing or persistence fails (transaction will be rolled back)
    """
    settings = get_settings()
    pdf_path = Path(settings.data_dir) / filename
    
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
    
    # Stage 1: Extract PDF to blocks
    blocks, _ = extract_pdf(str(pdf_path))
    
    # Stage 2: Classify headings
    classified_blocks = classify_headings(blocks)
    
    # Stage 3: Build tree
    parser_nodes = build_tree(classified_blocks, str(pdf_path))
    
    # Stage 4: Determine next version number
    from sqlalchemy import select
    result = db.execute(
        select(DocumentVersion.version_number.distinct())
        .where(DocumentVersion.document_slug == document_slug)
        .order_by(DocumentVersion.version_number.desc())
    ).first()
    
    next_version = (result[0] + 1) if result and result[0] else 1
    
    # Stage 5: Create DocumentVersion
    doc_version = DocumentVersion(
        document_slug=document_slug,
        version_number=next_version,
        source_filename=filename,
        raw_text=None  # PDFs don't have raw text like markdown
    )
    db.add(doc_version)
    db.flush()  # Get the ID
    
    # Stage 6: Persist node tree recursively
    total_count = _persist_node_tree(
        parser_nodes,
        doc_version.id,
        db,
        parent_id=None,
        path_prefix=""
    )
    
    # Count root nodes (parent_id is None)
    root_count = len(parser_nodes)
    
    db.commit()
    
    # Build response
    from app.schemas.document import DocumentVersionSchema, IngestionResponse
    return IngestionResponse(
        document_version=DocumentVersionSchema.model_validate(doc_version),
        total_node_count=total_count,
        root_node_count=root_count
    )


def _persist_node_tree(
    parser_nodes: list[ParserNode],
    document_version_id: int,
    db: Session,
    parent_id: int | None,
    path_prefix: str
) -> int:
    """Recursively persist parser nodes to database.
    
    Args:
        parser_nodes: List of parser Node objects
        document_version_id: ID of the DocumentVersion
        db: SQLAlchemy session
        parent_id: ID of parent node (None for roots)
        path_prefix: Path string for parent (for building child paths)
    
    Returns:
        Total count of nodes persisted (including children)
    """
    total_count = 0
    
    for parser_node in parser_nodes:
        # Build path for this node
        if path_prefix:
            path = f"{path_prefix}/{parser_node.heading}"
        else:
            path = parser_node.heading
        
        # Compute content hash
        node_hash = content_hash(
            parser_node.heading,
            parser_node.level,
            parser_node.body_text
        )
        
        # Create ORM node
        orm_node = Node(
            document_version_id=document_version_id,
            parent_id=parent_id,
            heading=parser_node.heading,
            level=parser_node.level,
            order_index=parser_node.order_index,
            body_text=parser_node.body_text,
            content_hash=node_hash,
            path=path
        )
        db.add(orm_node)
        db.flush()  # Get the ID for children
        
        total_count += 1
        
        # Recursively persist children
        if parser_node.children:
            child_count = _persist_node_tree(
                parser_node.children,
                document_version_id,
                db,
                parent_id=orm_node.id,
                path_prefix=path
            )
            total_count += child_count
    
    return total_count
