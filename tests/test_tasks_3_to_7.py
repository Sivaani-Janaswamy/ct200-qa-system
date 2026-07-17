"""API tests for Tasks 3-7."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.models.document import Node
from app.services import llm as llm_service


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"


def _flatten_nodes(nodes: list[dict]) -> list[dict]:
    result: list[dict] = []
    for node in nodes:
        result.append(node)
        result.extend(_flatten_nodes(node.get("children", [])))
    return result


def _find_first_node_with_body(nodes: list[dict]) -> dict | None:
    for node in _flatten_nodes(nodes):
        if (node.get("body_text") or "").strip():
            return node
    return None


def _find_first_node_with_children(nodes: list[dict]) -> dict | None:
    for node in _flatten_nodes(nodes):
        if node.get("children"):
            return node
    return None


@pytest.fixture()
def client_and_session(tmp_path, monkeypatch):
    """Build a temporary DB-backed API client and isolated generation store."""
    db_path = tmp_path / "task3_7.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    settings = get_settings()
    settings.data_dir = str(DATA_DIR)
    settings.llm_provider = "mock"
    settings.llm_api_key = ""

    store_dir = tmp_path / "generations"
    monkeypatch.setattr(llm_service, "GENERATION_STORE_DIR", store_dir)

    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    try:
        yield client, testing_session
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.fixture()
def ingested_versions(client_and_session):
    """Ingest v1 and v2 of the real manual."""
    client, session_factory = client_and_session

    first = client.post(
        "/api/v1/documents/ct200_manual/ingest",
        json={"filename": "ct200_manual.pdf"},
    )
    second = client.post(
        "/api/v1/documents/ct200_manual/ingest",
        json={"filename": "ct200_manual_v2.pdf"},
    )
    assert first.status_code == 200
    assert second.status_code == 200

    return {
        "client": client,
        "session_factory": session_factory,
        "v1": first.json(),
        "v2": second.json(),
    }


def _create_selection(client: TestClient, version_id: int, node_ids: list[int]) -> dict:
    response = client.post(
        "/api/v1/selections",
        json={
            "name": "regression selection",
            "version_id": version_id,
            "node_ids": node_ids,
        },
    )
    assert response.status_code == 200
    return response.json()


def test_search_across_heading_and_body(ingested_versions):
    """Search should match both headings and body text."""
    client = ingested_versions["client"]

    tree_response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    assert tree_response.status_code == 200
    tree_payload = tree_response.json()

    body_node = _find_first_node_with_body(tree_payload["nodes"])
    assert body_node is not None
    query = body_node["body_text"].split()[0]

    response = client.get(
        "/api/v1/documents/ct200_manual/search",
        params={"query": query, "version": 1},
    )
    assert response.status_code == 200
    payload = response.json()

    assert payload["document_slug"] == "ct200_manual"
    assert payload["version_number"] == 1
    assert payload["query"] == query
    assert payload["results"]
    assert any(item["id"] == body_node["id"] for item in payload["results"])


def test_diff_endpoint_returns_counts(ingested_versions):
    """Diff should expose counts and node comparisons for v1 vs v2."""
    client = ingested_versions["client"]

    response = client.get(
        "/api/v1/documents/ct200_manual/diff",
        params={"left_version": 1, "right_version": 2},
    )
    assert response.status_code == 200
    payload = response.json()

    assert payload["document_slug"] == "ct200_manual"
    assert payload["left_version_number"] == 1
    assert payload["right_version_number"] == 2
    assert payload["counts"] == {
        "unchanged": 25,
        "changed": 4,
        "new": 1,
        "removed": 0,
    }
    assert payload["node_comparisons"]


def test_selection_api_is_version_pinned(ingested_versions):
    """Selections should store the exact version_id and node ids supplied."""
    client = ingested_versions["client"]
    tree_response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    tree_payload = tree_response.json()
    root_nodes = tree_payload["nodes"][:2]
    node_ids = [root_nodes[0]["id"], root_nodes[1]["id"]]

    payload = _create_selection(client, tree_payload["id"], node_ids)

    assert payload["version_id"] == tree_payload["id"]
    assert payload["node_ids"] == node_ids
    assert payload["name"] == "regression selection"

    lookup = client.get(f"/api/v1/selections/{payload['id']}")
    assert lookup.status_code == 200
    assert lookup.json()["node_ids"] == node_ids


def test_generation_reuse_and_retry(ingested_versions, monkeypatch):
    """Generation should retry malformed JSON once and then reuse the result."""
    client = ingested_versions["client"]
    tree_response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    tree_payload = tree_response.json()
    node_ids = [tree_payload["nodes"][0]["id"], tree_payload["nodes"][1]["id"]]
    selection = _create_selection(client, tree_payload["id"], node_ids)

    valid_payload = json.dumps(
        {
            "test_cases": [
                {
                    "title": "retry case 1",
                    "steps": ["step 1"],
                    "expected_result": "ok",
                },
                {
                    "title": "retry case 2",
                    "steps": ["step 1"],
                    "expected_result": "ok",
                },
                {
                    "title": "retry case 3",
                    "steps": ["step 1"],
                    "expected_result": "ok",
                },
            ]
        }
    )

    calls = {"count": 0}

    def fake_generate_raw_output(selection_schema, nodes):
        calls["count"] += 1
        return "{" if calls["count"] == 1 else valid_payload

    monkeypatch.setattr(llm_service, "_generate_raw_output", fake_generate_raw_output)

    response = client.post(
        "/api/v1/generations",
        json={"selection_id": selection["id"], "force_regenerate": False},
    )
    assert response.status_code == 200
    first = response.json()
    assert first["reused"] is False
    assert len(first["generation"]["test_cases"]) == 3

    second_response = client.post(
        "/api/v1/generations",
        json={"selection_id": selection["id"], "force_regenerate": False},
    )
    assert second_response.status_code == 200
    second = second_response.json()
    assert second["reused"] is True
    assert second["generation"]["id"] == first["generation"]["id"]


def test_retrieval_api_reports_staleness(ingested_versions):
    """Retrieval by selection_id and node_id should expose stale state."""
    client = ingested_versions["client"]
    session_factory = ingested_versions["session_factory"]

    tree_response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    tree_payload = tree_response.json()
    node_ids = [tree_payload["nodes"][0]["id"], tree_payload["nodes"][1]["id"]]
    selection = _create_selection(client, tree_payload["id"], node_ids)

    generation_response = client.post(
        "/api/v1/generations",
        json={"selection_id": selection["id"], "force_regenerate": False},
    )
    assert generation_response.status_code == 200

    fresh_lookup = client.get(f"/api/v1/generations/by-selection/{selection['id']}")
    assert fresh_lookup.status_code == 200
    fresh_payload = fresh_lookup.json()
    assert fresh_payload["generation"]["stale"] is False
    assert fresh_payload["generation"]["generated_at"]
    assert fresh_payload["generation"]["test_cases"]

    db = session_factory()
    try:
        node = db.query(Node).filter(Node.id == node_ids[0]).one()
        node.content_hash = "stale-hash-for-test"
        db.commit()
    finally:
        db.close()

    stale_lookup = client.get(f"/api/v1/generations/by-selection/{selection['id']}")
    assert stale_lookup.status_code == 200
    stale_payload = stale_lookup.json()
    assert stale_payload["generation"]["stale"] is True

    node_lookup = client.get(f"/api/v1/generations/by-node/{node_ids[0]}")
    assert node_lookup.status_code == 200
    node_payload = node_lookup.json()
    assert node_payload["generations"]
    assert node_payload["generations"][0]["stale"] is True
