"""Long-Term Semantic Memory — cross-session context retrieval and fact extraction.

Provides two core capabilities:
1. Retrieve relevant context from a user's PAST sessions using pgvector similarity.
2. Extract and persist important facts/preferences as memory nodes for future use.
"""

from __future__ import annotations

import json
import logging
from typing import List, Optional
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .db.database import AsyncSessionLocal
from .db.models import ChatMessage, MemoryFact, Session
from .llm_client import generate_embedding

logger = logging.getLogger(__name__)


# ─── 1. Long-Term Memory Retrieval ──────────────────────────────────


async def retrieve_long_term_memory(
    user_id: UUID,
    query: str,
    current_session_id: Optional[UUID] = None,
    top_k: int = 5,
    db: Optional[AsyncSession] = None,
) -> str:
    """Retrieve relevant context from the user's past interactions.

    Searches across:
    1. **MemoryFact** table — extracted facts/preferences from older sessions.
    2. **ChatMessage** table — raw messages from OTHER sessions (not current).

    Both searches use pgvector cosine similarity on embeddings.

    Args:
        user_id: The authenticated user's ID.
        query: The current user query to match against.
        current_session_id: Exclude this session from results (avoid self-reference).
        top_k: Max results per source.
        db: Optional pre-existing async session; creates one if not given.

    Returns:
        Formatted string of relevant past context, or empty string if none.
    """
    own_session = db is None
    if own_session:
        db = AsyncSessionLocal()

    try:
        # Generate query embedding
        query_embedding = await generate_embedding(query)
        embedding_str = "[" + ",".join(str(x) for x in query_embedding) + "]"

        context_parts: list[str] = []

        # ── Search MemoryFact table ──────────────────────────────────
        fact_query = text("""
            SELECT fact_text,
                   1 - (embedding <=> CAST(:embedding AS vector)) AS similarity
            FROM memory_facts
            WHERE user_id = :user_id
            ORDER BY embedding <=> CAST(:embedding AS vector)
            LIMIT :top_k
        """)
        result = await db.execute(
            fact_query,
            {"embedding": embedding_str, "user_id": str(user_id), "top_k": top_k},
        )
        facts = result.fetchall()
        for fact_text, similarity in facts:
            if similarity > 0.3:  # relevance threshold
                context_parts.append(f"[Memory Fact | Relevance: {similarity:.2f}] {fact_text}")

        # ── Search ChatMessage table (other sessions) ────────────────
        exclude_clause = ""
        params = {
            "embedding": embedding_str,
            "user_id": str(user_id),
            "top_k": top_k,
        }
        if current_session_id:
            exclude_clause = "AND cm.session_id != :exclude_session"
            params["exclude_session"] = str(current_session_id)

        msg_query = text(f"""
            SELECT cm.content, cm.role,
                   1 - (cm.embedding <=> CAST(:embedding AS vector)) AS similarity
            FROM chat_messages cm
            JOIN sessions s ON cm.session_id = s.id
            WHERE s.user_id = :user_id
              AND cm.embedding IS NOT NULL
              {exclude_clause}
            ORDER BY cm.embedding <=> CAST(:embedding AS vector)
            LIMIT :top_k
        """)
        result = await db.execute(msg_query, params)
        messages = result.fetchall()
        for content, role, similarity in messages:
            if similarity > 0.3:
                context_parts.append(
                    f"[Past {role.capitalize()} Message | Relevance: {similarity:.2f}] {content[:500]}"
                )

        # ── Search past Session Summaries ────────────────────────────
        if current_session_id:
            summary_query = text("""
                SELECT title, summary,
                       1 - (summary_embedding <=> CAST(:embedding AS vector)) AS similarity
                FROM sessions
                WHERE user_id = :user_id
                  AND id != :exclude_session
                  AND summary_embedding IS NOT NULL
                ORDER BY summary_embedding <=> CAST(:embedding AS vector)
                LIMIT :top_k
            """)
            result = await db.execute(summary_query, params)
            summaries = result.fetchall()
            for title, summary, similarity in summaries:
                if similarity > 0.3:
                    context_parts.append(
                        f"[Past Session Summary | Title: {title} | Relevance: {similarity:.2f}]\n{summary}"
                    )

        if context_parts:
            logger.info("Retrieved %d long-term memory items for user %s.", len(context_parts), user_id)
            return "\n\n".join(context_parts)

        return ""

    except Exception as exc:
        logger.warning("Long-term memory retrieval failed: %s", exc)
        return ""
    finally:
        if own_session:
            await db.close()


