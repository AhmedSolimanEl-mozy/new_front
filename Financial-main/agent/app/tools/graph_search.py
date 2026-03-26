"""Graph search tool — structural retrieval from Neo4j.

Uses a module-level driver singleton for connection reuse.

Supports two modes:
  1. Cypher-based queries for structural traversal (Document→Page→Section→LineItem)
  2. Entity name matching for fuzzy graph search
"""

from __future__ import annotations

import logging
import os
from typing import List, Tuple

from neo4j import GraphDatabase

from ..models import GraphTriple, SourceChunk

logger = logging.getLogger(__name__)

# ─── Neo4j Driver Singleton ──────────────────────────────────────────
_driver = None


def _get_driver():
    """Get or create the Neo4j driver (connection pooled internally)."""
    global _driver
    if _driver is None:
        uri = os.getenv("NEO4J_URI", "bolt://neo4j:7687")
        user = os.getenv("NEO4J_USER", "neo4j")
        password = os.getenv("NEO4J_PASSWORD", "neo4jpass123")
        _driver = GraphDatabase.driver(uri, auth=(user, password))
    return _driver


async def graph_search(
    query: str,
    entity_names: List[str] | None = None,
    top_k: int = 10,
) -> Tuple[List[SourceChunk], List[GraphTriple]]:
    """Search the knowledge graph for entities and relationships.

    Uses the Document→Page→Section→LineItem→Number hierarchy.

    Strategies:
    1. If entity_names provided → direct match on LineItem names.
    2. Otherwise → fuzzy text search on LineItem names using query keywords.

    Returns:
        Tuple of (source chunks with graph context, graph triples).
    """
    chunks: List[SourceChunk] = []
    triples: List[GraphTriple] = []

    try:
        driver = _get_driver()
        with driver.session() as session:
            if entity_names:
                # Direct entity match on LineItem nodes
                for name in entity_names:
                    result = session.run(
                        """
                        MATCH (li:LineItem)
                        WHERE li.name CONTAINS $name
                        OPTIONAL MATCH (li)-[r]->(n:Number)
                        OPTIONAL MATCH (s:Section)-[:HAS_ITEM]->(li)
                        OPTIONAL MATCH (p:Page)-[:HAS_SECTION]->(s)
                        RETURN li.name AS item_name,
                               li.unit AS unit,
                               li.page_number AS page_number,
                               type(r) AS relation,
                               n.value AS value,
                               n.year AS year,
                               s.name AS section_name,
                               p.page_number AS source_page
                        LIMIT $limit
                        """,
                        name=name,
                        limit=top_k,
                    )

                    for record in result:
                        context_text = f"{record['item_name']}"
                        if record["value"] and record["year"]:
                            context_text += f" ({record['year']}): {record['value']}"
                        if record["unit"]:
                            context_text += f" {record['unit']}"
                        if record["section_name"]:
                            context_text += f" [{record['section_name']}]"

                        page = record["source_page"] or record["page_number"] or 0

                        if record["relation"] and record["value"]:
                            triples.append(
                                GraphTriple(
                                    source=record["item_name"],
                                    relation=record["relation"],
                                    target=record["value"],
                                    properties={
                                        "year": record["year"] or "",
                                        "page": page,
                                    },
                                )
                            )

                        chunks.append(
                            SourceChunk(
                                text=context_text,
                                page_number=page,
                                element_type="graph_entity",
                                score=1.0,
                                source_type="graph",
                            )
                        )
            else:
                # Fuzzy search — use query keywords against LineItem names
                words = [w.strip() for w in query.split() if len(w.strip()) > 2]
                if not words:
                    return chunks, triples

                # Build CONTAINS conditions
                conditions = " OR ".join(
                    [f"li.name CONTAINS '{w}'" for w in words[:5]]
                )

                result = session.run(
                    f"""
                    MATCH (li:LineItem)
                    WHERE {conditions}
                    OPTIONAL MATCH (li)-[r]->(n:Number)
                    OPTIONAL MATCH (s:Section)-[:HAS_ITEM]->(li)
                    OPTIONAL MATCH (p:Page)-[:HAS_SECTION]->(s)
                    RETURN li.name AS item_name,
                           li.unit AS unit,
                           li.page_number AS page_number,
                           type(r) AS relation,
                           n.value AS value,
                           n.year AS year,
                           s.name AS section_name,
                           p.page_number AS source_page
                    LIMIT $limit
                    """,
                    limit=top_k,
                )

                for record in result:
                    context_text = f"{record['item_name']}"
                    if record["value"] and record["year"]:
                        context_text += f" ({record['year']}): {record['value']}"
                    if record["unit"]:
                        context_text += f" {record['unit']}"
                    if record["section_name"]:
                        context_text += f" [{record['section_name']}]"

                    page = record["source_page"] or record["page_number"] or 0

                    if record["relation"] and record["value"]:
                        triples.append(
                            GraphTriple(
                                source=record["item_name"],
                                relation=record["relation"],
                                target=record["value"],
                                properties={
                                    "year": record["year"] or "",
                                    "page": page,
                                },
                            )
                        )

                    chunks.append(
                        SourceChunk(
                            text=context_text,
                            page_number=page,
                            element_type="graph_entity",
                            score=0.8,
                            source_type="graph",
                        )
                    )

        logger.info(
            "Graph search returned %d chunks and %d triples.",
            len(chunks),
            len(triples),
        )
    except Exception as exc:
        logger.warning("Graph search unavailable: %s", exc)

    return chunks, triples
