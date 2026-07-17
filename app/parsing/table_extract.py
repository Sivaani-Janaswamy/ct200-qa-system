"""Native table extraction helpers for Task 1."""

from __future__ import annotations

from collections.abc import Iterable
import re


def _normalize_header(header: str) -> str:
	cleaned = re.sub(r"[^0-9A-Za-z]+", "_", header.strip().lower())
	return cleaned.strip("_")


def _clean_cell_value(value: object) -> str:
	if value is None:
		return ""
	val_str = value if isinstance(value, str) else str(value)
	lines = val_str.split("\n")
	return " ".join(part for part in (line.strip() for line in lines) if part)


def _rows_to_records(rows: list[list[object]]) -> list[dict[str, str]]:
	if not rows:
		return []

	header_row = rows[0]
	headers = [_normalize_header(_clean_cell_value(cell)) for cell in header_row]
	records: list[dict[str, str]] = []

	for row in rows[1:]:
		record: dict[str, str] = {}
		for index, header in enumerate(headers):
			if not header:
				continue
			cell_value = _clean_cell_value(row[index]) if index < len(row) else ""
			record[header] = cell_value
		if any(value for value in record.values()):
			records.append(record)

	return records


def extract_native_tables(page: object) -> list[list[dict[str, str]]]:
	"""Return tables extracted from a native-text PDF page.

	pdfplumber's `extract_tables()` is the only supported path for Task 1.
	Each table is converted into a list of row dictionaries using the table's
	actual header row.
	"""

	raw_tables = getattr(page, "extract_tables")()
	if not raw_tables:
		return []

	structured_tables: list[list[dict[str, str]]] = []
	for table in raw_tables:
		if isinstance(table, Iterable):
			records = _rows_to_records(list(table))
			# Filter out empty/fragmented tables (need at least header + 1 data row)
			if len(records) >= 2:  # Header + at least one data row
				structured_tables.append(records)

	return structured_tables