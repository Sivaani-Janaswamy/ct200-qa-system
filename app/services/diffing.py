"""Task 2 document version comparison helpers."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.document import DocumentVersion, Node
from app.utils.hashing import content_hash


NodeStatus = Literal["unchanged", "changed", "new", "removed"]


@dataclass(frozen=True)
class NodeComparison:
    """Comparison result for one matched or unmatched node."""

    status: NodeStatus
    left_node_id: int | None
    right_node_id: int | None
    left_heading: str | None
    right_heading: str | None


@dataclass(frozen=True)
class VersionComparison:
    """Comparison between two document versions."""

    document_slug: str
    left_version_number: int
    right_version_number: int
    node_comparisons: list[NodeComparison]


def _normalize_heading(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _node_key(node: Node) -> str:
    """Return a stable structural key used for sequence alignment."""
    return f"{_normalize_heading(node.heading)}|{node.level}"


def _load_document_version(
    document_slug: str,
    version_number: int,
    db: Session,
) -> DocumentVersion:
    document_version = db.execute(
        select(DocumentVersion).where(
            DocumentVersion.document_slug == document_slug,
            DocumentVersion.version_number == version_number,
        )
    ).scalars().first()
    if document_version is None:
        raise LookupError(
            f"Document version not found for slug={document_slug!r} version={version_number}"
        )
    return document_version


def _flatten_nodes(document_version_id: int, db: Session) -> list[Node]:
    """Return nodes in preorder document order for a version."""
    nodes = db.execute(
        select(Node).where(Node.document_version_id == document_version_id)
    ).scalars().all()

    children_by_parent: dict[int | None, list[Node]] = defaultdict(list)
    for node in nodes:
        children_by_parent[node.parent_id].append(node)

    for siblings in children_by_parent.values():
        siblings.sort(key=lambda node: (node.order_index, node.id))

    flattened: list[Node] = []

    def walk(parent_id: int | None) -> None:
        for node in children_by_parent.get(parent_id, []):
            flattened.append(node)
            walk(node.id)

    walk(None)
    return flattened


def compare_document_versions(
    document_slug: str,
    left_version_number: int,
    right_version_number: int,
    db: Session,
) -> VersionComparison:
    """Compare two versions of the same document using preorder alignment.

    Matching strategy:
    - align the two preorder node sequences using normalized heading + level
      fingerprints
    - exact content_hash equality => unchanged
    - fingerprint match with different hash => changed
    - unmatched right-side nodes => new
    - unmatched left-side nodes => removed
    """
    left_version = _load_document_version(document_slug, left_version_number, db)
    right_version = _load_document_version(document_slug, right_version_number, db)

    left_nodes = _flatten_nodes(left_version.id, db)
    right_nodes = _flatten_nodes(right_version.id, db)

    left_keys = [_node_key(node) for node in left_nodes]
    right_keys = [_node_key(node) for node in right_nodes]

    matcher = SequenceMatcher(None, left_keys, right_keys, autojunk=False)
    comparisons: list[NodeComparison] = []

    for tag, left_start, left_end, right_start, right_end in matcher.get_opcodes():
        if tag == "equal":
            for left_node, right_node in zip(
                left_nodes[left_start:left_end],
                right_nodes[right_start:right_end],
            ):
                status: NodeStatus
                if content_hash(
                    left_node.heading,
                    left_node.level,
                    left_node.body_text or "",
                ) == content_hash(
                    right_node.heading,
                    right_node.level,
                    right_node.body_text or "",
                ):
                    status = "unchanged"
                else:
                    status = "changed"
                comparisons.append(
                    NodeComparison(
                        status=status,
                        left_node_id=left_node.id,
                        right_node_id=right_node.id,
                        left_heading=left_node.heading,
                        right_heading=right_node.heading,
                    )
                )
            continue

        if tag == "replace":
            left_slice = left_nodes[left_start:left_end]
            right_slice = right_nodes[right_start:right_end]
            paired_length = min(len(left_slice), len(right_slice))

            for left_node, right_node in zip(
                left_slice[:paired_length],
                right_slice[:paired_length],
            ):
                status = "unchanged" if _nodes_are_identical(left_node, right_node) else "changed"
                comparisons.append(
                    NodeComparison(
                        status=status,
                        left_node_id=left_node.id,
                        right_node_id=right_node.id,
                        left_heading=left_node.heading,
                        right_heading=right_node.heading,
                    )
                )

            for left_node in left_slice[paired_length:]:
                comparisons.append(
                    NodeComparison(
                        status="removed",
                        left_node_id=left_node.id,
                        right_node_id=None,
                        left_heading=left_node.heading,
                        right_heading=None,
                    )
                )

            for right_node in right_slice[paired_length:]:
                comparisons.append(
                    NodeComparison(
                        status="new",
                        left_node_id=None,
                        right_node_id=right_node.id,
                        left_heading=None,
                        right_heading=right_node.heading,
                    )
                )
            continue

        if tag == "delete":
            for left_node in left_nodes[left_start:left_end]:
                comparisons.append(
                    NodeComparison(
                        status="removed",
                        left_node_id=left_node.id,
                        right_node_id=None,
                        left_heading=left_node.heading,
                        right_heading=None,
                    )
                )
            continue

        if tag == "insert":
            for right_node in right_nodes[right_start:right_end]:
                comparisons.append(
                    NodeComparison(
                        status="new",
                        left_node_id=None,
                        right_node_id=right_node.id,
                        left_heading=None,
                        right_heading=right_node.heading,
                    )
                )

    return VersionComparison(
        document_slug=document_slug,
        left_version_number=left_version.version_number,
        right_version_number=right_version.version_number,
        node_comparisons=comparisons,
    )


def _nodes_are_identical(left_node: Node, right_node: Node) -> bool:
    """Return True when two nodes have identical content hashes."""
    return content_hash(
        left_node.heading,
        left_node.level,
        left_node.body_text or "",
    ) == content_hash(
        right_node.heading,
        right_node.level,
        right_node.body_text or "",
    )
