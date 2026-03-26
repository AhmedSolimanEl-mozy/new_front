"""SQLAlchemy ORM models for User, Session, ChatMessage, and MemoryFact.

Uses pgvector's Vector column type for embedding storage and HNSW
indexing for fast cosine-similarity search.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Column,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, relationship


# ─── Declarative Base ────────────────────────────────────────────────


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


# ─── Embedding dimension (nomic-embed-text = 768) ───────────────────

EMBEDDING_DIM = 768


# ─── User ────────────────────────────────────────────────────────────


class User(Base):
    """Registered user account."""

    __tablename__ = "users"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    email = Column(String(320), unique=True, nullable=False, index=True)
    hashed_password = Column(String(128), nullable=False)
    full_name = Column(String(256), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    sessions = relationship("Session", back_populates="user", cascade="all, delete-orphan")
    memory_facts = relationship("MemoryFact", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<User {self.email}>"


# ─── Session (chat thread) ──────────────────────────────────────────


class Session(Base):
    """A chat session / thread belonging to a user."""

    __tablename__ = "sessions"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(512), nullable=True, default="محادثة جديدة")
    summary = Column(Text, nullable=True)
    summary_embedding = Column(Vector(EMBEDDING_DIM), nullable=True)
    
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    user = relationship("User", back_populates="sessions")
    messages = relationship(
        "ChatMessage", back_populates="session", cascade="all, delete-orphan",
        order_by="ChatMessage.created_at",
    )

    def __repr__(self) -> str:
        return f"<Session {self.id} user={self.user_id}>"


# ─── ChatMessage ─────────────────────────────────────────────────────


class ChatMessage(Base):
    """A single message within a chat session."""

    __tablename__ = "chat_messages"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    session_id = Column(
        Uuid, ForeignKey("sessions.id", ondelete="CASCADE"), nullable=False, index=True,
    )
    role = Column(String(16), nullable=False)  # "user" | "assistant"
    content = Column(Text, nullable=False)
    embedding = Column(Vector(EMBEDDING_DIM), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    session = relationship("Session", back_populates="messages")

    def __repr__(self) -> str:
        return f"<ChatMessage {self.role} session={self.session_id}>"


# ─── MemoryFact (long-term user memory) ─────────────────────────────


class MemoryFact(Base):
    """An extracted fact / preference stored for long-term memory retrieval."""

    __tablename__ = "memory_facts"

    id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id = Column(Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    fact_text = Column(Text, nullable=False)
    embedding = Column(Vector(EMBEDDING_DIM), nullable=False)
    source_session_id = Column(Uuid, ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    # Relationships
    user = relationship("User", back_populates="memory_facts")

    def __repr__(self) -> str:
        return f"<MemoryFact user={self.user_id} text={self.fact_text[:40]}>"


# ─── HNSW Indexes for cosine similarity search ──────────────────────

# These indexes accelerate <=> (cosine distance) queries on embeddings.

Index(
    "ix_chat_messages_embedding_hnsw",
    ChatMessage.embedding,
    postgresql_using="ivfflat",
    postgresql_with={"lists": 100},
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

Index(
    "ix_memory_facts_embedding_hnsw",
    MemoryFact.embedding,
    postgresql_using="ivfflat",
    postgresql_with={"lists": 100},
    postgresql_ops={"embedding": "vector_cosine_ops"},
)

Index(
    "ix_sessions_summary_embedding_hnsw",
    Session.summary_embedding,
    postgresql_using="ivfflat",
    postgresql_with={"lists": 100},
    postgresql_ops={"summary_embedding": "vector_cosine_ops"},
)