# ─── 2. Save Chat Message with Embedding ────────────────────────────


async def save_chat_message(
    session_id: UUID,
    role: str,
    content: str,
    db: Optional[AsyncSession] = None,
) -> None:
    """Persist a chat message and its embedding for future memory retrieval.

    Args:
        session_id: The session this message belongs to.
        role: "user" or "assistant".
        content: Message text.
        db: Optional pre-existing async session.
    """
    own_session = db is None
    if own_session:
        db = AsyncSessionLocal()

    try:
        # Generate embedding for the message
        try:
            embedding = await generate_embedding(content)
        except Exception as exc:
            logger.warning("Failed to embed message: %s. Saving without embedding.", exc)
            embedding = None

        msg = ChatMessage(
            session_id=session_id,
            role=role,
            content=content,
            embedding=embedding,
        )
        db.add(msg)
        await db.commit()
        logger.debug("Saved %s message to session %s.", role, session_id)
    except Exception as exc:
        logger.error("Failed to save chat message: %s", exc)
        await db.rollback()
    finally:
        if own_session:
            await db.close()


# ─── 3. Fact Extraction & Persistence (Background Task) ─────────────

FACT_EXTRACTION_PROMPT = """Analyze the following conversation and extract key facts, user preferences, 
and important information that would be valuable to remember for future conversations.

Rules:
1. Extract concrete facts (e.g., "User prefers Arabic responses", "User works with financial data").
2. Extract preferences (e.g., "User wants concise answers", "User focuses on NBE financial statements").
3. Extract domain-specific knowledge references.
4. Return ONLY a JSON array of strings, each being one fact.
5. If no meaningful facts can be extracted, return an empty array: []
6. Maximum 5 facts per conversation turn.

Conversation:
{conversation}

Return ONLY the JSON array, nothing else:"""


async def extract_and_save_facts(
    user_id: UUID,
    session_id: UUID,
    conversation_text: str,
) -> None:
    """Extract important facts from a conversation and save them as memory nodes.

    Designed to be called as a FastAPI BackgroundTask so it doesn't block
    the response to the user.

    Args:
        user_id: The user who owns this conversation.
        session_id: The session the conversation came from.
        conversation_text: The conversation text to analyse.
    """
    from .llm_client import _get_http_client
    import os

    db = AsyncSessionLocal()
    try:
        # Use the LLM to extract facts
        from .orchestrator import _call_llm

        messages = [
            {"role": "system", "content": "You are a fact extraction assistant. Extract key facts and return them as a JSON array of strings."},
            {"role": "user", "content": FACT_EXTRACTION_PROMPT.format(conversation=conversation_text[:2000])},
        ]

        response = await _call_llm(messages, temperature=0.1, max_tokens=512)

        # Parse the JSON array of facts
        try:
            # Strip markdown fences if present
            cleaned = response.strip()
            if cleaned.startswith("```"):
                cleaned = cleaned.split("\n", 1)[1]
                cleaned = cleaned.rsplit("```", 1)[0]
            facts: List[str] = json.loads(cleaned.strip())
        except (json.JSONDecodeError, IndexError):
            logger.warning("Failed to parse fact extraction response: %s", response[:200])
            return

        if not isinstance(facts, list) or not facts:
            return

        # Embed and save each fact
        for fact_text in facts[:5]:  # Cap at 5 facts
            if not isinstance(fact_text, str) or len(fact_text.strip()) < 5:
                continue

            try:
                embedding = await generate_embedding(fact_text)
                fact = MemoryFact(
                    user_id=user_id,
                    fact_text=fact_text.strip(),
                    embedding=embedding,
                    source_session_id=session_id,
                )
                db.add(fact)
            except Exception as exc:
                logger.warning("Failed to embed/save fact '%s': %s", fact_text[:50], exc)

        await db.commit()
        logger.info("Extracted and saved %d facts for user %s.", len(facts), user_id)

    except Exception as exc:
        logger.error("Fact extraction failed: %s", exc)
        await db.rollback()
    finally:
        await db.close()


