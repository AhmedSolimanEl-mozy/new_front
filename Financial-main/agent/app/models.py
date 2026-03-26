"""Pydantic models for the Agent service."""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class QueryRequest(BaseModel):
    """Incoming user query."""
    query: str
    top_k: int = Field(default=5, ge=1, le=20)
    use_vector: bool = True
    use_graph: bool = True
    use_keyword: bool = True
    session_id: Optional[str] = None  # Chat thread UUID (for memory & checkpointer)
    user_id: Optional[str] = None     # Injected server-side from JWT (not from client)


class SourceChunk(BaseModel):
    """A retrieved source chunk for attribution."""
    text: str
    page_number: int = 0
    element_type: str = ""
    score: float = 0.0
    source_type: str = ""  # "vector", "graph", "keyword"


class GraphTriple(BaseModel):
    """An entity-relationship triple from the knowledge graph."""
    source: str
    relation: str
    target: str
    properties: dict = Field(default_factory=dict)


class QueryResponse(BaseModel):
    """Response to the user query."""
    answer: str
    sources: List[SourceChunk] = Field(default_factory=list)
    graph_triples: List[GraphTriple] = Field(default_factory=list)
    retrieval_strategy: str = ""
    confidence: float = 0.0
    chart_data: Optional[str] = None  # Plotly JSON string; None when no chart


class ToolResult(BaseModel):
    """Result from a single retrieval tool."""
    tool_name: str
    chunks: List[SourceChunk] = Field(default_factory=list)
    triples: List[GraphTriple] = Field(default_factory=list)
    raw_context: str = ""
