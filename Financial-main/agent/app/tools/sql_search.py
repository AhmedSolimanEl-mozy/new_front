"""SQL search tool — structured financial data retrieval from PostgreSQL.

Uses a module-level connection pool for fast repeated queries.
"""

from __future__ import annotations

import logging
import os
import re
from typing import List

import psycopg2
from psycopg2 import pool as pg_pool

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
    """Get a connection from the pool."""
    return _get_pool().getconn()


def _return_connection(conn):
    """Return a connection to the pool."""
    try:
        _get_pool().putconn(conn)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass


def _extract_search_terms(query: str) -> List[str]:
    """Extract meaningful Arabic search terms from the query."""
    # Remove common question words / stop words
    stop_words = {
        "ما", "هي", "هو", "كم", "في", "من", "إلى", "على", "عن",
        "هل", "أين", "كيف", "لماذا", "متى", "التي", "الذي", "التى",
        "قيمة", "مبلغ", "إجمالي", "عام", "سنة", "كان", "كانت",
        "what", "is", "the", "how", "much", "total", "value", "of",
    }
    # Split on whitespace and filter
    words = re.split(r"\s+", query.strip())
    terms = [w for w in words if w and w not in stop_words and len(w) > 1]
    
    # Expand terms by stripping the 'ال' prefix for better matching
    expanded_terms = set()
    for t in terms:
        expanded_terms.add(t)
        if t.startswith("ال") and len(t) > 3:
            expanded_terms.add(t[2:])
            
    return list(expanded_terms)


async def sql_search(query: str, top_k: int = 10) -> List[SourceChunk]:
    """Search nbe_financial_records in PostgreSQL using pattern matching.

    Matches against both category and account_name columns.
    Returns structured financial data as SourceChunk results.
    """
    conn = None
    results: List[SourceChunk] = []

    try:
        conn = _get_connection()

        # Check if the table exists
        with conn.cursor() as cur:
            cur.execute("""
                SELECT EXISTS (
                    SELECT FROM information_schema.tables
                    WHERE table_name = 'nbe_financial_records'
                );
            """)
            if not cur.fetchone()[0]:
                logger.warning("Table nbe_financial_records does not exist.")
                return []

        terms = _extract_search_terms(query)
        if not terms:
            terms = [query.strip()]

        # Build WHERE clause: match ANY term in category OR account_name
        conditions = []
        params = []
        for term in terms:
            conditions.append("(account_name ILIKE %s OR category ILIKE %s)")
            params.extend([f"%{term}%", f"%{term}%"])

        where_clause = " OR ".join(conditions)

        with conn.cursor() as cur:
            cur.execute(f"""
                SELECT id, category, account_name, value_2024, value_2023
                FROM nbe_financial_records
                WHERE {where_clause}
            """, params)

            rows = cur.fetchall()
            
            scored_rows = []
            for row in rows:
                _id, category, account_name, val_2024, val_2023 = row
                content_lower = f"{category} {account_name}".lower()
                
                # Calculate match score based on how many terms are found
                match_count = sum(1 for t in terms if t.lower() in content_lower)
                
                if match_count > 0:
                    score = min(0.95, 0.5 + (match_count * 0.15))
                    scored_rows.append((score, row))
                    
            # Sort by score descending, then by original ID ascending
            scored_rows.sort(key=lambda x: (-x[0], x[1][0]))
            
            for score, row in scored_rows[:top_k]:
                _id, category, account_name, val_2024, val_2023 = row

                # Format as readable text
                text = (
                    f"{account_name}\n"
                    f"  الفئة: {category}\n"
                    f"  ٢٠٢٤: {val_2024:,} مليون جنيه\n"
                    f"  ٢٠٢٣: {val_2023:,} مليون جنيه"
                )

                results.append(
                    SourceChunk(
                        text=text,
                        page_number=0,  # SQL data has no page number
                        element_type="financial_record",
                        score=score,
                        source_type="sql",
                    )
                )

        logger.info("SQL search returned %d results for query: %s", len(results), query[:50])

    except Exception as exc:
        logger.warning("SQL search unavailable: %s", exc)
    finally:
        if conn:
            _return_connection(conn)

    return results
