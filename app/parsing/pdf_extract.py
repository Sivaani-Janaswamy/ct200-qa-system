"""PDF extraction helpers for Task 1 - native + OCR routing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pymupdf  # PyMuPDF
import pytesseract


@dataclass
class Block:
    """Normalized text block from either native PDF extraction or OCR."""

    text: str
    font_size: float
    is_bold: bool
    page_number: int
    bbox: tuple[float, float, float, float]  # (x0, y0, x1, y1) in PDF points
    source: str  # "native" or "ocr"
    ocr_confidence: float | None = None


def _extract_native_page(page: pymupdf.Page, page_number: int) -> list[Block]:
    """Extract text blocks from a native PDF page using PyMuPDF."""
    blocks: list[Block] = []

    page_dict = page.get_text("dict")
    for span_group in page_dict.get("blocks", []):
        if span_group.get("type") != 0:  # type 0 = text, type 1 = image
            continue

        for line in span_group.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "").strip()
                if not text:
                    continue

                font_size = span.get("size", 12.0)
                is_bold = span.get("flags", 0) & 2**4 != 0  # bit 4 = bold
                bbox = span.get("bbox", (0, 0, 0, 0))

                blocks.append(
                    Block(
                        text=text,
                        font_size=font_size,
                        is_bold=is_bold,
                        page_number=page_number,
                        bbox=bbox,
                        source="native",
                    )
                )

    return blocks


def _extract_ocr_page(page: pymupdf.Page, page_number: int, render_dpi: int = 200) -> list[Block]:
    """Extract text blocks from a scanned PDF page using OCR."""
    pix = page.get_pixmap(dpi=render_dpi)
    img_bytes = pix.tobytes("png")

    ocr_data = pytesseract.image_to_data(img_bytes, output_type=pytesseract.Output.DICT)
    scale_factor = 72.0 / render_dpi

    word_groups: dict[tuple[int, int, int], list[dict[str, Any]]] = {}

    for i, word_text in enumerate(ocr_data.get("text", [])):
        conf_raw = ocr_data.get("conf", [])[i]
        block_num = ocr_data.get("block_num", [])[i]
        par_num = ocr_data.get("par_num", [])[i]
        line_num = ocr_data.get("line_num", [])[i]

        if not word_text or not word_text.strip():
            continue

        try:
            conf = float(conf_raw)
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 0:
            continue

        group_key = (block_num, par_num, line_num)
        word_groups.setdefault(group_key, []).append(
            {
                "text": word_text,
                "left": ocr_data.get("left", [])[i],
                "top": ocr_data.get("top", [])[i],
                "width": ocr_data.get("width", [])[i],
                "height": ocr_data.get("height", [])[i],
                "conf": conf,
            }
        )

    blocks: list[Block] = []

    for group in word_groups.values():
        words = [w["text"] for w in group]
        text = " ".join(words).strip()
        if not text:
            continue

        min_left = min(w["left"] for w in group)
        min_top = min(w["top"] for w in group)
        max_right = max(w["left"] + w["width"] for w in group)
        max_bottom = max(w["top"] + w["height"] for w in group)
        avg_conf = sum(w["conf"] for w in group) / len(group)

        x0 = min_left * scale_factor
        y0 = min_top * scale_factor
        x1 = max_right * scale_factor
        y1 = max_bottom * scale_factor

        blocks.append(
            Block(
                text=text,
                font_size=12.0,
                is_bold=False,
                page_number=page_number,
                bbox=(x0, y0, x1, y1),
                source="ocr",
                ocr_confidence=avg_conf,
            )
        )

    return blocks


def extract_pdf(pdf_path: str, text_threshold: int = 20) -> tuple[list[Block], dict[str, int]]:
    """Extract text blocks from a PDF, routing each page to native or OCR."""
    doc = pymupdf.open(pdf_path)
    all_blocks: list[Block] = []
    stats = {"native": 0, "scanned": 0, "total": len(doc)}

    for page_num, page in enumerate(doc):
        page_number = page_num + 1  # 1-indexed

        native_blocks = _extract_native_page(page, page_number)
        native_text = " ".join(block.text for block in native_blocks)
        has_visual_content = bool(page.get_images(full=True))

        if len(native_text.strip()) < text_threshold and has_visual_content:
            ocr_blocks = _extract_ocr_page(page, page_number)
            if ocr_blocks:
                all_blocks.extend(ocr_blocks)
                stats["scanned"] += 1
            else:
                all_blocks.extend(native_blocks)
                stats["native"] += 1
        else:
            all_blocks.extend(native_blocks)
            stats["native"] += 1

    doc.close()
    return all_blocks, stats
