"""Agentic Orchestrator — optimized for speed, with memory integration.

Implements the Tri-brid retrieval architecture:
  1. Long-Term Memory Injection → cross-session context from pgvector
  2. Intent Classification → fast heuristic (no LLM call)
  3. Parallel Routing → Neo4j / Elasticsearch / pgvector / SQL concurrently
  4. RRF Fusion → Reciprocal Rank Fusion when multiple retrievers called
  5. Synthesis → Final answer with page citations, confidence, and memory context

Compiled as a LangGraph StateGraph with a PostgreSQL-backed checkpointer
for short-term (intra-session) state persistence.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, TypedDict
from uuid import UUID

from langgraph.graph import END, StateGraph

from .llm_client import call_gemini, call_groq, call_huggingface, call_nvidia, call_ollama
from .models import GraphTriple, QueryRequest, QueryResponse, SourceChunk
from .tools.graph_search import graph_search
from .tools.keyword_search import keyword_search
from .tools.sql_search import sql_search
from .tools.vector_search import vector_search
from .graph.nodes import (
    intent_detector_node,
    data_extractor_node,
    chart_generator_node,
    response_builder_node,
)

logger = logging.getLogger(__name__)


# ─── State Schema ────────────────────────────────────────────────────


class AgentState(TypedDict, total=False):
    """State flowing through the LangGraph workflow."""

    query: str
    request: Dict[str, Any]
    intent: str  # STRUCTURE | VALUE | ABSTRACT | HYBRID
    sub_queries: List[str]
    vector_results: List[dict]
    graph_results: List[dict]
    graph_triples: List[dict]
    keyword_results: List[dict]
    sql_results: List[dict]
    fused_results: List[dict]
    answer: str
    retrieval_strategy: str
    confidence: float
    sources: List[dict]
    # ── Memory fields ──
    long_term_context: str       # Injected cross-session context
    user_id: Optional[str]       # Authenticated user UUID
    session_id: Optional[str]    # Current session/thread UUID
    # ── Visualization fields ──
    needs_visualization: bool    # Set by intent_detector_node
    data_points: List[dict]      # Extracted numeric values for charting
    chart_spec: Optional[Dict[str, Any]]   # Chart specification
    chart_object: Optional[str]  # Plotly JSON string
    final_response: Dict[str, Any]         # Final structured response


# ─── Fast Intent Classification (heuristic — no LLM call) ───────────

# Keywords for each intent category
_STRUCTURE_KEYWORDS = {
    "أقسام", "مكونات", "هيكل", "تركيب", "أجزاء", "فروع", "تصنيف",
    "هرمي", "تنظيم", "قسم", "فرع", "بنية", "structure", "hierarchy",
    "sections", "components", "layout", "categories", "breakdown",
    "compare", "comparison", "مقارنة", "قارن",
}

_VALUE_KEYWORDS = {
    "قيمة", "رقم", "مبلغ", "إجمالي", "اجمالي", "صافي", "كم", "عدد",
    "نسبة", "معدل", "سعر", "تكلفة", "ربح", "خسارة", "إيراد", "ايراد",
    "مصروف", "أصول", "اصول", "التزامات", "حقوق", "رأس", "دخل",
    "value", "total", "amount", "number", "price", "cost", "revenue",
    "profit", "loss", "assets", "liabilities", "equity", "income",
    "ratio", "rate", "percentage", "how much", "net",
}

_ABSTRACT_KEYWORDS = {
    "اشرح", "وضح", "ما هو", "ما هي", "لماذا", "كيف", "سياسة",
    "مفهوم", "تعريف", "هدف", "غرض", "explain", "describe", "what is",
    "why", "how", "policy", "concept", "definition", "purpose", "goal",
    "summarize", "summary", "لخص", "ملخص",
}


def _classify_intent_heuristic(query: str) -> tuple[str, list[str]]:
    """Classify query intent using fast keyword matching.

    Returns:
        Tuple of (intent, sub_queries).
    """
    q_lower = query.lower().strip()

    structure_score = sum(1 for kw in _STRUCTURE_KEYWORDS if kw in q_lower)
    value_score = sum(1 for kw in _VALUE_KEYWORDS if kw in q_lower)
    abstract_score = sum(1 for kw in _ABSTRACT_KEYWORDS if kw in q_lower)

    # If multiple categories have high scores, it's HYBRID
    scores = [
        ("STRUCTURE", structure_score),
        ("VALUE", value_score),
        ("ABSTRACT", abstract_score),
    ]
    scores.sort(key=lambda x: x[1], reverse=True)

    if scores[0][1] == 0:
        intent = "HYBRID"  # No keyword match → use all retrievers
    elif scores[0][1] > 0 and scores[1][1] > 0:
        intent = "HYBRID"  # Multiple categories matched
    else:
        intent = scores[0][0]

    # Simple sub-query decomposition: split on "و" (Arabic "and") or "and"
    sub_queries = re.split(r'\bو\b|\band\b', query)
    sub_queries = [sq.strip() for sq in sub_queries if sq.strip()]
    if not sub_queries:
        sub_queries = [query]

    return intent, sub_queries


SYNTHESIS_PROMPT = """
You are a financial assistant that answers questions about bank financial statements in Arabic.

