"""Task 1 API-level tests for the document router."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.models.document import DocumentVersion


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"


def _node_has_children(node: dict) -> bool:
    children = node.get("children", [])
    return bool(children)


def _find_first_node_with_children(nodes: list[dict]) -> dict | None:
    for node in nodes:
        if _node_has_children(node):
            return node
        nested = _find_first_node_with_children(node.get("children", []))
        if nested is not None:
            return nested
    return None


@pytest.fixture()
def client_and_engine(tmp_path):
    """Create a fresh SQLite database and FastAPI test client."""
    db_path = tmp_path / "test_ct200.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    Base.metadata.create_all(bind=engine)

    settings = get_settings()
    settings.data_dir = str(DATA_DIR)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    client = TestClient(app)
    try:
        yield client, TestingSessionLocal
    finally:
        client.close()
        app.dependency_overrides.clear()
        engine.dispose()


@pytest.fixture()
def seeded_document(client_and_engine):
    """Seed the temporary DB with two ingestions of the real manual."""
    client, SessionLocal = client_and_engine

    ingest_payload = {"filename": "ct200_manual.pdf"}
    first = client.post("/api/v1/documents/ct200_manual/ingest", json=ingest_payload)
    assert first.status_code == 200
    first_json = first.json()

    second = client.post("/api/v1/documents/ct200_manual/ingest", json=ingest_payload)
    assert second.status_code == 200
    second_json = second.json()

    db = SessionLocal()
    try:
        versions = (
            db.query(DocumentVersion)
            .filter(DocumentVersion.document_slug == "ct200_manual")
            .order_by(DocumentVersion.version_number.asc())
            .all()
        )
        assert [version.version_number for version in versions] == [1, 2]
    finally:
        db.close()

    return {
        "client": client,
        "first": first_json,
        "second": second_json,
    }


def test_post_ingest_creates_version_and_counts(client_and_engine):
    """POST /ingest should create a DocumentVersion and return node counts."""
    client, SessionLocal = client_and_engine

    response = client.post(
        "/api/v1/documents/ct200_manual/ingest",
        json={"filename": "ct200_manual.pdf"},
    )

    assert response.status_code == 200
    payload = response.json()

    assert set(payload.keys()) == {"document_version", "total_node_count", "root_node_count"}
    assert payload["total_node_count"] > 0
    assert payload["root_node_count"] > 0

    document_version = payload["document_version"]
    assert document_version["document_slug"] == "ct200_manual"
    assert document_version["version_number"] == 1
    assert document_version["source_filename"] == "ct200_manual.pdf"
    assert "ingested_at" in document_version
    assert document_version["nodes"]

    db = SessionLocal()
    try:
        stored_versions = (
            db.query(DocumentVersion)
            .filter(DocumentVersion.document_slug == "ct200_manual")
            .all()
        )
        assert len(stored_versions) == 1
        assert stored_versions[0].version_number == 1
    finally:
        db.close()


def test_get_versions_returns_ascending_version_numbers(seeded_document):
    """GET /versions should return ascending version numbers with metadata."""
    client = seeded_document["client"]

    response = client.get("/api/v1/documents/ct200_manual/versions")
    assert response.status_code == 200

    payload = response.json()
    assert [item["version_number"] for item in payload] == [1, 2]

    for item in payload:
        assert set(item.keys()) == {"id", "version_number", "ingested_at"}
        assert isinstance(item["id"], int)
        assert isinstance(item["version_number"], int)
        assert isinstance(item["ingested_at"], str)


def test_get_tree_returns_nested_hierarchy(seeded_document):
    """GET /tree should return a nested version tree."""
    client = seeded_document["client"]

    response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    assert response.status_code == 200

    payload = response.json()
    assert payload["document_slug"] == "ct200_manual"
    assert payload["version_number"] == 1
    assert isinstance(payload["nodes"], list)
    assert len(payload["nodes"]) > 0
    root_count = sum(1 for node in payload["nodes"] if node["parent_id"] is None)
    assert root_count == seeded_document["first"]["root_node_count"]

    root_node = payload["nodes"][0]
    assert set(root_node.keys()) >= {
        "id",
        "document_version_id",
        "parent_id",
        "heading",
        "level",
        "order_index",
        "body_text",
        "content_hash",
        "path",
        "children",
    }

    assert root_node["parent_id"] is None
    assert isinstance(root_node["children"], list)

    child_node = _find_first_node_with_children(payload["nodes"])
    assert child_node is not None
    first_child = child_node["children"][0]
    assert first_child["parent_id"] == child_node["id"]
    assert isinstance(first_child["children"], list)

    root_count = sum(1 for node in payload["nodes"] if node["parent_id"] is None)
    assert root_count > 0


def test_get_node_returns_children_and_content_hash(seeded_document):
    """GET /nodes/{node_id} should return one node with children and a hash."""
    client = seeded_document["client"]

    tree_response = client.get("/api/v1/documents/ct200_manual/tree?version=1")
    assert tree_response.status_code == 200
    tree_payload = tree_response.json()

    root_with_children = _find_first_node_with_children(tree_payload["nodes"])
    assert root_with_children is not None
    node_id = root_with_children["id"]

    response = client.get(f"/api/v1/nodes/{node_id}")
    assert response.status_code == 200

    payload = response.json()
    assert payload["id"] == node_id
    assert payload["content_hash"]
    assert isinstance(payload["content_hash"], str)
    assert isinstance(payload["children"], list)
    assert payload["heading"] == root_with_children["heading"]
    assert payload["level"] == root_with_children["level"]
    assert payload["children"]
