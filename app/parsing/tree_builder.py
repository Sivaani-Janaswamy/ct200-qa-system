"""Tree-building helpers for Task 1 — constructs Node tree from classified blocks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pymupdf
import pdfplumber

from app.parsing.heading_detect import ClassifiedBlock
from app.parsing.table_extract import extract_native_tables


@dataclass
class Node:
	"""A node in the document tree (matches SQLAlchemy model structure)."""
	heading: str
	level: int
	order_index: int
	body_text: str
	page_number: int
	parent_id: int | None = None
	children: list[Node] = field(default_factory=list)
	tables: list[dict[str, Any]] = field(default_factory=list)  # Tables under this node


def build_tree(
	classified_blocks: list[ClassifiedBlock],
	pdf_path: str
) -> list[Node]:
	"""Build a tree of Nodes from classified blocks.
	
	Returns:
		list of root-level Nodes (those with parent=None)
	"""
	# Track all nodes for parent lookup
	all_nodes: list[Node] = []
	root_nodes: list[Node] = []
	
	# Stack to track current hierarchy path (shallowest to deepest)
	# Each entry is (level, node)
	hierarchy_stack: list[tuple[int, Node]] = []
	
	# Current body text accumulator
	current_body_parts: list[str] = []
	
	# Track order_index per parent
	sibling_counters: dict[int, int] = {}  # parent_id -> next order_index
	
	for classified in classified_blocks:
		block = classified.block
		
		if classified.heading_level is not None:
			# This is a heading block - create a new node
			heading = block.text.strip()
			level = classified.heading_level
			
			# Flush accumulated body text to previous node
			if current_body_parts and hierarchy_stack:
				last_node = hierarchy_stack[-1][1]
				last_node.body_text = " ".join(current_body_parts).strip()
				current_body_parts = []
			
			# Find parent: nearest preceding node with shallower level
			parent = None
			while hierarchy_stack and hierarchy_stack[-1][0] >= level:
				hierarchy_stack.pop()
			
			if hierarchy_stack:
				parent = hierarchy_stack[-1][1]
				parent_id = id(parent)  # Use id as temporary identifier
			else:
				parent_id = None
			
			# Determine order_index
			order_index = sibling_counters.get(parent_id, 0)
			sibling_counters[parent_id] = order_index + 1
			
			# Create node
			node = Node(
				heading=heading,
				level=level,
				order_index=order_index,
				body_text="",
				page_number=block.page_number,
				parent_id=parent_id
			)
			
			# Add to hierarchy
			hierarchy_stack.append((level, node))
			
			# Add to parent's children or root
			if parent:
				parent.children.append(node)
			else:
				root_nodes.append(node)
			
			all_nodes.append(node)
		else:
			# Body text - accumulate for current heading
			current_body_parts.append(block.text)
	
	# Flush final body text
	if current_body_parts and hierarchy_stack:
		last_node = hierarchy_stack[-1][1]
		last_node.body_text = " ".join(current_body_parts).strip()
	
	# Attach tables to their parent nodes
	_attach_tables_to_nodes(root_nodes, pdf_path, classified_blocks)
	
	return root_nodes


def _attach_tables_to_nodes(root_nodes: list[Node], pdf_path: str, classified_blocks: list[ClassifiedBlock]) -> None:
	"""Extract tables from PDF pages and attach them to the appropriate parent nodes."""
	# Open with pdfplumber for table extraction
	with pdfplumber.open(pdf_path) as pdf:
		for page_num, page in enumerate(pdf.pages):
			page_number = page_num + 1
			
			tables = extract_native_tables(page)
			if not tables:
				continue
			
			# Get table bounding box from pdfplumber
			table_bboxes = page.find_tables()
			if not table_bboxes:
				continue
			
			# For each table, find the closest preceding heading by vertical position
			for table_bbox in table_bboxes:
				table_top = table_bbox.bbox[1]  # y0 (top) in PDF points
				
				# Find all heading blocks on this page
				page_headings = [
					c for c in classified_blocks 
					if c.block.page_number == page_number and c.heading_level is not None
				]
				
				# Find the heading closest to but above the table
				closest_heading = None
				min_distance = float('inf')
				
				for heading in page_headings:
					heading_bottom = heading.block.bbox[3]  # y1 (bottom) in PDF points
					if heading_bottom < table_top:  # Heading is above table
						distance = table_top - heading_bottom
						if distance < min_distance:
							min_distance = distance
							closest_heading = heading
				
				# If we found a close heading, find its corresponding node
				if closest_heading:
					target_node = _find_node_by_heading(root_nodes, closest_heading.block.text)
					if target_node:
						target_node.tables.extend(tables)
						break  # Attach all tables on this page to the same heading
				else:
					# Fallback: use last heading on page
					target_node = _find_last_heading_on_page(root_nodes, page_number)
					if target_node:
						target_node.tables.extend(tables)


def _find_node_by_heading(nodes: list[Node], heading_text: str) -> Node | None:
	"""Find a node by its heading text."""
	all_nodes = _flatten_nodes(nodes)
	for node in all_nodes:
		if node.heading == heading_text:
			return node
	return None


def _find_last_heading_on_page(nodes: list[Node], page_number: int) -> Node | None:
	"""Find the last heading node on a given page for table attachment.
	
	Tables typically appear immediately after their associated heading,
	so we want the last heading on the page.
	"""
	all_nodes = _flatten_nodes(nodes)
	page_nodes = [n for n in all_nodes if n.page_number == page_number]
	
	if not page_nodes:
		# No node on this page, find the last node before this page
		before_page = [n for n in all_nodes if n.page_number < page_number]
		return before_page[-1] if before_page else None
	
	# Return the last node on the page (in document order)
	return page_nodes[-1]


def _find_node_for_page(nodes: list[Node], page_number: int) -> Node | None:
	"""Find the most appropriate node to attach content from a given page.
	
	Prefer nodes on the same page, choosing the deepest (most specific) one.
	"""
	candidates = [node for node in nodes if node.page_number == page_number]
	
	if not candidates:
		# No node on this page, find the last node before this page
		all_nodes = _flatten_nodes(nodes)
		before_page = [n for n in all_nodes if n.page_number < page_number]
		return before_page[-1] if before_page else None
	
	# Return the deepest node (highest level number)
	return max(candidates, key=lambda n: n.level)


def _flatten_nodes(nodes: list[Node]) -> list[Node]:
	"""Flatten tree into a list of all nodes in document order."""
	result = []
	for node in nodes:
		result.append(node)
		result.extend(_flatten_nodes(node.children))
	return result


def print_tree(nodes: list[Node], indent: int = 0) -> None:
	"""Print tree structure for debugging."""
	for node in nodes:
		prefix = "  " * indent
		parent_info = f" (parent: {node.parent_id})" if node.parent_id else ""
		print(f"{prefix}- [{node.level}] {node.heading}{parent_info} (page {node.page_number})")
		if node.body_text:
			body_preview = node.body_text[:50].replace("\n", " ")
			print(f"{prefix}  Body: {body_preview}...")
		if node.tables:
			print(f"{prefix}  Tables: {len(node.tables)} table(s)")
		print_tree(node.children, indent + 1)