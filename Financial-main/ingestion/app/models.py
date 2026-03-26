"""Pydantic models for the Ingestion service.

Per-page JSON isolation schema:
  Each page is saved as an individual JSON file containing
  zone classifications, graph nodes, and metadata.
"""

from __future__ import annotations

from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


# ─── Zone Types ──────────────────────────────────────────────────────


class ZoneType(str, Enum):
    """Types of zones detected on a page."""

    HEADER = "HEADER"
    FOOTER = "FOOTER"
    TABLE = "TABLE"
    BODY = "BODY"
    TITLE = "TITLE"
    STAMP = "STAMP"
    SIGNATURE = "SIGNATURE"


# ─── Per-Page Structured Output ──────────────────────────────────────


class Zone(BaseModel):
    """A classified region of a page."""

    type: ZoneType = ZoneType.BODY
    content: str = ""
    table_markdown: Optional[str] = None


class GraphNode(BaseModel):
    """A financial entity extracted from a table row."""

    entity: str = ""
    value: str = ""
    year: str = ""
    relationship: str = "HAS_ITEM"
    unit: str = ""


class PageResult(BaseModel):
    """Structured output for a single page — the per-page JSON schema."""

    page_number: int
    zones: List[Zone] = Field(default_factory=list)
    graph_nodes: List[GraphNode] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


# ─── Pipeline Response ───────────────────────────────────────────────


class PipelineResponse(BaseModel):
    """API response for the ingestion pipeline."""

    success: bool
    message: str = ""
    filename: str = ""
    doc_id: str = ""
    total_pages: int = 0
    pages_processed: int = 0
    pages_failed: List[int] = Field(default_factory=list)
    output_dir: str = ""


# ─── DLA (Document Layout Analysis) Models ───────────────────────────


class DLAElement(BaseModel):
    """A detected structural element with bounding box coordinates."""

    element_type: str  # header, footer, signature, table
    element_id: str  # e.g. header_1, table_1
    description: str = ""
    content: str = ""
    bounding_box: List[float] = Field(
        ...,
        min_length=4,
        max_length=4,
        description="[ymin, xmin, ymax, xmax] normalized to 0.0–1.0",
    )


class DLAPageResult(BaseModel):
    """DLA result for a single page."""

    page_number: int
    image_path: str = ""  # MinIO object path
    elements: List[DLAElement] = Field(default_factory=list)
    error: Optional[str] = None


class DLADocumentResult(BaseModel):
    """DLA result for an entire document."""

    doc_id: str
    total_pages: int = 0
    pages: List[DLAPageResult] = Field(default_factory=list)
