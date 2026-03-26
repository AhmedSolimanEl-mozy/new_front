"""Pydantic models for the Indexer service.

Handles both new per-page JSON format (from the Vision pipeline)
and internal chunking/indexing models.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


# ─── Per-Page JSON Input (from Ingestion) ────────────────────────────


class Zone(BaseModel):
    """A classified region from a page."""

    type: Optional[str] = "BODY"
    content: Optional[str] = ""
    table_markdown: Optional[str] = None


class GraphNode(BaseModel):
    """A financial entity extracted from a table row."""

    entity: str = ""
    value: str = ""
    year: str = ""
    relationship: str = "HAS_ITEM"
    unit: str = ""


class PageJSON(BaseModel):
    """Schema for a single page_{n}.json file."""

    page_number: int
    zones: List[Zone] = Field(default_factory=list)
    graph_nodes: List[GraphNode] = Field(default_factory=list)
    metadata: dict = Field(default_factory=dict)


# ─── Internal Chunking Models ────────────────────────────────────────


class TextChunk(BaseModel):
    """A semantically coherent text chunk with metadata."""

    chunk_id: str
    text: str
    page_number: int
    element_type: str = "paragraph"
    chunk_index: int = 0
    metadata: dict = Field(default_factory=dict)


class Entity(BaseModel):
    """An extracted entity for the knowledge graph."""

    name: str
    entity_type: str
    properties: dict = Field(default_factory=dict)


class Relationship(BaseModel):
    """A relationship between two entities."""

    source: str
    target: str
    relation_type: str
    properties: dict = Field(default_factory=dict)


# ─── API Models ──────────────────────────────────────────────────────


class IndexFolderRequest(BaseModel):
    """Request to index all page JSONs from a folder."""

    json_dir: str = "/app/output/json"
    doc_id: str = ""
    clear_existing: bool = True


class IndexFolderResponse(BaseModel):
    """Response from batch indexing."""

    success: bool
    message: str = ""
    pages_indexed: int = 0
    pages_failed: List[int] = Field(default_factory=list)
    chunks_in_pgvector: int = 0
    entities_in_neo4j: int = 0
    docs_in_elasticsearch: int = 0


# ─── Legacy Compat (kept for backward compat with old endpoints) ─────


class PageElement(BaseModel):
    """Mirrors the ingestion service's element model."""

    type: str = "Paragraph"
    content: str = ""
    metadata: dict = Field(default_factory=dict)

    @property
    def element_type(self) -> str:
        return self.type

    @property
    def text(self) -> str:
        return self.content


class ParsedPage(BaseModel):
    """Mirrors the ingestion service's page model."""

    page: int
    clean_markdown: str = ""
    elements: List[PageElement] = Field(default_factory=list)

    @property
    def page_number(self) -> int:
        return self.page


class ParsedDocument(BaseModel):
    """Input document from ingestion service."""

    filename: str
    total_pages: int
    pages: List[ParsedPage] = Field(default_factory=list)


class IndexRequest(BaseModel):
    """Request to index a parsed document (legacy)."""

    document: ParsedDocument


class IndexResponse(BaseModel):
    """Response from the indexing pipeline (legacy)."""

    success: bool
    message: str = ""
    chunks_indexed: int = 0
    entities_created: int = 0
    relationships_created: int = 0
