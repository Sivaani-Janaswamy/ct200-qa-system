"""Content hashing utilities for Task 1."""

from __future__ import annotations

import hashlib


def content_hash(heading: str, level: int, body_text: str) -> str:
    """Compute a stable SHA256 hash for a node's content."""
    normalized_heading = heading.strip()

    normalized_lines: list[str] = []
    blank_run = 0
    for line in body_text.splitlines():
        stripped = line.rstrip()
        if stripped:
            blank_run = 0
            normalized_lines.append(stripped)
            continue

        blank_run += 1
        if blank_run == 1:
            normalized_lines.append("")

    normalized_body = "\n".join(normalized_lines)
    hash_input = f"{normalized_heading}|{level}|{normalized_body}"
    return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
