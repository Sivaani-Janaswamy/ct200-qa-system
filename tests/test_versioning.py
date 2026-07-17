"""Task 2 versioning tests for document comparison."""

from __future__ import annotations

from pathlib import Path
import unicodedata

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.db import Base, get_db
from app.main import app
from app.services.diffing import compare_document_versions


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


@pytest.fixture()
def versioning_client(tmp_path):
    """Create a fresh SQLite DB and FastAPI client for versioning tests."""
    db_path = tmp_path / "versioning.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )
    testing_session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    settings = get_settings()
    settings.data_dir = str(DATA_DIR)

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


def _ingest(client: TestClient, slug: str, filename: str) -> dict:
    response = client.post(
        f"/api/v1/documents/{slug}/ingest",
        json={"filename": filename},
    )
    assert response.status_code == 200
    return response.json()


def _compare_counts(comparison) -> dict[str, int]:
    counts = {"unchanged": 0, "changed": 0, "new": 0, "removed": 0}
    for item in comparison.node_comparisons:
        counts[item.status] += 1
    return counts


@pytest.fixture()
def ingested_versions(versioning_client):
    client, session_factory = versioning_client
    v1 = _ingest(client, "ct200_manual", "ct200_manual.pdf")
    v2 = _ingest(client, "ct200_manual", "ct200_manual_v2.pdf")
    session = session_factory()
    try:
        yield client, session, v1, v2
    finally:
        session.close()


def test_ingest_v1_creates_version_one(versioning_client):
    """Version 1 should ingest as the first version for the slug."""
    client, session_factory = versioning_client
    session = session_factory()
    try:
        payload = _ingest(client, "ct200_manual", "ct200_manual.pdf")
        assert payload["document_version"]["version_number"] == 1
        assert payload["document_version"]["document_slug"] == "ct200_manual"
    finally:
        session.close()


def test_ingest_v2_creates_version_two(versioning_client):
    """Version 2 should auto-increment without overwriting version 1."""
    client, session_factory = versioning_client
    session = session_factory()
    try:
        first = _ingest(client, "ct200_manual", "ct200_manual.pdf")
        second = _ingest(client, "ct200_manual", "ct200_manual_v2.pdf")

        assert first["document_version"]["version_number"] == 1
        assert second["document_version"]["version_number"] == 2
        assert second["document_version"]["document_slug"] == "ct200_manual"
        assert second["document_version"]["source_filename"] == "ct200_manual_v2.pdf"
    finally:
        session.close()


def test_unchanged_node_detection(ingested_versions):
    """Unchanged nodes should be detected via identical content hashes."""
    client, session, _, _ = ingested_versions
    comparison = compare_document_versions("ct200_manual", 1, 2, session)
    counts = _compare_counts(comparison)

    assert counts["unchanged"] == 25
    assert any(
        item.status == "unchanged" and item.left_heading == "1. Device Overview"
        for item in comparison.node_comparisons
    )


def test_changed_node_detection(ingested_versions):
    """Body edits should classify as changed, not new or removed."""
    client, session, _, _ = ingested_versions
    comparison = compare_document_versions("ct200_manual", 1, 2, session)

    changed_headings = {
        _normalize(item.left_heading or "")
        for item in comparison.node_comparisons
        if item.status == "changed"
    }

    assert changed_headings == {
        "2.1.1.1 battery life under typical use",
        "3.1 powering on and profile selection",
        "4.2 error codes",
        "4.3 alarm thresholds",
    }


def test_new_node_detection(ingested_versions):
    """The inserted v2 section should classify as new when comparing v1 -> v2."""
    client, session, _, _ = ingested_versions
    comparison = compare_document_versions("ct200_manual", 1, 2, session)

    new_headings = {
        item.right_heading
        for item in comparison.node_comparisons
        if item.status == "new"
    }

    assert new_headings == {"5.3 Data Export"}


def test_removed_node_detection(ingested_versions):
    """The same inserted section should classify as removed when comparing v2 -> v1."""
    client, session, _, _ = ingested_versions
    comparison = compare_document_versions("ct200_manual", 2, 1, session)

    removed_headings = {
        item.left_heading
        for item in comparison.node_comparisons
        if item.status == "removed"
    }

    assert removed_headings == {"5.3 Data Export"}
