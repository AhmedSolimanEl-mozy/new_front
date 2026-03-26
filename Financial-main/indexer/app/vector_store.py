"""pgvector store — stores text chunks with their embeddings in PostgreSQL."""

from __future__ import annotations

import logging
import os
from typing import List

import psycopg2
from psycopg2.extras import execute_values
from pgvector.psycopg2 import register_vector

logger = logging.getLogger(__name__)


def _get_connection():
    """Create a new database connection."""
    conn = psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "postgres"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        user=os.getenv("POSTGRES_USER", "raguser"),
        password=os.getenv("POSTGRES_PASSWORD", "ragpass123"),
        dbname=os.getenv("POSTGRES_DB", "raguser"),
    )
    register_vector(conn)
    return conn


def init_vector_store(embedding_dim: int = 768) -> None:
    """Create the pgvector extension and document_chunks table if not exists."""
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
            
            cur.execute(f"""
                CREATE TABLE IF NOT EXISTS document_chunks (
                    id SERIAL PRIMARY KEY,
                    chunk_id TEXT UNIQUE NOT NULL,
                    text TEXT NOT NULL,
                    page_number INTEGER,
                    element_type TEXT,
                    chunk_index INTEGER,
                    metadata JSONB DEFAULT '{{}}',
                    embedding vector({embedding_dim})
                );
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_chunks_embedding
                ON document_chunks
                USING ivfflat (embedding vector_cosine_ops)
                WITH (lists = 100);
            """)
        conn.commit()
        logger.info("✅ Vector store initialised (dim=%d).", embedding_dim)
    except Exception as exc:
        conn.rollback()
        logger.error("❌ Failed to initialise vector store: %s", exc)
        raise
    finally:
        conn.close()


def store_chunks_with_embeddings(
    chunk_ids: List[str],
    texts: List[str],
    page_numbers: List[int],
    element_types: List[str],
    chunk_indices: List[int],
    embeddings: List[List[float]],
    metadata_list: List[dict],
) -> int:
    """Insert chunks and their embeddings into pgvector.

    Returns:
        Number of rows inserted.
    """
    conn = _get_connection()
    try:
        with conn.cursor() as cur:
            import json
            values = [
                (
                    chunk_ids[i],
                    texts[i],
                    page_numbers[i],
                    element_types[i],
                    chunk_indices[i],
                    json.dumps(metadata_list[i], ensure_ascii=False),
                    embeddings[i],
                )
                for i in range(len(chunk_ids))
            ]

            execute_values(
                cur,
                """
                INSERT INTO document_chunks
                    (chunk_id, text, page_number, element_type, chunk_index, metadata, embedding)
                VALUES %s
                ON CONFLICT (chunk_id) DO UPDATE SET
                    text = EXCLUDED.text,
                    embedding = EXCLUDED.embedding,
                    metadata = EXCLUDED.metadata
                """,
                values,
                template="(%s, %s, %s, %s, %s, %s::jsonb, %s::vector)",
            )
        conn.commit()
        logger.info("Stored %d chunks in pgvector.", len(values))
        return len(values)
    except Exception as exc:
        conn.rollback()
        logger.error("Failed to store chunks: %s", exc)
        raise
    finally:
        conn.close()
