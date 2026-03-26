"""Agent Service — FastAPI application.

Exposes a /query endpoint that receives user queries,
routes them through the agentic orchestrator, and returns
synthesised Arabic responses with source attribution.

Includes JWT authentication, session management, and long-term
memory extraction.
"""

from __future__ import annotations

import logging
from typing import Optional

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .auth import get_current_user_optional
from .db.database import init_db
from .db.models import User, Session
from .memory import extract_and_save_facts, save_chat_message, auto_title_session, summarize_session
from .models import QueryRequest, QueryResponse
from .orchestrator import process_query
from .routers import auth as auth_router
from .routers import sessions as sessions_router

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Agentic Orchestrator Service",
    description="Hybrid RAG agent with authentication, session management, and long-term memory.",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Reset OpenAPI Schema for Clean Metadata ─────────────────────────
# Forces Pydantic to rebuild type definitions and resolve ForwardRefs
app.openapi_schema = None

# ─── Register Routers ───────────────────────────────────────────────

app.include_router(auth_router.router)
app.include_router(sessions_router.router)


# ─── Lifecycle Events ───────────────────────────────────────────────


@app.on_event("startup")
async def startup():
    """Initialise database tables and pgvector extension on startup."""
    await init_db()
    logger.info("Database initialised — all tables ready.")


# ─── Health Check ────────────────────────────────────────────────────


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy", "service": "agent", "version": "2.0.0"}


# ─── Query Endpoint (backward-compatible + auth-aware) ───────────────


@app.post("/query", response_model=QueryResponse)
async def query(
    request: QueryRequest,
    background_tasks: BackgroundTasks,
    current_user: Optional[User] = Depends(get_current_user_optional),
):
    """Process a user query through the agentic RAG pipeline.

    The agent will:
    1. (If authenticated) Retrieve relevant long-term memory context.
    2. Analyse the query to determine intent and retrieval strategy.
    3. Route to appropriate tools (vector, graph, keyword, SQL).
    4. Synthesise a final Arabic response with source citations.
    5. (If authenticated) Save messages and extract facts in background.

    Authentication is optional for backward compatibility — unauthenticated
    requests work exactly as before, just without memory features.
    """
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="Query cannot be empty.")

    # Inject user_id from JWT if authenticated (server-side, not from client)
    if current_user:
        request.user_id = str(current_user.id)

    try:
        response = await process_query(request)
        logger.info(
            "Query processed — strategy: %s, sources: %d",
            response.retrieval_strategy,
            len(response.sources),
        )

        # ── Background: Save messages + extract facts ────────────
        if current_user and request.session_id:
            from uuid import UUID

            session_uuid = UUID(request.session_id)
            user_uuid = current_user.id

            # Save user message
            background_tasks.add_task(
                save_chat_message, session_uuid, "user", request.query,
            )
            # Save assistant response
            background_tasks.add_task(
                save_chat_message, session_uuid, "assistant", response.answer,
            )
            # Extract and save facts for long-term memory
            conversation_text = f"User: {request.query}\nAssistant: {response.answer}"
            background_tasks.add_task(
                extract_and_save_facts, user_uuid, session_uuid, conversation_text,
            )

            # Auto-title and Summarization logic
            from .db.database import AsyncSessionLocal
            from sqlalchemy import select
            from sqlalchemy.orm import selectinload
            
            async def _handle_titles_and_summaries():
                db = AsyncSessionLocal()
                try:
                    result = await db.execute(
                        select(Session).options(selectinload(Session.messages)).where(Session.id == session_uuid)
                    )
                    session = result.scalar_one_or_none()
                    if session:
                        # Auto-title on first human message if still default
                        if session.title in ["New Chat", "محادثة جديدة"]:
                            await auto_title_session(session_uuid, request.query)
                        
                        # Trigger session summarization every 5 messages as a fallback
                        # so data is never lost if user closes tab
                        msg_count = len(session.messages) if session.messages else 0
                        # We just added 2 messages (user+assistant), so +2
                        if (msg_count + 2) % 10 == 0:  # 10 DB messages = 5 turns
                            await summarize_session(session_uuid, user_uuid)
                finally:
                    await db.close()
            
            background_tasks.add_task(_handle_titles_and_summaries)

        return response

    except Exception as exc:
        logger.exception("Query processing failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
