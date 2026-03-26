"""Neo4j graph store — builds financial document tree from per-page JSONs.

Builds the hierarchy: Document → Page(n) → Section → LineItem
with year-specific value relationships.
"""

from __future__ import annotations

import logging
import os
from typing import List, Tuple

from neo4j import GraphDatabase

from .models import GraphNode

logger = logging.getLogger(__name__)


def _get_driver():
    """Create Neo4j driver."""
    uri = os.getenv("NEO4J_URI", "bolt://neo4j:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "neo4jpass123")
    return GraphDatabase.driver(uri, auth=(user, password))


def init_graph_store() -> None:
    """Create constraints and indexes in Neo4j."""
    driver = _get_driver()
    try:
        with driver.session() as session:
            # Core constraints
            session.run(
                "CREATE CONSTRAINT doc_name IF NOT EXISTS "
                "FOR (d:Document) REQUIRE d.name IS UNIQUE"
            )
            session.run(
                "CREATE CONSTRAINT page_id IF NOT EXISTS "
                "FOR (p:Page) REQUIRE p.page_id IS UNIQUE"
            )
            session.run(
                "CREATE INDEX lineitem_name IF NOT EXISTS "
                "FOR (li:LineItem) ON (li.name)"
            )
            session.run(
                "CREATE INDEX number_value IF NOT EXISTS "
                "FOR (n:Number) ON (n.value)"
            )
        logger.info("Neo4j graph store initialised with financial schema.")
    except Exception as exc:
        logger.error("Neo4j init failed: %s", exc)
    finally:
        driver.close()


def store_page_graph(
    document_name: str,
    page_number: int,
    graph_nodes: List[GraphNode],
    statement_type: str = "unknown",
) -> Tuple[int, int]:
    """Build the financial document tree from extracted graph nodes.

    Creates:
      (:Document)-[:HAS_PAGE]->(:Page)-[:HAS_SECTION]->(:Section)
      (:Section)-[:HAS_ITEM]->(:LineItem)-[:VALUE_IN_{year}]->(:Number)

    Args:
        document_name: Name of the source document.
        page_number: 1-indexed page number.
        graph_nodes: List of extracted GraphNode from VLM.
        statement_type: Type of financial statement (e.g., 'Balance Sheet').

    Returns:
        Tuple of (entities_created, relationships_created).
    """
    if not graph_nodes:
        return 0, 0

    driver = _get_driver()
    entities_created = 0
    relationships_created = 0

    try:
        with driver.session() as session:
            # Create Document node
            session.run(
                "MERGE (d:Document {name: $name})",
                name=document_name,
            )

            # Create Page node
            page_id = f"{document_name}_page_{page_number}"
            session.run(
                "MERGE (p:Page {page_id: $page_id}) "
                "SET p.page_number = $page_number, "
                "    p.statement_type = $statement_type",
                page_id=page_id,
                page_number=page_number,
                statement_type=statement_type,
            )
            session.run(
                "MATCH (d:Document {name: $doc_name}) "
                "MATCH (p:Page {page_id: $page_id}) "
                "MERGE (d)-[:HAS_PAGE]->(p)",
                doc_name=document_name,
                page_id=page_id,
            )
            entities_created += 2  # Document + Page
            relationships_created += 1

            # Create Section node for this statement
            section_id = f"{page_id}_{statement_type}"
            session.run(
                "MERGE (s:Section {section_id: $section_id}) "
                "SET s.name = $statement_type, s.page_number = $page_number",
                section_id=section_id,
                statement_type=statement_type,
                page_number=page_number,
            )
            session.run(
                "MATCH (p:Page {page_id: $page_id}) "
                "MATCH (s:Section {section_id: $section_id}) "
                "MERGE (p)-[:HAS_SECTION]->(s)",
                page_id=page_id,
                section_id=section_id,
            )
            entities_created += 1
            relationships_created += 1

            # Create LineItem nodes with year-specific values
            for node in graph_nodes:
                if not node.entity:
                    continue

                # Create/merge LineItem
                session.run(
                    "MERGE (li:LineItem {name: $name, page_number: $page_number}) "
                    "SET li.unit = $unit",
                    name=node.entity.strip(),
                    page_number=page_number,
                    unit=node.unit or "",
                )
                entities_created += 1

                # Link Section → LineItem
                session.run(
                    "MATCH (s:Section {section_id: $section_id}) "
                    "MATCH (li:LineItem {name: $name, page_number: $page_number}) "
                    "MERGE (s)-[:HAS_ITEM]->(li)",
                    section_id=section_id,
                    name=node.entity.strip(),
                    page_number=page_number,
                )
                relationships_created += 1

                # Create Number node with year relationship
                if node.value and node.year:
                    year_clean = node.year.strip()
                    value_clean = node.value.strip()
                    rel_type = f"VALUE_IN_{year_clean}"

                    session.run(
                        f"MATCH (li:LineItem {{name: $name, page_number: $page_number}}) "
                        f"MERGE (n:Number {{value: $value, year: $year}}) "
                        f"MERGE (li)-[:{rel_type}]->(n)",
                        name=node.entity.strip(),
                        page_number=page_number,
                        value=value_clean,
                        year=year_clean,
                    )
                    entities_created += 1
                    relationships_created += 1

        logger.info(
            "Page %d: stored %d entities and %d relationships in Neo4j.",
            page_number, entities_created, relationships_created,
        )
    except Exception as exc:
        logger.error("Failed to store graph for page %d: %s", page_number, exc)
    finally:
        driver.close()

    return entities_created, relationships_created
