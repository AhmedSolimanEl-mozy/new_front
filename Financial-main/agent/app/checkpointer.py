"""LangGraph Checkpointer — persists agent state per thread_id in PostgreSQL.

Uses the LangGraph PostgresSaver (psycopg v3 driver) to store graph
checkpoints so that a user can resume a conversation seamlessly by
providing the same session/thread_id.
"""

from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

# ─── Build psycopg v3 connection string ──────────────────────────────

_PG_USER = os.getenv("POSTGRES_USER", "raguser")
_PG_PASS = os.getenv("POSTGRES_PASSWORD", "ragpass123")
_PG_HOST = os.getenv("POSTGRES_HOST", "postgres")
_PG_PORT = os.getenv("POSTGRES_PORT", "5432")
_PG_DB = os.getenv("POSTGRES_DB", "ragdb")

# psycopg v3 uses "postgresql://" (not "postgresql+asyncpg://")
CHECKPOINT_CONN_STRING = (
    f"postgresql://{_PG_USER}:{_PG_PASS}@{_PG_HOST}:{_PG_PORT}/{_PG_DB}"
)

# ─── Checkpointer Singleton ─────────────────────────────────────────

_checkpointer = None


def get_checkpointer():
    """Get or create a LangGraph PostgresSaver checkpointer.

    The checkpointer is a singleton that uses psycopg (v3) to persist
    LangGraph state. It automatically creates its internal tables
    (checkpoints, checkpoint_writes) on first use.

    Returns:
        A PostgresSaver instance configured for the project database.
    """
    global _checkpointer
    if _checkpointer is not None:
        return _checkpointer

    try:
        from langgraph.checkpoint.postgres import PostgresSaver
        import psycopg

        conn = psycopg.connect(CHECKPOINT_CONN_STRING)
        _checkpointer = PostgresSaver(conn)
        _checkpointer.setup()  # Creates checkpoint tables if they don't exist
        logger.info("LangGraph PostgresSaver checkpointer initialised (sync).")
        return _checkpointer
    except ImportError:
        logger.warning(
            "langgraph.checkpoint.postgres not available. "
            "Install 'langgraph-checkpoint-postgres' for persistent checkpoints. "
            "Falling back to MemorySaver."
        )
        from langgraph.checkpoint.memory import MemorySaver
        _checkpointer = MemorySaver()
        return _checkpointer
    except Exception as exc:
        logger.error("Failed to initialise PostgresSaver: %s. Using MemorySaver.", exc)
        from langgraph.checkpoint.memory import MemorySaver
        _checkpointer = MemorySaver()
        return _checkpointer
