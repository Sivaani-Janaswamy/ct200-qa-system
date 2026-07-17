"""PDF extraction helpers for Task 1 — native + OCR routing."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pymupdf  # PyMuPDF
import pytesseract
from pdf2image import convert_from_path


@dataclass
class Block:
	"""Normalized text block from either native PDF extraction or OCR."""
	text: str
	font_size: float
	is_bold: bool
	page_number: int
	bbox: tuple[float, float, float, float]  # (x0, y0, x1, y1) in PDF points
	source: str  # "native" or "ocr"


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
				
				blocks.append(Block(
					text=text,
					font_size=font_size,
					is_bold=is_bold,
					page_number=page_number,
					bbox=bbox,
					source="native"
				))
	
	return blocks


def _extract_ocr_page(page: pymupdf.Page, page_number: int, render_dpi: int = 200) -> list[Block]:
	"""Extract text blocks from a scanned PDF page using OCR."""
	# Render page to image
	pix = page.get_pixmap(dpi=render_dpi)
	img_bytes = pix.tobytes("png")
	
	# Run OCR with bounding box data
	ocr_data = pytesseract.image_to_data(img_bytes, output_type=pytesseract.Output.DICT)
	
	# Scale factor to convert pixel coordinates to PDF points
	scale_factor = 72.0 / render_dpi
	
	# Group words by block_num, par_num, line_num
	word_groups: dict[tuple[int, int, int], list[dict[str, Any]]] = {}
	
	for i, word_text in enumerate(ocr_data.get("text", [])):
		conf = ocr_data.get("conf", [])[i]
		block_num = ocr_data.get("block_num", [])[i]
		par_num = ocr_data.get("par_num", [])[i]
		line_num = ocr_data.get("line_num", [])[i]
		
		# Filter out low-confidence and empty words
		if conf == -1 or not word_text or not word_text.strip():
			continue
		
		group_key = (block_num, par_num, line_num)
		if group_key not in word_groups:
			word_groups[group_key] = []
		
		word_groups[group_key].append({
			"text": word_text,
			"left": ocr_data.get("left", [])[i],
			"top": ocr_data.get("top", [])[i],
			"width": ocr_data.get("width", [])[i],
			"height": ocr_data.get("height", [])[i],
		})
	
	blocks: list[Block] = []
	
	for group in word_groups.values():
		# Combine words into a line
		words = [w["text"] for w in group]
		text = " ".join(words).strip()
		if not text:
			continue
		
		# Compute bounding box for the line
		min_left = min(w["left"] for w in group)
		min_top = min(w["top"] for w in group)
		max_right = max(w["left"] + w["width"] for w in group)
		max_bottom = max(w["top"] + w["height"] for w in group)
		
		# Convert pixel bbox to PDF points
		x0 = min_left * scale_factor
		y0 = min_top * scale_factor
		x1 = max_right * scale_factor
		y1 = max_bottom * scale_factor
		
		# OCR doesn't give font size reliably; use a reasonable default
		# and mark as not bold since we can't detect it from OCR
		font_size = 12.0
		is_bold = False
		
		blocks.append(Block(
			text=text,
			font_size=font_size,
			is_bold=is_bold,
			page_number=page_number,
			bbox=(x0, y0, x1, y1),
			source="ocr"
		))
	
	return blocks


def extract_pdf(pdf_path: str, text_threshold: int = 20) -> tuple[list[Block], dict[str, int]]:
	"""Extract text blocks from a PDF, routing each page to native or OCR.
	
	Returns:
		tuple of (blocks list, stats dict with native/scanned page counts)
	"""
	doc = pymupdf.open(pdf_path)
	all_blocks: list[Block] = []
	stats = {"native": 0, "scanned": 0, "total": len(doc)}
	
	for page_num, page in enumerate(doc):
		page_number = page_num + 1  # 1-indexed
		
		# Try native extraction first
		native_blocks = _extract_native_page(page, page_number)
		native_text = " ".join(b.text for b in native_blocks)
		
		# Decision: if native text is below threshold, treat as scanned
		if len(native_text.strip()) < text_threshold:
			# Check if page has visual content (not blank)
			if page.get_text().strip():  # Has some content but below threshold
				# Still try OCR as fallback
				ocr_blocks = _extract_ocr_page(page, page_number)
				if ocr_blocks:
					all_blocks.extend(ocr_blocks)
					stats["scanned"] += 1
				else:
					# OCR also failed, use native anyway
					all_blocks.extend(native_blocks)
					stats["native"] += 1
			else:
				# Blank page, use native (empty)
				all_blocks.extend(native_blocks)
				stats["native"] += 1
		else:
			# Native extraction succeeded
			all_blocks.extend(native_blocks)
			stats["native"] += 1
	
	doc.close()
	return all_blocks, stats