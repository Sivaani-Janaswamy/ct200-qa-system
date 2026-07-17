"""Heading detection helpers for Task 1 — font-size clustering + numbering cross-check."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from app.parsing.pdf_extract import Block


@dataclass
class ClassifiedBlock:
	"""A Block with heading level classification."""
	block: Block
	heading_level: int | None  # 1-6 if heading, None if body text
	signal_conflict: str | None  # description if font-size and numbering disagree


def _extract_numbering_depth(text: str) -> int:
	"""Extract the depth of a numbered heading pattern (e.g., '4.2' -> 2, '2.1.1.1' -> 4)."""
	match = re.match(r"^(\d+(?:\.\d+)*)\s+", text.strip())
	if match:
		return match.group(1).count(".")
	return 0


def _cluster_font_sizes(blocks: list[Block]) -> tuple[set[float], float]:
	"""Cluster font sizes to identify heading levels vs body text.
	
	Returns:
		tuple of (heading_sizes set, body_size)
	"""
	# Only use native blocks for font-size clustering
	native_blocks = [b for b in blocks if b.source == "native"]
	
	if not native_blocks:
		return set(), 12.0
	
	# Count frequency of each font size
	size_counter = Counter(b.font_size for b in native_blocks)
	
	# Most common size is body text
	body_size = size_counter.most_common(1)[0][0]
	
	# Distinct sizes larger than body are potential headings
	# Sort descending to get H1, H2, etc.
	all_sizes = sorted(size_counter.keys(), reverse=True)
	
	# Heuristic: sizes significantly larger than body (at least 1.4x) are headings
	# This filters out the 12.87pt "subheading" size that's close to body
	heading_sizes = {s for s in all_sizes if s > body_size * 1.4}
	
	return heading_sizes, body_size


def classify_headings(blocks: list[Block]) -> list[ClassifiedBlock]:
	"""Classify blocks as headings or body text using font-size and numbering signals.
	
	Returns:
		list of ClassifiedBlock with heading_level and signal_conflict flags
	"""
	heading_sizes, body_size = _cluster_font_sizes(blocks)
	
	classified: list[ClassifiedBlock] = []
	
	for block in blocks:
		# Only native blocks get reliable font-size detection
		if block.source == "native":
			font_level = None
			if block.font_size in heading_sizes:
				# Map font size to heading level (largest = H1, etc.)
				sorted_sizes = sorted(heading_sizes, reverse=True)
				if block.font_size in sorted_sizes:
					font_level = sorted_sizes.index(block.font_size) + 1
			
			# Numbering signal
			numbering_depth = _extract_numbering_depth(block.text)
			numbering_level = numbering_depth if numbering_depth > 0 else None
			
			# Primary signal: font-size + bold
			is_heading_by_font = font_level is not None and block.is_bold
			
			# Secondary signal: numbering + bold + slightly larger than body
			# This handles cases like 1.1, 2.1 etc. that are bold at 12.87pt
			is_heading_by_numbering_bold = (
				numbering_level is not None and 
				block.is_bold and 
				block.font_size > body_size
			)
			
			# Tertiary signal: deep numbering + bold (handles 2.1.1.1 case at body font)
			is_heading_by_deep_numbering = (
				numbering_level is not None and 
				numbering_level >= 2 and  # At least 2 levels deep
				block.is_bold
			)
			
			# Final decision
			heading_level = None
			signal_conflict = None
			
			if is_heading_by_font:
				heading_level = font_level
				# If numbering disagrees, flag it
				if numbering_level is not None and numbering_level != heading_level:
					signal_conflict = f"Font size suggests H{heading_level}, numbering suggests depth {numbering_level}"
			elif is_heading_by_numbering_bold:
				# Numbering + bold + slightly larger than body = heading
				heading_level = numbering_level
			elif is_heading_by_deep_numbering:
				# Deep numbering + bold is a heading even at body font size
				heading_level = numbering_level
				signal_conflict = f"Deep numbering ({numbering_level} levels) + bold at body font size"
			
			classified.append(ClassifiedBlock(
				block=block,
				heading_level=heading_level,
				signal_conflict=signal_conflict
			))
		else:
			# OCR blocks: rely primarily on numbering, lower confidence
			numbering_depth = _extract_numbering_depth(block.text)
			heading_level = numbering_depth if numbering_depth > 0 else None
			
			classified.append(ClassifiedBlock(
				block=block,
				heading_level=heading_level,
				signal_conflict="OCR source - low confidence" if heading_level else None
			))
	
	return classified