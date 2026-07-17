"""Task 1 parsing tests for the real manual and OCR routing."""

from __future__ import annotations

import unicodedata
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageDraw

from app.parsing import pdf_extract as pdf_extract_module
from app.parsing.heading_detect import classify_headings
from app.parsing.pdf_extract import Block, extract_pdf
from app.parsing.tree_builder import _flatten_nodes, build_tree


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MANUAL_PDF = PROJECT_ROOT / "data" / "ct200_manual.pdf"


def _normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


@pytest.fixture(scope="module")
def manual_pipeline():
    blocks, stats = extract_pdf(str(MANUAL_PDF))
    classified = classify_headings(blocks)
    tree = build_tree(classified, str(MANUAL_PDF))
    return {
        "blocks": blocks,
        "stats": stats,
        "classified": classified,
        "tree": tree,
        "nodes": _flatten_nodes(tree),
    }


def test_classification_list_items_are_body_text(manual_pipeline):
    """The numbered classification list under 3.3 must not be treated as headings."""
    classified = manual_pipeline["classified"]
    list_items = [
        item
        for item in classified
        if _normalize(item.block.text).startswith(
            ("1. Normal:", "2. Elevated:", "3. High:", "4. Very High:")
        )
    ]

    assert len(list_items) >= 2
    assert all(item.heading_level is None for item in list_items)


def test_out_of_order_sections_follow_reading_order(manual_pipeline):
    """Tree order should preserve reading order for 3.4 before 3.3."""
    tree = manual_pipeline["tree"]
    root_headings = [_normalize(node.heading) for node in tree]

    idx_34 = next(i for i, heading in enumerate(root_headings) if heading.startswith("3.4 Auto Shutoff"))
    idx_33 = next(
        i
        for i, heading in enumerate(root_headings)
        if heading.startswith("3.3 Result Display and Classification")
    )

    assert idx_34 < idx_33
    assert tree[idx_34].level == 1
    assert tree[idx_33].level == 1


def test_non_contiguous_depth_nests_under_nearest_shallower_heading(manual_pipeline):
    """2.1.1.1 should nest under 2.1 even though 2.1.1 is missing."""
    nodes = manual_pipeline["nodes"]

    parent = next(
        node
        for node in nodes
        if _normalize(node.heading).startswith("2.1 General Specifications")
    )
    child = next(
        node
        for node in nodes
        if _normalize(node.heading).startswith("2.1.1.1 Battery Life Under Typical Use")
    )

    assert child.parent_id == id(parent)
    assert child in parent.children
    assert child.level == 3


def test_native_to_ocr_routing_for_image_only_page(tmp_path, monkeypatch):
    """Image-only pages should be routed to OCR instead of being treated as blank."""
    png_path = tmp_path / "page.png"
    pdf_path = tmp_path / "image_only.pdf"

    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.text((40, 40), "OCR ROUTE TEST", fill="black")
    image.save(png_path)

    doc = pymupdf.open()
    page = doc.new_page(width=800, height=600)
    page.insert_image(pymupdf.Rect(0, 0, 800, 600), filename=str(png_path))
    doc.save(str(pdf_path))
    doc.close()

    ocr_block = Block(
        text="OCR ROUTE TEST",
        font_size=12.0,
        is_bold=False,
        page_number=1,
        bbox=(0.0, 0.0, 100.0, 20.0),
        source="ocr",
        ocr_confidence=91.0,
    )

    called = {"count": 0}

    def fake_ocr(page, page_number, render_dpi=200):
        called["count"] += 1
        return [ocr_block]

    monkeypatch.setattr(pdf_extract_module, "_extract_ocr_page", fake_ocr)

    blocks, stats = extract_pdf(str(pdf_path))

    assert called["count"] == 1
    assert stats["scanned"] == 1
    assert blocks == [ocr_block]