# ─── 4. Auto-Titling and Session Summarization ──────────────────────

async def auto_title_session(session_id: UUID, first_message: str) -> None:
    """Generate a concise title for a session based on the first query."""
    db = AsyncSessionLocal()
    try:
        from .orchestrator import _call_llm

        messages = [
            {"role": "system", "content": "You are a concise titling assistant. Generate a 3-5 word title in Arabic that reflects the core topic. Output ONLY the title."},
            {"role": "user", "content": f"Query: {first_message[:500]}"},
        ]
        title = await _call_llm(messages, temperature=0.1, max_tokens=15)
        title = title.strip().replace('"', '').replace('\n', ' ')

        if title:
            # Update DB
            await db.execute(
                text("UPDATE sessions SET title = :title WHERE id = :id"),
                {"title": title, "id": str(session_id)}
            )
            await db.commit()
            logger.info("Auto-titled session %s to '%s'", session_id, title)
    except Exception as exc:
        logger.warning("Auto-titling failed: %s", exc)
    finally:
        await db.close()


SESSION_SUMMARY_PROMPT = """Analyze the following chat session and write a concise summary.
Focus on:
1. The main topics discussed or analyzed.
2. Any key resolutions, answers, or conclusions reached.
3. Specific user preferences or constraints mentioned.

Session Transcript:
{transcript}

Return ONLY the summary text."""

async def summarize_session(session_id: UUID, user_id: UUID) -> None:
    """Summarize a session, store it in PostgreSQL (pgvector) and Neo4j."""
    db = AsyncSessionLocal()
    try:
        from .orchestrator import _call_llm
        from .tools.graph_search import _get_driver

        # Fetch session history and current title
        result = await db.execute(
            text("SELECT role, content FROM chat_messages WHERE session_id = :session_id ORDER BY created_at ASC"),
            {"session_id": str(session_id)}
        )
        messages = result.fetchall()
        
        sess_result = await db.execute(
            text("SELECT title FROM sessions WHERE id = :session_id"),
            {"session_id": str(session_id)}
        )
        session_row = sess_result.fetchone()
        title = session_row[0] if session_row else "Unknown Session"

        if not messages:
            return

        transcript = "\n".join([f"{role}: {content}" for role, content in messages])
        
        # Generate summary
        llm_messages = [
            {"role": "system", "content": "You are a session summarizer. Write a comprehensive yet concise summary of the chat."},
            {"role": "user", "content": SESSION_SUMMARY_PROMPT.format(transcript=transcript[:10000])},
        ]
        summary_text = await _call_llm(llm_messages, temperature=0.1, max_tokens=500)
        
        # Embed summary
        try:
            summary_embedding = await generate_embedding(summary_text)
            embedding_str = "[" + ",".join(str(x) for x in summary_embedding) + "]"
        except Exception as exc:
            logger.warning("Failed to embed session summary: %s", exc)
            embedding_str = None

        # Update Session in PostgreSQL
        if embedding_str:
            await db.execute(
                text("UPDATE sessions SET summary = :summary, summary_embedding = :emb::vector WHERE id = :id"),
                {"summary": summary_text, "emb": embedding_str, "id": str(session_id)}
            )
        else:
            await db.execute(
                text("UPDATE sessions SET summary = :summary WHERE id = :id"),
                {"summary": summary_text, "id": str(session_id)}
            )
        await db.commit()
        logger.info("Summarized session %s in PostgreSQL.", session_id)

        # Update Session Summary in Neo4j
        try:
            driver = _get_driver()
            with driver.session() as neo_session:
                neo_session.run(
                    """
                    MERGE (u:User {id: $user_id})
                    MERGE (s:SessionSummary {session_id: $session_id})
                    SET s.title = $title, s.summary = $summary
                    MERGE (u)-[:HAS_SESSION_SUMMARY]->(s)
                    """,
                    user_id=str(user_id),
                    session_id=str(session_id),
                    title=title,
                    summary=summary_text
                )
            logger.info("Stored SessionSummary in Neo4j for session %s.", session_id)
        except Exception as exc:
            logger.error("Failed to store SessionSummary in Neo4j: %s", exc)

    except Exception as exc:
        logger.error("Session summarization failed: %s", exc)
        await db.rollback()
    finally:
        await db.close()
