"""Vector search tool — semantic retrieval from pgvector.

Uses a module-level connection pool for fast repeated queries.
"""

from __future__ import annotations

import logging
import os
from typing import List

import psycopg2
from psycopg2 import pool as pg_pool
from pgvector.psycopg2 import register_vector

from ..llm_client import generate_embedding
from ..models import SourceChunk

logger = logging.getLogger(__name__)

# ─── Connection Pool (lazy-init singleton) ───────────────────────────
_pool: pg_pool.SimpleConnectionPool | None = None


def _get_pool() -> pg_pool.SimpleConnectionPool:
    """Get or create the connection pool."""
    global _pool
    if _pool is None or _pool.closed:
        _pool = pg_pool.SimpleConnectionPool(
            minconn=1,
            maxconn=5,
            host=os.getenv("POSTGRES_HOST", "postgres"),
            port=int(os.getenv("POSTGRES_PORT", "5432")),
            user=os.getenv("POSTGRES_USER", "raguser"),
            password=os.getenv("POSTGRES_PASSWORD", "ragpass123"),
            dbname=os.getenv("POSTGRES_DB", "ragdb"),
        )
    return _pool


def _get_connection():
    """Get a connection from the pool with pgvector registered."""
    pool = _get_pool()
    conn = pool.getconn()
    try:
        register_vector(conn)
    except Exception:
        pass  # Already registered
    return conn


def _return_connection(conn):
    """Return a connection to the pool."""
    try:
        pool = _get_pool()
        pool.putconn(conn)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


async def vector_search(query: str, top_k: int = 5) -> List[SourceChunk]:
    """Embed the query and perform cosine similarity search in pgvector.

    Args:
        query: User query text.
        top_k: Number of results to return.

    Returns:
        List of SourceChunk results ranked by similarity.
    """
    try:
        query_embedding = await generate_embedding(query)
    except Exception as exc:
        logger.error("Failed to generate query embedding: %s", exc)
        return []

    conn = None
    results: List[SourceChunk] = []

    try:
        conn = _get_connection()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT text, page_number, element_type,
                       1 - (embedding <=> %s::vector) AS similarity
                FROM document_chunks
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (query_embedding, query_embedding, top_k),
            )
            rows = cur.fetchall()

            for row in rows:
                results.append(
                    SourceChunk(
                        text=row[0],
                        page_number=row[1] or 0,
                        element_type=row[2] or "",
                        score=float(row[3]) if row[3] else 0.0,
                        source_type="vector",
                    )
                )

        logger.info("Vector search returned %d results.", len(results))
    except Exception as exc:
        logger.warning("Vector search unavailable: %s", exc)
    finally:
        if conn:
            _return_connection(conn)

    return results