**CRITICAL RULES:**
1. **Answer ONLY from the retrieved context.** Do not use outside knowledge.
2. **Numbers are Sacred:** NEVER modify, round, or recalculate numbers. Use them exactly as found.
3. **Always cite the Page Number found in the metadata.**
4. **If data is not found, say so explicitly — NEVER fabricate information.**
5. **Respond in the same language as the user's query** (Arabic or English).
6. **Adapt your response format** — use bullet points, tables, or narrative as appropriate.
7. **Be concise.** Do not add unnecessary preamble.

⚠️ OUTPUT FORMAT CONSTRAINT (NON-NEGOTIABLE):
You MUST output ONLY natural language text and Markdown tables.
You are STRICTLY FORBIDDEN from outputting JSON blocks, Python dictionaries,
code blocks, or any chart specification whatsoever.
Do NOT attempt to design, specify, or describe a chart structure.
The dedicated chart-generation pipeline handles all visualizations automatically
based on your Markdown tables — your job is ONLY to provide the data in text form.

{long_term_memory_section}
User Request: {query}

Retrieved Contexts:
{aggregated_context}

---
**RESPONSE FORMAT GUIDELINES (when data involves multiple categories / time periods):**
Present financial data in a clear Markdown table so the chart pipeline can read it:

| الفئة | 2023 | 2024 |
|-------|------|------|
| إيرادات القروض | 605181 | 948965 |
| إيرادات الرسوم | 18724  | 28464  |

