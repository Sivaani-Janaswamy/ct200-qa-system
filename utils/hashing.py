"""Content hashing utilities for Task 1."""

from __future__ import annotations

import hashlib


def content_hash(heading: str, level: int, body_text: str) -> str:
	"""Compute SHA256 hash of normalized heading + level + body_text.
	
	Normalization rules:
	- Strip trailing whitespace per line
	- Collapse >2 blank lines to 1
	
	This is the single source of truth for content hashing across the system.
	Any change to this function will affect all existing hashes.
	
	Args:
		heading: The heading text
		level: The heading level (1-6)
		body_text: The body text under this heading
	
	Returns:
		SHA256 hex string
	"""
	# Normalize heading
	normalized_heading = heading.strip()
	
	# Normalize body text
	lines = body_text.split("\n")
	stripped_lines = [line.rstrip() for line in lines]
	
	# Collapse >2 blank lines to 1
	normalized_lines = []
	blank_count = 0
	for line in stripped_lines:
		if line == "":
			blank_count += 1
			if blank_count <= 2:
				normalized_lines.append(line)
		else:
			blank_count = 0
			normalized_lines.append(line)
	
	normalized_body = "\n".join(normalized_lines)
	
	# Create hash input: heading + level + body
	hash_input = f"{normalized_heading}|{level}|{normalized_body}"
	
	# Compute SHA256
	return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
