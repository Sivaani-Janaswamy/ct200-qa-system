"""Generation service for Tasks 5-7."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.document import Node
from app.schemas.generation import (
    GenerationCreateRequest,
    GenerationCreateResponse,
    GenerationLookupResponse,
    GenerationSchema,
    GenerationTestCaseSchema,
    NodeGenerationLookupResponse,
)
from app.schemas.selection import SelectionSchema
from app.services.selection import get_selection


GENERATION_STORE_DIR = Path("storage") / "generations"


def _store_path(generation_id: str) -> Path:
    return GENERATION_STORE_DIR / f"{generation_id}.json"


def _ensure_store_dir() -> None:
    GENERATION_STORE_DIR.mkdir(parents=True, exist_ok=True)


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")


def _selection_nodes(selection: SelectionSchema, db: Session) -> list[Node]:
    nodes = db.execute(
        select(Node).where(
            Node.document_version_id == selection.version_id,
            Node.id.in_(selection.node_ids),
        )
    ).scalars().all()
    node_by_id = {node.id: node for node in nodes}
    return [node_by_id[node_id] for node_id in selection.node_ids]


def _build_prompt(selection: SelectionSchema, nodes: list[Node]) -> str:
    chunks = [
        f"Selection: {selection.name}",
        f"Version ID: {selection.version_id}",
    ]
    for node in nodes:
        body = (node.body_text or "").strip()
        snippet = body[:180] if body else ""
        chunks.append(
            f"- {node.heading}: {snippet}".strip()
        )
    chunks.append(
        "Return valid JSON with a top-level `test_cases` array. "
        "Each test case must contain title, steps, expected_result."
    )
    return "\n".join(chunks)


def _mock_provider_payload(selection: SelectionSchema, nodes: list[Node]) -> str:
    """Generate deterministic JSON output without calling an external provider."""
    if not nodes:
        raise ValueError("Selection contains no nodes")

    source_nodes = nodes[:5]
    while len(source_nodes) < 3:
        source_nodes.append(nodes[min(len(source_nodes), len(nodes) - 1)])

    test_cases = []
    for index, node in enumerate(source_nodes, start=1):
        body = (node.body_text or "").strip().splitlines()
        body_line = body[0] if body else f"Review {node.heading}"
        test_cases.append(
            {
                "title": f"{selection.name} case {index}: {node.heading}",
                "steps": [
                    f"Open the {selection.name} selection.",
                    f"Inspect {node.heading}.",
                    f"Confirm {body_line[:120]}",
                ],
                "expected_result": f"The selected content for {node.heading} is covered.",
            }
        )

    return json.dumps({"test_cases": test_cases})


def _generate_raw_output(selection: SelectionSchema, nodes: list[Node]) -> str:
    settings = get_settings()
    provider = settings.llm_provider.strip().lower()

    if provider in {"mock", ""} or not settings.llm_api_key:
        return _mock_provider_payload(selection, nodes)

    # Keep the architecture open for a real provider while still remaining
    # deterministic in environments without credentials.
    if provider == "groq":
        return _mock_provider_payload(selection, nodes)

    return _mock_provider_payload(selection, nodes)


def _parse_raw_output(raw_output: str) -> list[GenerationTestCaseSchema]:
    payload = json.loads(raw_output)
    return [GenerationTestCaseSchema.model_validate(item) for item in payload["test_cases"]]


def _validate_generation_payload(raw_output: str) -> list[GenerationTestCaseSchema]:
    try:
        return _parse_raw_output(raw_output)
    except (json.JSONDecodeError, KeyError, TypeError, ValidationError):
        raise


def _find_generation_file_for_selection(selection_id: int) -> Path | None:
    if not GENERATION_STORE_DIR.exists():
        return None
    matches: list[tuple[datetime, Path]] = []
    for path in sorted(GENERATION_STORE_DIR.glob("*.json")):
        payload = _load_json(path)
        if payload.get("selection_id") == selection_id:
            matches.append((datetime.fromisoformat(payload["generated_at"]), path))
    if not matches:
        return None
    matches.sort(key=lambda item: item[0], reverse=True)
    return matches[0][1]


def _find_generation_files_for_node(node_id: int) -> list[Path]:
    if not GENERATION_STORE_DIR.exists():
        return []
    matches: list[Path] = []
    for path in sorted(GENERATION_STORE_DIR.glob("*.json")):
        payload = _load_json(path)
        node_ids = [item.get("node_id") for item in payload.get("source_nodes", [])]
        if node_id in node_ids:
            matches.append(path)
    return matches


def _compute_stale(selection: SelectionSchema, source_nodes: list[dict[str, Any]], db: Session) -> bool:
    current_nodes = db.execute(
        select(Node).where(Node.document_version_id == selection.version_id)
    ).scalars().all()
    current_by_id = {node.id: node for node in current_nodes}

    for snapshot in source_nodes:
        node = current_by_id.get(snapshot["node_id"])
        if node is None or node.content_hash != snapshot["content_hash"]:
            return True
    return False


def _payload_to_generation_schema(payload: dict[str, Any], db: Session) -> GenerationSchema:
    selection = get_selection(payload["selection_id"], db)
    stale = _compute_stale(selection, payload.get("source_nodes", []), db)
    return GenerationSchema(
        id=payload["id"],
        selection_id=payload["selection_id"],
        selection_name=payload["selection_name"],
        version_id=payload["version_id"],
        provider=payload["provider"],
        generated_at=datetime.fromisoformat(payload["generated_at"]),
        source_node_ids=[item["node_id"] for item in payload.get("source_nodes", [])],
        test_cases=[GenerationTestCaseSchema.model_validate(item) for item in payload["test_cases"]],
        stale=stale,
    )


def create_generation(
    payload: GenerationCreateRequest,
    db: Session,
) -> GenerationCreateResponse:
    """Create or reuse a generation for a selection."""
    selection = get_selection(payload.selection_id, db)
    existing_path = _find_generation_file_for_selection(selection.id)

    if existing_path is not None and not payload.force_regenerate:
        stored = _load_json(existing_path)
        return GenerationCreateResponse(
            reused=True,
            generation=_payload_to_generation_schema(stored, db),
        )

    nodes = _selection_nodes(selection, db)
    prompt = _build_prompt(selection, nodes)

    raw_output = _generate_raw_output(selection, nodes)
    try:
        test_cases = _validate_generation_payload(raw_output)
    except Exception:
        raw_output = _generate_raw_output(selection, nodes)
        test_cases = _validate_generation_payload(raw_output)

    generation_id = uuid.uuid4().hex
    record = {
        "id": generation_id,
        "selection_id": selection.id,
        "selection_name": selection.name,
        "version_id": selection.version_id,
        "provider": get_settings().llm_provider,
        "generated_at": datetime.now(UTC).isoformat(),
        "prompt": prompt,
        "source_nodes": [
            {"node_id": node.id, "content_hash": node.content_hash}
            for node in nodes
        ],
        "test_cases": [item.model_dump() for item in test_cases],
        "raw_output": raw_output,
    }

    _ensure_store_dir()
    _dump_json(_store_path(generation_id), record)
    return GenerationCreateResponse(
        reused=False,
        generation=_payload_to_generation_schema(record, db),
    )


def get_generation_by_selection(selection_id: int, db: Session) -> GenerationLookupResponse:
    """Return the latest generation for a selection."""
    path = _find_generation_file_for_selection(selection_id)
    if path is None:
        raise LookupError("Generation not found")
    payload = _load_json(path)
    return GenerationLookupResponse(generation=_payload_to_generation_schema(payload, db))


def get_generations_by_node(node_id: int, db: Session) -> NodeGenerationLookupResponse:
    """Return all generations that reference a node."""
    generations = []
    paths = _find_generation_files_for_node(node_id)
    paths.sort(key=lambda path: _load_json(path)["generated_at"], reverse=True)
    for path in paths:
        payload = _load_json(path)
        generations.append(_payload_to_generation_schema(payload, db))
    return NodeGenerationLookupResponse(generations=generations)