- Do NOT add units inside number cells.
- Label all rows and columns clearly.
- Always note the page number(s) where the data was found.
"""




# ─── LLM Helper ──────────────────────────────────────────────────────


async def _call_llm(
    messages: list,
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> str:
    """Call Groq first (fastest), then Gemini, then HuggingFace, then NVIDIA, then Ollama."""
    for caller, name in [
        (lambda m, t, mt: call_groq(m, temperature=t, max_tokens=mt), "Groq"),
        (lambda m, t, mt: call_gemini(m, temperature=t, max_tokens=mt), "Gemini"),
        (lambda m, t, mt: call_huggingface(m, temperature=t, max_tokens=mt), "HuggingFace"),
        (lambda m, t, mt: call_nvidia(m, temperature=t, max_tokens=mt), "NVIDIA"),
    ]:
        try:
            return await caller(messages, temperature, max_tokens)
        except Exception as exc:
            logger.warning("%s failed: %s — trying next.", name, exc)

    # Ollama fallback
    prompt = "\n".join(m.get("content", "") for m in messages)
    return await call_ollama(prompt, temperature=temperature, max_tokens=max_tokens)


# ─── Node 0: Inject Long-Term Memory ────────────────────────────────


async def inject_memory(state: AgentState) -> AgentState:
    """Retrieve cross-session memory context before processing the query.

    If the user is authenticated and has past interactions, fetches
    semantically relevant facts and messages from previous sessions.
    """
    user_id = state.get("user_id")
    session_id = state.get("session_id")
    query = state["query"]

    if not user_id:
        state["long_term_context"] = ""
        return state

    try:
        from .memory import retrieve_long_term_memory

        context = await retrieve_long_term_memory(
            user_id=UUID(user_id),
            query=query,
            current_session_id=UUID(session_id) if session_id else None,
            top_k=5,
        )
        state["long_term_context"] = context
        if context:
            logger.info("Injected %d chars of long-term memory context.", len(context))
    except Exception as exc:
        logger.warning("Memory injection failed: %s", exc)
        state["long_term_context"] = ""

    return state


# ─── Node 1: Intent Classification (fast heuristic) ─────────────────


async def classify_intent(state: AgentState) -> AgentState:
    """Classify query intent using fast keyword heuristic (no LLM call)."""
    t0 = time.time()
    query = state["query"]

    intent, sub_queries = _classify_intent_heuristic(query)
    state["intent"] = intent
    state["sub_queries"] = sub_queries

    logger.info(
        "Intent: %s, Sub-queries: %s (%.1fms)",
        state["intent"],
        state["sub_queries"],
        (time.time() - t0) * 1000,
    )
    return state


# ─── Node 2: Retrieve (parallel) ────────────────────────────────────


async def _safe_graph_search(sq: str, top_k: int) -> tuple[list, list]:
    """Graph search with error handling."""
    try:
        chunks, triples = await graph_search(sq, top_k=top_k)
        return (
            [{"text": c.text, "page_number": c.page_number,
              "score": c.score, "source_type": "graph"} for c in chunks],
            [{"source": t.source, "relation": t.relation,
              "target": t.target, "properties": t.properties} for t in triples],
        )
    except Exception as exc:
        logger.warning("Graph search failed for '%s': %s", sq, exc)
        return [], []


async def _safe_keyword_search(sq: str, top_k: int) -> list:
    """Keyword search with error handling."""
    try:
        kw_results = await keyword_search(sq, top_k=top_k)
        return [{"text": c.text, "page_number": c.page_number,
                 "score": c.score, "source_type": "keyword"} for c in kw_results]
    except Exception as exc:
        logger.warning("Keyword search failed for '%s': %s", sq, exc)
        return []


async def _safe_vector_search(sq: str, top_k: int) -> list:
    """Vector search with error handling."""
    try:
        vec_results = await vector_search(sq, top_k=top_k)
        return [{"text": c.text, "page_number": c.page_number,
                 "score": c.score, "source_type": "vector"} for c in vec_results]
    except Exception as exc:
        logger.warning("Vector search failed for '%s': %s", sq, exc)
        return []


async def _safe_sql_search(sq: str, top_k: int) -> list:
    """SQL search with error handling."""
    try:
        sql_results = await sql_search(sq, top_k=top_k)
        return [{"text": c.text, "page_number": c.page_number,
                 "score": c.score, "source_type": "sql"} for c in sql_results]
    except Exception as exc:
        logger.warning("SQL search failed for '%s': %s", sq, exc)
        return []


async def retrieve(state: AgentState) -> AgentState:
    """Route to appropriate retrievers — all run in PARALLEL."""
    t0 = time.time()
    sub_queries = state["sub_queries"]
    request = state.get("request", {})
    top_k = request.get("top_k", 5)

    state["vector_results"] = []
    state["graph_results"] = []
    state["graph_triples"] = []
    state["keyword_results"] = []
    state["sql_results"] = []

    strategies_used = set()

    use_graph = request.get("use_graph", True)
    use_keyword = request.get("use_keyword", True)
    use_vector = request.get("use_vector", True)

    # Build all retrieval tasks for ALL sub-queries at once
    tasks = []
    task_labels = []

    for sq in sub_queries:
        if use_graph:
            tasks.append(_safe_graph_search(sq, top_k))
            task_labels.append("graph")
        if use_keyword:
            tasks.append(_safe_keyword_search(sq, top_k))
            task_labels.append("keyword")
        if use_vector:
            tasks.append(_safe_vector_search(sq, top_k))
            task_labels.append("vector")
        # SQL always runs
        tasks.append(_safe_sql_search(sq, top_k))
        task_labels.append("sql")

    # Run ALL retrieval tasks concurrently
    results = await asyncio.gather(*tasks)

    # Collect results
    for label, result in zip(task_labels, results):
        if label == "graph":
            chunks, triples = result
            if chunks:
                state["graph_results"].extend(chunks)
                strategies_used.add("graph")
            if triples:
                state["graph_triples"].extend(triples)
        elif label == "keyword":
            if result:
                state["keyword_results"].extend(result)
                strategies_used.add("keyword")
        elif label == "vector":
            if result:
                state["vector_results"].extend(result)
                strategies_used.add("vector")
        elif label == "sql":
            if result:
                state["sql_results"].extend(result)
                strategies_used.add("sql")

    state["retrieval_strategy"] = "+".join(sorted(strategies_used)) or "none"
    logger.info(
        "Retrieval strategy: %s (%.1fs)",
        state["retrieval_strategy"],
        time.time() - t0,
    )
    return state


# ─── Node 3: RRF Fusion ─────────────────────────────────────────────


def _rrf_score(results_lists: List[List[dict]], k: int = 60) -> List[dict]:
    """Reciprocal Rank Fusion across multiple result lists.

    score(d) = Σ 1/(k + rank_i(d))

    Args:
        results_lists: List of result lists, each sorted by score descending.
        k: Smoothing constant (default 60).

    Returns:
        Fused list of results sorted by RRF score descending.
    """
    scores: Dict[str, float] = {}
    results_map: Dict[str, dict] = {}

    for result_list in results_lists:
        for rank, result in enumerate(result_list):
            # Use text hash as key for deduplication
            key = hash(result.get("text", "")[:200])
            rrf = 1.0 / (k + rank + 1)

            if key in scores:
                scores[key] += rrf
            else:
                scores[key] = rrf
                results_map[key] = result

    # Sort by RRF score
    sorted_keys = sorted(scores.keys(), key=lambda x: scores[x], reverse=True)

    fused = []
    for key in sorted_keys:
        result = results_map[key].copy()
        result["rrf_score"] = scores[key]
        fused.append(result)

    return fused


async def fuse_results(state: AgentState) -> AgentState:
    """Apply RRF fusion when multiple retrievers returned results."""
    result_lists = []

    if state.get("graph_results"):
        result_lists.append(state["graph_results"])
    if state.get("keyword_results"):
        result_lists.append(state["keyword_results"])
    if state.get("vector_results"):
        result_lists.append(state["vector_results"])
    if state.get("sql_results"):
        result_lists.append(state["sql_results"])

    if len(result_lists) > 1:
        # Multiple retriever results → fuse with RRF
        state["fused_results"] = _rrf_score(result_lists)
        logger.info("RRF fusion: %d results from %d sources.",
                     len(state["fused_results"]), len(result_lists))
    elif len(result_lists) == 1:
        # Single retriever → use as-is
        state["fused_results"] = result_lists[0]
    else:
        state["fused_results"] = []

    return state


# ─── Node 4: Synthesize ─────────────────────────────────────────────


async def synthesize(state: AgentState) -> AgentState:
    """Generate final answer with page citations and long-term memory context."""
    t0 = time.time()
    query = state["query"]
    fused = state.get("fused_results", [])
    long_term_context = state.get("long_term_context", "")

    if not fused:
        state["answer"] = "لم يتم العثور على بيانات مطابقة في المستندات المتاحة."
        state["confidence"] = 0.0
        state["sources"] = []
        return state

    # Build context from top results (limit to 15 to ensure sufficient recall for competing metrics)
    context_parts = []
    sources = []
    for i, result in enumerate(fused[:15]):
        page = result.get("page_number", 0)
        source_type = result.get("source_type", "unknown")
        text = result.get("text", "")
        score = result.get("rrf_score", result.get("score", 0.0))

        context_parts.append(
            f"[{source_type.upper()} | Page {page} | Score {score:.3f}]\n{text}"
        )
        sources.append(result)

    aggregated_context = "\n\n---\n\n".join(context_parts)

    # Build the long-term memory section for the prompt
    if long_term_context:
        memory_section = (
            "Context from the user's past sessions:\n"
            f"{long_term_context}\n"
            "Use this historical knowledge to inform your current answer if it is relevant to the topic.\n\n"
        )
    else:
        memory_section = ""

    prompt = SYNTHESIS_PROMPT.format(
        query=query,
        aggregated_context=aggregated_context,
        long_term_memory_section=memory_section,
    )

    messages = [
        {
            "role": "system",
            "content": (
                "You are a financial document analysis expert. "
                "Answer accurately with exact data and page citations. "
                "Respond in the same language as the user query. "
                "Be concise. "
                "When presenting financial data with multiple categories and time periods, "
                "use clear Markdown tables with years as columns and categories as rows:\n"
                "| Category | 2023 | 2024 |\n"
                "|----------|------|------|\n"
                "| Loan Revenue | 605181 | 948965 |\n\n"
                "The frontend automatically renders charts — do NOT say charts cannot be displayed. "
                "Do NOT add units inside number cells. "
                "Label all values clearly."
            ),
        },
        {"role": "user", "content": prompt},
    ]

    try:
        answer = await _call_llm(messages, temperature=0.1, max_tokens=1024)
        state["answer"] = answer
    except Exception as exc:
        logger.error("Synthesis failed: %s", exc)
        state["answer"] = f"حدث خطأ أثناء توليد الإجابة: {exc}"

    # Compute confidence based on agreement between sources
    graph_vals = {r.get("text", "")[:50] for r in state.get("graph_results", [])}
    kw_vals = {r.get("text", "")[:50] for r in state.get("keyword_results", [])}
    agreement = len(graph_vals & kw_vals)

    if agreement > 0:
        state["confidence"] = min(0.95, 0.6 + agreement * 0.1)
    elif len(fused) > 3:
        state["confidence"] = 0.7
    else:
        state["confidence"] = 0.5

    state["sources"] = sources
    logger.info("Synthesis completed in %.1fs", time.time() - t0)
    return state


# ─── Workflow Assembly (LangGraph with Checkpointer) ─────────────────


def _build_graph():
    """Build the LangGraph StateGraph with all nodes and edges.

    Returns:
        An uncompiled StateGraph ready to be compiled with a checkpointer.
    """
    graph = StateGraph(AgentState)

    # ── Core RAG nodes ──────────────────────────────────────────────────
    graph.add_node("inject_memory", inject_memory)
    graph.add_node("classify_intent", classify_intent)
    graph.add_node("retrieve", retrieve)
    graph.add_node("fuse_results", fuse_results)
    graph.add_node("synthesize", synthesize)

    # ── Visualization nodes ──────────────────────────────────────────────
    graph.add_node("intent_detector", intent_detector_node)
    graph.add_node("data_extractor", data_extractor_node)
    graph.add_node("chart_generator", chart_generator_node)
    graph.add_node("response_builder", response_builder_node)

    # ── RAG pipeline edges ───────────────────────────────────────────────
    graph.set_entry_point("inject_memory")
    graph.add_edge("inject_memory", "classify_intent")
    graph.add_edge("classify_intent", "retrieve")
    graph.add_edge("retrieve", "fuse_results")
    graph.add_edge("fuse_results", "synthesize")

    # ── Visualization branch (replaces synthesize → END) ─────────────────
    graph.add_edge("synthesize", "intent_detector")

    graph.add_conditional_edges(
        "intent_detector",
        lambda s: "visualize" if s.get("needs_visualization") else "no_visual",
        {
            "visualize": "data_extractor",
            "no_visual": "response_builder",
        },
    )

    graph.add_edge("data_extractor", "chart_generator")
    graph.add_edge("chart_generator", "response_builder")
    graph.add_edge("response_builder", END)

    return graph


# Cache the compiled graph to avoid rebuilding on every request
_compiled_graph = None


def _get_compiled_graph():
    """Compile the LangGraph with the PostgreSQL checkpointer (memoised)."""
    global _compiled_graph
    if _compiled_graph is not None:
        return _compiled_graph

    from .checkpointer import get_checkpointer

    graph = _build_graph()
    checkpointer = get_checkpointer()
    _compiled_graph = graph.compile(checkpointer=checkpointer)
    logger.info("LangGraph compiled with checkpointer: %s", type(checkpointer).__name__)
    return _compiled_graph


async def process_query(request: QueryRequest) -> QueryResponse:
    """Full agentic pipeline: Memory → Classify → Retrieve → Fuse → Synthesize.

    Optimized: heuristic intent (0ms), parallel retrieval, Groq-first LLM.
    When user_id and session_id are provided, enables:
    - Long-term memory injection (cross-session context).
    - LangGraph checkpointer (intra-session state persistence).
    """
    t_start = time.time()

    # Initialize state
    state: AgentState = {
        "query": request.query,
        "request": {
            "top_k": request.top_k,
            "use_vector": request.use_vector,
            "use_graph": request.use_graph,
            "use_keyword": request.use_keyword,
        },
        "intent": "HYBRID",
        "sub_queries": [request.query],
        "vector_results": [],
        "graph_results": [],
        "graph_triples": [],
        "keyword_results": [],
        "sql_results": [],
        "fused_results": [],
        "answer": "",
        "retrieval_strategy": "",
        "confidence": 0.0,
        "sources": [],
        "long_term_context": "",
        "user_id": request.user_id,
        "session_id": request.session_id,
    }

    # ── Use LangGraph with checkpointer if session_id is provided ────
    if request.session_id:
        try:
            compiled = _get_compiled_graph()
            config = {"configurable": {"thread_id": request.session_id}}
            final_state = await compiled.ainvoke(state, config=config)
        except Exception as exc:
            logger.warning("LangGraph invocation failed: %s. Falling back to direct execution.", exc)
            final_state = await _direct_pipeline(state)
    else:
        # No session — run directly without checkpointer for backward compat
        final_state = await _direct_pipeline(state)

    total_time = time.time() - t_start
    logger.info("=== TOTAL QUERY TIME: %.1fs ===", total_time)

    return _state_to_response(final_state)


async def _direct_pipeline(state: AgentState) -> AgentState:
    """Execute the pipeline directly without LangGraph (backward compat)."""
    state = await inject_memory(state)
    state = await classify_intent(state)
    state = await retrieve(state)
    state = await fuse_results(state)
    state = await synthesize(state)
    # ── Visualization branch (mirrors the LangGraph conditional edge) ────
    state = intent_detector_node(state)
    if state.get("needs_visualization"):
        state = await data_extractor_node(state)   # async — LLM second call
        state = chart_generator_node(state)
    state = response_builder_node(state)
    return state


def _state_to_response(state: AgentState) -> QueryResponse:
    """Convert the final AgentState to a QueryResponse."""
    source_chunks = [
        SourceChunk(
            text=s.get("text", ""),
            page_number=s.get("page_number", 0),
            element_type=s.get("element_type", ""),
            score=s.get("rrf_score", s.get("score", 0.0)),
            source_type=s.get("source_type", ""),
        )
        for s in state.get("sources", [])
    ]

    graph_triples = [
        GraphTriple(
            source=t.get("source", ""),
            relation=t.get("relation", ""),
            target=t.get("target", ""),
            properties=t.get("properties", {}),
        )
        for t in state.get("graph_triples", [])
    ]

    # Pull answer and chart_data from the response_builder's final_response
    final_response: Dict[str, Any] = state.get("final_response", {})
    answer = final_response.get("answer", state.get("answer", ""))
    chart_data = final_response.get("chart_data")  # Plotly JSON string or None

    return QueryResponse(
        answer=answer,
        sources=source_chunks,
        graph_triples=graph_triples,
        retrieval_strategy=state.get("retrieval_strategy", ""),
        confidence=state.get("confidence", 0.0),
        chart_data=chart_data,
    )
