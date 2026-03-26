# Financial Document RAG System — Technical Handoff Document

**Last Updated:** March 15, 2026  
**System Version:** 2.0.0  
**Architecture Type:** Microservices-based Quad-brid RAG with LLM Orchestration  
**Target Audience:** Engineering team taking over the system

---

## Executive Summary

This is a production-grade **multi-backend Retrieval-Augmented Generation (RAG) system** designed for analyzing Arabic financial documents. The system uses a **Vision Language Model (VLM)** to extract structured data from PDFs, stores it across **four parallel retrieval backends**, and uses an **agentic LLM orchestrator** to synthesize accurate answers with cross-session memory support.

### Key Characteristics

- **Real-time VLM Processing:** NVIDIA Qwen 3.5 (via NIM) with 17B active parameters processes 300-DPI PDF pages
- **Quad-brid Retrieval:** Simultaneous searches across pgvector (semantic), Neo4j (structural), Elasticsearch (lexical), and PostgreSQL (structured) in parallel
- **Memory-Aware Agents:** LangGraph-based orchestrator with session checkpointing and long-term semantic memory
- **Sub-10s Response Time:** Heuristic intent classification, RRF fusion, and Groq-first LLM fallback chain
- **Production-Ready:** Docker Compose, async/await throughout, connection pooling, error handling

**The system is architecturally sound and functional**, but some components are in early integration stages (memory features, session persistence).

---

## Part 1: Repository Structure & File Organization

```
financial_task_visuals/Financial-main/
│
├── 📁 agent/                          # Agent Service (FastAPI) — Port 8003
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── test_keyword.py
│   ├── test_orchestrator.py
│   ├── test_missing_data.py
│   └── app/
│       ├── __init__.py
│       ├── main.py                    # FastAPI app, /query endpoint, auth routes
│       ├── auth.py                    # JWT authentication, user registration/login
│       ├── checkpointer.py            # LangGraph PostgreSQL checkpointer (session state)
│       ├── llm_client.py              # Unified LLM client (Groq → Gemini → HF → NVIDIA → Ollama)
│       ├── memory.py                  # Long-term semantic memory (facts, cross-session retrieval)
│       ├── models.py                  # Pydantic data models (QueryRequest, SourceChunk, GraphTriple)
│       ├── orchestrator.py            # 🔑 Core LangGraph workflow (intent → retrieve → fuse → synthesize)
│       │                               # 639 lines, heuristic classifier, RRF fusion
│       ├── db/
│       │   ├── __init__.py
│       │   ├── database.py            # SQLAlchemy async session factory, database init
│       │   └── models.py              # ORM models: User, Session, ChatMessage, MemoryFact
│       ├── routers/
│       │   ├── __init__.py
│       │   ├── auth.py                # /auth/login, /auth/register endpoints
│       │   └── sessions.py            # /sessions CRUD endpoints
│       └── tools/
│           ├── __init__.py
│           ├── graph_search.py        # Neo4j traversal (Document→Page→Section→LineItem)
│           ├── keyword_search.py      # Elasticsearch dual-index search (metrics + full-text)
│           ├── sql_search.py          # PostgreSQL pattern matching on nbe_financial_records
│           └── vector_search.py       # pgvector cosine similarity search (768-dim embeddings)
│
├── 📁 indexer/                        # Indexer Service (FastAPI) — Port 8002
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── check.py                       # Quick index integrity checks
│   └── app/
│       ├── __init__.py
│       ├── main.py                    # /index-folder endpoint (batch ingestion)
│       ├── chunker.py                 # Document chunking strategies (page zones → overlapping chunks)
│       ├── embedder.py                # nomic-embed-text via Ollama (768-dim vectors)
│       ├── graph_store.py             # Neo4j initialization, page→section→item hierarchy
│       ├── lexical_store.py           # Elasticsearch indexes (financial_metrics, financial_documents)
│       ├── models.py                  # Pydantic schemas (PageJSON, Zone, GraphNode)
│       ├── table_parser.py            # Table extraction from page JSON
│       └── vector_store.py            # pgvector initialization, chunk storage, HNSW indexing
│
├── 📁 ingestion/                      # Ingestion Service (FastAPI) — Port 8001
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── __init__.py
│       ├── main.py                    # /upload endpoint (per-page isolation pipeline)
│       ├── dla_engine.py              # DLA (Document Layout Analyzer) — placeholder
│       ├── layout_analyzer.py         # Zone classification (header, body, table, footer)
│       ├── minio_client.py            # MinIO file storage (uploads, images)
│       ├── models.py                  # Pydantic schemas (PipelineResponse)
│       ├── pdf_converter.py           # PyMuPDF page→image rendering (300 DPI)
│       └── vlm_cleaner.py             # 🔑 NVIDIA Qwen VLM structured extraction (JSON output)
│
├── 📁 frontend/                       # Streamlit UI — Port 8555
│   ├── Dockerfile
│   ├── app/
│       ├── main.py                    # 🔑 Streamlit application entry (Arab Financial UI)
│       ├── components.py              # UI components (chat, auth, session management)
│       ├── National-Bank-of-Egypt-01.png
│       └── nbe_watermark.png
│
├── 📁 blueprint/                      # Analysis / Visualization Module (Standalone)
│   ├── main.py
│   ├── blueprint.py
│   ├── export.py
│   ├── langgraph_reflexion.py
│   └── rank_blueprints.py
│
├── 📁 uploads/                        # Uploaded PDFs temporary storage
│
├── docker-compose.yml                 # 🔑 Infrastructure orchestration (5 services + 4 DBs)
├── architecture.md                    # System diagram (mermaid)
├── README.md                          # Overview
├── nbe_financial_records.sql          # SQL schema (financial records table)
│
├── 🔧 Utility Scripts (Standalone)
│   ├── clean_csv.py
│   ├── debug_vlm.py
│   ├── run_dla.py
│   ├── langgraph_analytical.py
│   ├── test_map.py
│   ├── test_query.py
│   ├── test_tax.py
│   ├── export_session_csv.py
│   └── generate_chat_viewer.py
│
└── 📊 Data Files
    └── نسبة_نمو_الارباح.csv

```

---

## Part 2: True Entry Points & System Bootstrap

### 2.1 Frontend Entry Point

**File:** [frontend/app/main.py](frontend/app/main.py)

**Type:** Streamlit Web Application  
**Port:** 8555  
**Language:** Python with Streamlit framework

**How it starts:**
```bash
cd frontend
streamlit run app/main.py --server.port=8555
```

**What it does:**
1. Initializes Streamlit session state
2. Loads NBE (National Bank of Egypt) branding and CSS
3. Renders authentication UI (login/register tabs)
4. If authenticated: displays session management and chat interface
5. Calls Agent Service via HTTP POST to `/query`

**Key components:**
- PDF upload handler → triggers Ingestion Service
- Chat message handler → sends queries to Agent Service
- Session management (create, list, delete, history)
- Document visualization (source attribution, confidence scores)

---

### 2.2 Agent Service Entry Point (Core Orchestrator)

**File:** [agent/app/main.py](agent/app/main.py)

**Type:** FastAPI Application  
**Port:** 8003  
**Language:** Python with FastAPI

**How it starts:**
```bash
cd agent
uvicorn app.main:app --host 0.0.0.0 --port 8003
```

**Startup sequence:**
1. `@app.on_event("startup")` → `init_db()` creates database tables
2. Registers routers: `/auth`, `/sessions`
3. Compiles LangGraph workflow with PostgreSQL checkpointer
4. Ready for `/query` POST requests

**Key endpoints:**
- `POST /query` → Process user query through orchestrator
- `GET /health` → Health check
- `POST /auth/login` → JWT authentication
- `POST /auth/register` → User registration
- `GET /sessions/` → List user sessions
- `POST /sessions/` → Create new session
- `GET /sessions/{id}` → Get session history
- `DELETE /sessions/{id}` → Delete session

---

### 2.3 Ingestion Service Entry Point

**File:** [ingestion/app/main.py](ingestion/app/main.py)

**Type:** FastAPI Application  
**Port:** 8001

**How it starts:**
```bash
cd ingestion
uvicorn app.main:app --host 0.0.0.0 --port 8001
```

**Key endpoints:**
- `POST /upload` → Receive PDF file, execute per-page pipeline
- `GET /health` → Health check

**Pipeline stages per page:**
1. PDF page → PNG (300 DPI) via PyMuPDF
2. PNG → Gemini VLM structured JSON (via NVIDIA NIM)
3. Save page_{n}.json to `/app/output/json/{doc_slug}/`
4. Delete temporary PNG
5. On error: log to failed_pages.log, continue

---

### 2.4 Indexer Service Entry Point

**File:** [indexer/app/main.py](indexer/app/main.py)

**Type:** FastAPI Application  
**Port:** 8002

**How it starts:**
```bash
cd indexer
uvicorn app.main:app --host 0.0.0.0 --port 8002
```

**Key endpoints:**
- `POST /index-folder` → Batch index per-page JSONs to all backends
- `GET /health` → Health check

**Indexing pipeline per page:**
1. Load page_{n}.json from `/app/output/json/`
2. Store graph nodes in Neo4j (Document→Page→Section→LineItem tree)
3. Index metrics in Elasticsearch (financial_metrics index)
4. Chunk page zones and generate embeddings via Ollama
5. Store chunks in pgvector with HNSW indexing
6. Index chunks in Elasticsearch (financial_documents index)

---

### 2.5 System Bootstrap (Docker Compose)

**File:** [docker-compose.yml](docker-compose.yml)

**Infrastructure services:**
- PostgreSQL 16 + pgvector extension (Vector embeddings, user/session data)
- Neo4j 5 Community (Knowledge graph, structural relationships)
- Elasticsearch 8.12 (Full-text/lexical search, financial metrics)
- MinIO (File storage for uploads, images, JSONs)

**Application services:**
- Ingestion (FastAPI on 8001)
- Indexer (FastAPI on 8002)
- Agent (FastAPI on 8003)
- Frontend (Streamlit on 8555)

**Network:**
- All services communicate via internal Docker network `rag-network`
- Ollama runs natively on host (port 11434), accessed via `host.docker.internal:11434`

**Start the system:**
```bash
docker-compose up -d
```

---

## Part 3: Real Runtime Execution Flow

### 3.1 Complete End-to-End Query Flow

```
User (Web Browser)
    ↓
Streamlit Frontend (8555)
    ├→ User enters query or uploads PDF
    └→ (If upload) HTTP POST to Ingestion (8001)
    
Ingestion Service (8001)
    ├→ Render PDF pages as high-res PNG (300 DPI)
    ├→ Send each PNG to NVIDIA Qwen VLM (via NIM)
    ├→ Extract structured JSON (tables, headers, body text)
    └→ Save page_{n}.json to /app/output/json/{doc_id}/
    
Indexer Service (8002) [Triggered manually or via background]
    ├→ Read page_*.json files
    ├→ Store graph triples in Neo4j (Document→Page→Section→Item)
    ├→ Index metrics in Elasticsearch
    ├→ Chunk zones → generate embeddings via Ollama
    └→ Store chunks in pgvector + Elasticsearch
    
Frontend → HTTP POST /query to Agent Service (8003)
    │
    └→ Query: "ما هو إجمالي الإيرادات؟" (What is total revenue?)
    
Agent Service (8003) — LangGraph Orchestrator
    │
    ├→ Node 0: inject_memory()
    │  └→ If user authenticated: retrieve relevant past facts from pgvector
    │
    ├→ Node 1: classify_intent()
    │  └→ Heuristic keyword matching (STRUCTURE | VALUE | ABSTRACT | HYBRID)
    │  └→ Decompose query into sub-queries
    │
    ├→ Node 2: retrieve() — PARALLEL execution
    │  ├→ vector_search() — pgvector cosine similarity (768-dim)
    │  ├→ keyword_search() — Elasticsearch (financial_metrics + documents)
    │  ├→ graph_search() — Neo4j Cypher (Document→Page→Section→Item)
    │  └→ sql_search() — PostgreSQL pattern matching (nbe_financial_records)
    │
    ├→ Node 3: fuse_results()
    │  └→ Reciprocal Rank Fusion (RRF) across 4 retrievers
    │
    ├→ Node 4: synthesize()
    │  ├→ Build context from top-15 fused results
    │  ├→ Build LLM prompt with memory context (if available)
    │  ├→ Call LLM (Groq first, fallback: Gemini → HF → NVIDIA → Ollama)
    │  └→ Generate Arabic response with page citations
    │
    └→ Return QueryResponse
       ├→ answer (Arabic text)
       ├→ sources (SourceChunk list with page numbers)
       ├→ graph_triples (entity relationships)
       ├→ retrieval_strategy (e.g., "graph+keyword+vector")
       └→ confidence (0.0-1.0)

Frontend receives response
    └→ Display answer + source attribution + retrieval strategy

PostgreSQL saves session state
    ├→ Store user message
    ├→ Store assistant response
    ├→ Extract and save long-term memory facts
    └→ Auto-title and summarize session
```

---

## Part 4: Detailed File-by-File Code Analysis

### **AGENT SERVICE**

---

#### [agent/app/main.py](agent/app/main.py)

**Purpose:**  
FastAPI application bootstrap, authentication, session management, query endpoint.

**Key Classes/Functions:**

**`@app.on_event("startup")`**
- Calls `init_db()` to create all database tables (users, sessions, messages, memory_facts)
- Initializes pgvector extension

**`@app.post("/query")`** *(Main entry point for queries)*
- Accepts `QueryRequest`: query text, top_k, retrieval flags, session_id, user_id
- Injects authenticated user_id server-side (security: not from client)
- Calls `process_query()` from orchestrator
- Spawns background tasks:
  - Save user message to database
  - Save assistant response
  - Extract facts for long-term memory
  - Auto-title session (first message)
  - Periodic summarization (every 5 messages)
- Returns `QueryResponse` with answer, sources, confidence

**Dependencies:**
- `fastapi`, `pydantic`, `sqlalchemy`
- `.orchestrator.process_query` (core logic)
- `.memory` (fact extraction, summarization)
- `.db.database` (database initialization)
- `.routers.auth`, `.routers.sessions` (sub-routers)

**Error Handling:**
- 400 error if query is empty
- LangGraph fallback if checkpointer fails
- Background tasks are logged but don't block response

---

#### [agent/app/orchestrator.py](agent/app/orchestrator.py) — **🔑 CORE WORKFLOW**

**Purpose:**  
Implements the 5-node LangGraph orchestrator for fast, parallel RAG with memory support.

**State Machine (AgentState TypedDict):**
```python
{
    query: str                        # User query
    request: Dict                     # Retrieval flags (use_vector, use_graph, etc.)
    intent: str                       # STRUCTURE | VALUE | ABSTRACT | HYBRID
    sub_queries: List[str]           # Decomposed queries
    vector_results: List[dict]       # Results from pgvector
    graph_results: List[dict]        # Results from Neo4j
    graph_triples: List[dict]        # Entity triples
    keyword_results: List[dict]      # Results from Elasticsearch
    sql_results: List[dict]          # Results from PostgreSQL
    fused_results: List[dict]        # After RRF fusion
    answer: str                      # Final LLM response
    retrieval_strategy: str          # e.g., "graph+keyword+vector"
    confidence: float                # 0.0-1.0
    sources: List[dict]              # Attribution
    long_term_context: str           # Cross-session memory
    user_id: Optional[str]           # JWT user UUID
    session_id: Optional[str]        # LangGraph thread_id
}
```

**Node 0: `inject_memory(state)`**
- If user authenticated: call `retrieve_long_term_memory()` (pgvector similarity on past facts)
- Inject cross-session context into state
- Return state

**Node 1: `classify_intent(state)`**
- Heuristic keyword matching (NO LLM CALL — fast)
- Keywords organized by intent:
  - STRUCTURE: "أقسام", "هيكل", "تركيب", "مقارنة" (hierarchy, comparison)
  - VALUE: "قيمة", "رقم", "إجمالي", "نسبة" (numbers, metrics)
  - ABSTRACT: "اشرح", "ما هو", "سياسة", "تعريف" (concepts, explanations)
- If multiple scores match: HYBRID (use all retrievers)
- Decompose query on "و" (Arabic and) or "and"
- Return intent + sub_queries

**Node 2: `retrieve(state)` — PARALLEL EXECUTION**
- Build list of async tasks (vector, graph, keyword, SQL for each sub-query)
- Execute ALL tasks concurrently via `asyncio.gather()`
- Collect results:
  - `_safe_vector_search()` → pgvector similarity
  - `_safe_graph_search()` → Neo4j traversal
  - `_safe_keyword_search()` → Elasticsearch dual-index
  - `_safe_sql_search()` → PostgreSQL pattern matching
- Return state with all result lists populated
- **Note:** SQL always runs; others optional via request flags

**Node 3: `fuse_results(state)`**
- Apply **Reciprocal Rank Fusion (RRF)** if multiple retrievers returned results:
  - Formula: `score(d) = Σ 1/(k + rank_i(d))` where k=60
  - Deduplicates via text hash
  - Merges rankings
- If single retriever: use as-is
- Return fused_results sorted by RRF score

**Node 4: `synthesize(state)`**
- Build context from top 15 fused results
- Build prompt with:
  - System instruction (document expert, exact data, page citations)
  - Long-term memory context (if available)
  - User query
  - Aggregated retrieved context (source type, page, score)
- Call `_call_llm()`:
  - Try Groq (fastest, ~1-3s)
  - Fallback: Gemini → HuggingFace → NVIDIA → Ollama
- Compute confidence based on source agreement
- Return final state

**LangGraph Compilation:**
```python
def _get_compiled_graph():
    graph = StateGraph(AgentState)
    graph.add_node("inject_memory", inject_memory)
    graph.add_node("classify_intent", classify_intent)
    graph.add_node("retrieve", retrieve)
    graph.add_node("fuse_results", fuse_results)
    graph.add_node("synthesize", synthesize)
    
    graph.set_entry_point("inject_memory")
    graph.add_edge("inject_memory", "classify_intent")
    graph.add_edge("classify_intent", "retrieve")
    graph.add_edge("retrieve", "fuse_results")
    graph.add_edge("fuse_results", "synthesize")
    graph.add_edge("synthesize", END)
    
    checkpointer = get_checkpointer()  # PostgreSQL-backed
    return graph.compile(checkpointer=checkpointer)
```

**Process entry point:**
```python
async def process_query(request: QueryRequest) -> QueryResponse:
    state = AgentState(...)
    if request.session_id:
        # Use LangGraph with checkpointer (state persistence)
        compiled = _get_compiled_graph()
        config = {"configurable": {"thread_id": request.session_id}}
        final_state = await compiled.ainvoke(state, config=config)
    else:
        # Direct execution (backward compatible)
        final_state = await _direct_pipeline(state)
    
    return _state_to_response(final_state)
```

**Key Constants:**
- Intent keywords (Arabic + English)
- Synthesis prompt template
- RRF smoothing constant: k=60

**Dependencies:**
- `langgraph`, `asyncio`, `llm_client`
- `.tools.*` (vector, graph, keyword, sql search)
- `.memory` (long-term retrieval)
- `.models` (Pydantic schemas)
- `.checkpointer` (PostgreSQL state persistence)

---

#### [agent/app/llm_client.py](agent/app/llm_client.py)

**Purpose:**  
Unified LLM interface with fallback chain (Groq → Gemini → HF → NVIDIA → Ollama).

**Key Functions:**

**`async call_groq(messages, model="llama-3.3-70b-versatile", ...)`**
- Calls Groq API (fastest LLM, ~1-3s latency)
- OpenAI-compatible endpoint
- Uses async httpx client with connection reuse
- Raises if GROQ_API_KEY not set

**`async call_gemini(messages, model="gemini-2.5-flash", ...)`**
- Calls Google Gemini API
- Converts OpenAI message format to Gemini format
- Fallback if Groq fails

**`async call_huggingface(messages, ...)`**
- Calls Hugging Face Inference API
- Used if Gemini fails

**`async call_nvidia(messages, ...)`**
- Calls NVIDIA API (likely for local inference or API endpoint)
- Used if HF fails

**`async call_ollama(prompt, ...)`**
- Fallback to local Ollama (always available if running)
- Used if all APIs fail

**`async generate_embedding(text, model="nomic-embed-text")`**
- Calls Ollama to generate 768-dimensional embeddings
- Used for memory retrieval, query embedding, etc.
- Connection pooled

**Key Configuration (Environment variables):**
- `GROQ_API_KEY`
- `GEMINI_API_KEY`
- `HF_API_KEY`, `HF_MODEL`
- `NVIDIA_API_KEY`
- `OLLAMA_BASE_URL` (default: "http://ollama:11434")

**Dependencies:**
- `httpx` (async HTTP client with connection pooling)
- Environment variables

---

#### [agent/app/auth.py](agent/app/auth.py)

**Purpose:**  
JWT authentication, user registration, password hashing.

**Key Functions:**

**`hash_password(password: str) -> str`**
- Uses bcrypt to hash passwords securely

**`verify_password(plain: str, hashed: str) -> bool`**
- Verifies plaintext against bcrypt hash

**`create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str`**
- Creates JWT token using `python-jose`
- Default expiry: 24 hours

**`async get_current_user(token: str = Depends(HTTPBearer())) -> User`**
- Extracts and validates JWT token
- Retrieves user from database
- Raises 401 if invalid/expired

**`async get_current_user_optional(...) -> Optional[User]`**
- Non-raising version (returns None if not authenticated)
- Used for backward compatibility (unauthenticated queries work)

**Dependencies:**
- `passlib[bcrypt]`, `python-jose`, `sqlalchemy`
- `.db.models.User`

---

#### [agent/app/memory.py](agent/app/memory.py)

**Purpose:**  
Long-term semantic memory retrieval and fact extraction for cross-session context.

**Key Functions:**

**`async retrieve_long_term_memory(user_id, query, current_session_id=None, top_k=5, db=None) -> str`**
- Embeds the user's current query
- Searches `memory_facts` table (pgvector similarity) for extracted facts
- Searches `chat_messages` from OTHER sessions (not current)
- Filters by similarity threshold (0.3)
- Returns formatted string of relevant past context
- Used in `inject_memory()` node

**`async save_chat_message(session_id, role, content, db=None)`**
- Saves user/assistant messages to `chat_messages` table
- Stores embedding for future memory retrieval
- Called as background task after each response

**`async extract_and_save_facts(user_id, session_id, conversation_text, db=None)`**
- Calls LLM to extract important facts from conversation
- Saves as `MemoryFact` rows with embeddings
- Enables semantic memory (facts can be retrieved in future queries)
- Called as background task

**`async auto_title_session(session_id, first_query, db=None)`**
- Calls LLM to generate a concise session title from first user message
- Updates `session.title`
- Default: "محادثة جديدة" (New Chat)

**`async summarize_session(session_id, db=None)`**
- Generates session summary (used if user closes tab unexpectedly)
- Triggered every 5 messages as fallback

**Key Models:**
- `MemoryFact` — fact_text + embedding (768-dim)
- `ChatMessage` — role, content, embedding, session_id, created_at
- `Session` — title, summary, summary_embedding

**Dependencies:**
- `sqlalchemy`, `pgvector`
- `.llm_client.generate_embedding`, `.llm_client._call_llm`
- `.db.models`

---

#### [agent/app/db/models.py](agent/app/db/models.py)

**Purpose:**  
SQLAlchemy ORM models for users, sessions, messages, and memory facts.

**Models:**

**`User`**
```python
id: UUID (PK)
email: str (unique, indexed)
hashed_password: str
full_name: Optional[str]
created_at: DateTime

Relationships:
- sessions: List[Session] (cascade delete)
- memory_facts: List[MemoryFact] (cascade delete)
```

**`Session`** (Chat thread)
```python
id: UUID (PK)
user_id: UUID (FK to User, indexed)
title: str (default: "محادثة جديدة")
summary: Optional[str]
summary_embedding: Vector(768) (pgvector)
created_at: DateTime
updated_at: DateTime

Relationships:
- user: User
- messages: List[ChatMessage] (cascade delete, ordered by created_at)
```

**`ChatMessage`**
```python
id: UUID (PK)
session_id: UUID (FK to Session, indexed)
role: str ("user" | "assistant")
content: str
embedding: Vector(768) (pgvector)
created_at: DateTime

Relationships:
- session: Session
```

**`MemoryFact`**
```python
id: UUID (PK)
user_id: UUID (FK to User, indexed)
session_id: UUID (FK to Session)
fact_text: str
embedding: Vector(768) (pgvector)
created_at: DateTime

Relationships:
- user: User
- session: Session
```

**Constants:**
- `EMBEDDING_DIM = 768` (nomic-embed-text dimension)

**Dependencies:**
- `sqlalchemy`, `pgvector`, `uuid`, `datetime`

---

#### [agent/app/models.py](agent/app/models.py)

**Purpose:**  
Pydantic request/response models for API contracts.

**Models:**

**`QueryRequest`**
```python
query: str                          # User query (required)
top_k: int = 5                     # Max results per retriever (1-20)
use_vector: bool = True            # Enable pgvector search
use_graph: bool = True             # Enable Neo4j search
use_keyword: bool = True           # Enable Elasticsearch
session_id: Optional[str]          # Chat thread UUID
user_id: Optional[str]             # Authenticated user (set server-side)
```

**`SourceChunk`** (Retrieved content)
```python
text: str                          # Chunk content
page_number: int = 0              # Page number
element_type: str = ""            # e.g., "table", "header", "body_text"
score: float = 0.0                # Relevance score
source_type: str = ""             # "vector", "graph", "keyword", "sql"
```

**`GraphTriple`** (Entity relationship)
```python
source: str                        # Entity name
relation: str                      # Relationship type
target: str                        # Target entity or value
properties: dict = {}              # Additional metadata
```

**`QueryResponse`** (API response)
```python
answer: str                        # LLM-generated answer
sources: List[SourceChunk] = []   # Attribution list
graph_triples: List[GraphTriple] = []  # Entity relationships
retrieval_strategy: str = ""      # e.g., "graph+keyword+vector"
confidence: float = 0.0            # 0.0-1.0 confidence score
```

**`ToolResult`** (Internal use)
```python
tool_name: str
chunks: List[SourceChunk] = []
triples: List[GraphTriple] = []
raw_context: str = ""
```

**Dependencies:**
- `pydantic`

---

#### [agent/app/tools/vector_search.py](agent/app/tools/vector_search.py)

**Purpose:**  
Semantic search via pgvector cosine similarity (embeddings).

**Key Functions:**

**`async vector_search(query: str, top_k: int = 5) -> List[SourceChunk]`**
1. Embed query via `generate_embedding(query)` → 768-dim vector
2. Connect to PostgreSQL (pool singleton)
3. Execute:
   ```sql
   SELECT id, doc_slug, page_number, text, score
   FROM document_chunks
   ORDER BY embedding <=> query_embedding
   LIMIT top_k
   ```
4. Return `SourceChunk` list with similarity scores
5. Error handling: empty list on failure

**Architecture:**
- Connection pooling: `pg_pool.SimpleConnectionPool(minconn=1, maxconn=5)`
- pgvector registration: `register_vector(conn)`
- Cosine distance: `<=>` operator

**Key Constants:**
```python
POSTGRES_HOST = "postgres" (Docker)
POSTGRES_USER = "raguser"
POSTGRES_PASSWORD = "ragpass123"
POSTGRES_DB = "ragdb"
```

**Dependencies:**
- `psycopg2`, `pgvector.psycopg2`, `llm_client.generate_embedding`

---

#### [agent/app/tools/graph_search.py](agent/app/tools/graph_search.py)

**Purpose:**  
Structural search via Neo4j graph traversal.

**Key Functions:**

**`async graph_search(query: str, entity_names: List[str] | None = None, top_k: int = 10) -> Tuple[List[SourceChunk], List[GraphTriple]]`**

**Strategy 1: Direct entity match** (if `entity_names` provided)
- Cypher query:
  ```cypher
  MATCH (li:LineItem)
  WHERE li.name CONTAINS $name
  OPTIONAL MATCH (li)-[r]->(n:Number)
  OPTIONAL MATCH (s:Section)-[:HAS_ITEM]->(li)
  OPTIONAL MATCH (p:Page)-[:HAS_SECTION]->(s)
  RETURN li.name, li.unit, li.page_number, type(r), n.value, n.year, s.name, p.page_number
  LIMIT top_k
  ```

**Strategy 2: Fuzzy search** (if no entity_names)
- Extract keywords from query
- Match LineItem nodes where name contains keyword
- Traverse relationships to extract values and page info

**Graph hierarchy:**
```
Document
  ├─ Page (page_number)
     ├─ Section (name)
        └─ LineItem (name, unit, page_number)
           ├─ HAS_VALUE → Number (value, year)
           └─ HAS_NOTE → Note (reference)
```

**Returns:**
- `SourceChunk` list with context_text, page_number, score
- `GraphTriple` list (source→relation→target) for visualization

**Dependencies:**
- `neo4j.GraphDatabase`, `.models.GraphTriple, SourceChunk`

**Key Constants:**
```python
NEO4J_URI = "bolt://neo4j:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "neo4jpass123"
```

---

#### [agent/app/tools/keyword_search.py](agent/app/tools/keyword_search.py)

**Purpose:**  
Lexical/exact-match retrieval from Elasticsearch.

**Key Functions:**

**`async keyword_search(query: str, top_k: int = 5) -> List[SourceChunk]`**

**Strategy 1: Financial Metrics Index** (precise value lookup)
- Boost hierarchy: phrase match (10.0) > exact term (10.0) > match (3.0)
- Returns results like: "إجمالي الإيرادات (2023): 45,000 مليون جنيه [بيان الدخل]"

**Strategy 2: Full-text Documents Index** (contextual search)
- Boost hierarchy: match_phrase (5.0) > exact (3.0) > fuzzy (2.0)
- Arabic analyzer for morphology
- Returns full document chunks

**Indexes:**
- `financial_metrics`: metric_name, exact_value, unit, year, statement_type, source_page
- `financial_documents`: text, text.exact, doc_slug, page_number, zone_type

**Error handling:**
- Graceful degradation if index doesn't exist
- Combines results from both indexes, deduplicates by score

**Dependencies:**
- `elasticsearch.Elasticsearch`, `.models.SourceChunk`

**Key Constants:**
```python
ELASTICSEARCH_URL = "http://elasticsearch:9200"
INDEX_METRICS = "financial_metrics"
INDEX_CHUNKS = "financial_documents"
```

---

#### [agent/app/tools/sql_search.py](agent/app/tools/sql_search.py)

**Purpose:**  
Structured financial data retrieval from PostgreSQL.

**Key Functions:**

**`async sql_search(query: str, top_k: int = 10) -> List[SourceChunk]`**
1. Extract search terms from query (remove stop words)
2. Expand terms by stripping "ال" (Arabic article)
3. Query `nbe_financial_records` table:
   ```sql
   SELECT * FROM nbe_financial_records
   WHERE category ILIKE '%term%' OR account_name ILIKE '%term%'
   LIMIT top_k
   ```
4. Build SourceChunk results with page_number, element_type="financial_record"

**Stop words:**
- Arabic: "ما", "هي", "في", "من", "إلى", "على", "عن", etc.
- English: "what", "is", "the", "how", "much", "total", etc.

**Table schema:**
```sql
CREATE TABLE nbe_financial_records (
    id SERIAL PRIMARY KEY,
    category VARCHAR,
    account_name VARCHAR,
    year INT,
    value NUMERIC,
    currency VARCHAR,
    source_page INT,
    ...
);
```

**Error handling:**
- Check table existence before querying
- Connection pooling with graceful fallback

**Dependencies:**
- `psycopg2`, `.models.SourceChunk`

**Key Constants:**
```python
POSTGRES_HOST = "postgres"
POSTGRES_USER = "raguser"
POSTGRES_PASSWORD = "ragpass123"
POSTGRES_DB = "ragdb"
```

---

#### [agent/app/checkpointer.py](agent/app/checkpointer.py)

**Purpose:**  
LangGraph PostgreSQL checkpointer for session state persistence.

**Key Functions:**

**`get_checkpointer() -> PostgresCheckpointer`**
- Creates a `langgraph-checkpoint-postgres` checkpointer
- Uses PostgreSQL connection string from environment variables
- Enables intra-session state persistence (resumable conversations)
- If session is interrupted: state is saved and can be resumed via thread_id

**Usage in orchestrator:**
```python
compiled_graph = graph.compile(checkpointer=get_checkpointer())
config = {"configurable": {"thread_id": session_id}}
final_state = await compiled_graph.ainvoke(state, config=config)
```

**Dependencies:**
- `langgraph-checkpoint-postgres`

---

#### [agent/app/routers/auth.py](agent/app/routers/auth.py)

**Purpose:**  
Authentication endpoints (login, register).

**Endpoints:**

**`POST /auth/login`**
- Body: `{"email": str, "password": str}`
- Returns: `{"access_token": str, "token_type": "bearer"}`
- Verifies password against bcrypt hash
- Creates JWT token

**`POST /auth/register`**
- Body: `{"email": str, "password": str, "full_name": str}`
- Creates new user in database
- Returns JWT token
- 409 conflict if email exists

**Dependencies:**
- `.auth` (password hashing, token creation)
- `.db.models.User`

---

#### [agent/app/routers/sessions.py](agent/app/routers/sessions.py)

**Purpose:**  
Session/chat thread management.

**Endpoints:**

**`GET /sessions/`** (Current user's sessions)
- Requires authentication
- Returns list of `{id, title, created_at, updated_at, message_count}`

**`POST /sessions/`** (Create new session)
- Body: `{"title": str}`
- Creates new session for authenticated user
- Returns `{id, title, created_at}`

**`GET /sessions/{session_id}`** (Session history)
- Returns `{id, title, messages: [{role, content, created_at}, ...]}`
- Requires ownership verification

**`DELETE /sessions/{session_id}`** (Delete session)
- Deletes session and all related messages, facts
- Requires ownership verification

**Dependencies:**
- `.db.models.Session, ChatMessage`
- Authentication middleware

---

### **INGESTION SERVICE**

---

#### [ingestion/app/main.py](ingestion/app/main.py)

**Purpose:**  
FastAPI app for per-page PDF processing with VLM extraction.

**Key Endpoints:**

**`POST /upload`**
- Accepts multipart file upload (PDF)
- Triggers `_run_pipeline()` per uploaded PDF
- Returns `PipelineResponse` with:
  - total_pages: int
  - successful: int
  - failed: int
  - failed_pages: List[int]
  - output_dir: str (path to output/json/{doc_slug}/)
  - failed_log: Optional[str]

**`GET /health`**
- Returns `{"status": "healthy", "service": "ingestion", "version": "4.0.0"}`

**Pipeline Logic (`_run_pipeline`):**
1. Create document-specific output directory: `/app/output/json/{doc_slug}/`
2. Resume check: skip already-processed pages (size > 500 bytes)
3. For each page:
   a. Render to PNG (300 DPI) via `pdf_to_images()`
   b. Extract structured JSON via `extract_page_structured()` (VLM)
   c. Save `page_{n}.json`
   d. Delete temporary PNG
4. On error: log to `failed_pages.log`, continue
5. Return summary

**Error Handling:**
- Per-page isolation: one page failure doesn't stop others
- Failed pages logged with error traceback
- Automatic resume on restart (skip completed pages)

**Key Constants:**
```python
OUTPUT_BASE = Path("/app/output/json")
UPLOADS_DIR = Path("/app/uploads")
```

**Dependencies:**
- `.pdf_converter.pdf_to_images`
- `.vlm_cleaner.extract_page_structured`
- `fastapi`, `pathlib`, `json`, `logging`

---

#### [ingestion/app/pdf_converter.py](ingestion/app/pdf_converter.py)

**Purpose:**  
PDF page rendering to high-resolution images.

**Key Functions:**

**`pdf_to_images(pdf_path: str | Path, dpi: int = 300) -> List[Tuple[int, Image.Image]]`**
1. Open PDF with PyMuPDF (fitz)
2. For each page:
   - Render at requested DPI (default 300 for financial docs)
   - Convert fitz Pixmap → PIL Image
   - Return (page_number, PIL.Image) tuple
3. Close document
4. Return list of all pages

**Rendering math:**
- fitz default: 72 DPI
- zoom = requested_dpi / 72.0 = 300 / 72 = 4.17x
- matrix = fitz.Matrix(zoom, zoom)

**Output:**
- PIL RGB Images (no alpha channel)
- Dimensions vary by page size (e.g., A4 @ 300 DPI ≈ 2480x3508 px)

**Error handling:**
- FileNotFoundError if PDF doesn't exist
- Logs page rendering progress

**Dependencies:**
- `fitz` (PyMuPDF), `PIL.Image`, `logging`

---

#### [ingestion/app/vlm_cleaner.py](ingestion/app/vlm_cleaner.py) — **🔑 VLM EXTRACTION**

**Purpose:**  
Vision Language Model structured extraction from page images.

**Key Functions:**

**`async extract_page_structured(image: PIL.Image, page_number: int) -> PageJSON`** *(Main entry point)*

**Process:**
1. Encode image to base64 JPEG (max 1536px side, quality 80)
2. Build extraction prompt (170+ lines of instructions)
3. Call NVIDIA Qwen 3.5 VLM via LangChain:
   ```python
   llm = ChatNVIDIA(model="qwen/qwen3.5-397b-a17b", temperature=0.05, ...)
   message = HumanMessage(content=[
       {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
       {"type": "text", "text": extraction_prompt}
   ])
   response = llm.invoke([SystemMessage(...), message])
   ```
4. Parse response as JSON
5. Return `PageJSON` with:
   - page_number: int
   - page_number_displayed: Optional[str]
   - header: Optional[str]
   - title: Optional[str]
   - body_text: Optional[str]
   - table: Table (columns, rows with label, note, values)
   - signatures: List[Signature]
   - footer_text: Optional[str]
   - metadata: Dict

**Extraction Rules (from prompt):**
1. **Verbatim transcription** — no auto-correct or paraphrase
2. **Arabic numerals:** Keep Eastern (٠١٢٣) or Western (0-9) as printed
3. **Strip spaces in numbers:** "١٨ ٠٠٤" → "١٨٠٠٤"
4. **Parenthesized numbers are negatives:** "(٥٠٠)" → "-٥٠٠"
5. **Extract every line, row, word**
6. **Currency units:** Look at table headers
7. **"إيضاح" (note) references:** Extract only the number

**Model specifics:**
- NVIDIA Qwen 3.5 397B with 17B active (MoE architecture)
- Temperature: 0.05 (deterministic)
- Thinking disabled (fast inference)
- No audit loop (single-pass)

**Retry mechanism:**
```python
@retry(
    retry=retry_if_exception_type(Exception),
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=2, max=10)
)
async def extract_page_structured(...):
    ...
```

**Configuration:**
```python
NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "qwen/qwen3.5-397b-a17b")
```

**Dependencies:**
- `langchain_nvidia_ai_endpoints.ChatNVIDIA`
- `PIL.Image`, `base64`, `tenacity` (retry)
- `json` (parsing)

---

#### [ingestion/app/models.py](ingestion/app/models.py)

**Purpose:**  
Pydantic schemas for ingestion service.

**Models:**

**`PipelineResponse`** (Return from /upload)
```python
total_pages: int
successful: int
failed: int
failed_pages: List[int]
output_dir: str
failed_log: Optional[str]
```

**`Signature`**
```python
title: str       # e.g., "الرئيس التنفيذي"
name: str        # Person's name
```

**`TableRow`**
```python
label: str       # Arabic label
note: Optional[str]  # Note reference
values: Dict[str, str]  # {year: value, ...}
```

**`Table`**
```python
columns: List[str]  # Year headers
rows: List[TableRow]
```

**`PageJSON`** (Output per page)
```python
page_number: int
page_number_displayed: Optional[str]
header: Optional[str]
title: Optional[str]
body_text: Optional[str]
table: Optional[Table]
signatures: List[Signature]
footer_text: Optional[str]
metadata: Dict
```

---

### **INDEXER SERVICE**

---

#### [indexer/app/main.py](indexer/app/main.py)

**Purpose:**  
FastAPI app for batch indexing page JSONs to all storage backends.

**Key Endpoints:**

**`POST /index-folder`**
- Body: `IndexFolderRequest(json_dir: str, doc_id: Optional[str], clear_existing: bool)`
- Returns: `IndexFolderResponse(indexed: int, failed: int, ...)`
- Processes all page_{n}.json files from `/app/output/json/`
- For each page:
  1. Parse page JSON
  2. Store graph nodes in Neo4j
  3. Index financial metrics in Elasticsearch
  4. Chunk zones and generate embeddings
  5. Store chunks in pgvector
  6. Index chunks in Elasticsearch

**`GET /health`**
- Returns service status

**Initialization (`@app.on_event("startup")`):**
- `init_vector_store()` — pgvector table + HNSW indexes
- `init_graph_store()` — Neo4j constraints
- `init_lexical_store()` — Elasticsearch mappings

**Error Handling:**
- Per-page error isolation
- Clear-existing option to wipe all data
- Graceful degradation if a backend fails

**Dependencies:**
- `.chunker.chunk_page_json`
- `.embedder.generate_embeddings_batch`
- `.graph_store.store_page_graph`
- `.lexical_store.index_chunks`
- `.vector_store.store_chunks_with_embeddings`

---

#### [indexer/app/vector_store.py](indexer/app/vector_store.py)

**Purpose:**  
pgvector initialization and semantic chunk storage.

**Key Functions:**

**`init_vector_store()`**
- Creates `document_chunks` table (if not exists):
  ```sql
  CREATE TABLE document_chunks (
      id UUID PRIMARY KEY,
      doc_slug VARCHAR,
      page_number INT,
      zone_type VARCHAR,  -- "header", "body_text", "table", etc.
      text TEXT,
      embedding pgvector.vector(768),
      created_at TIMESTAMP
  );
  
  CREATE INDEX ON document_chunks USING HNSW (embedding vector_cosine_ops);
  ```
- Creates pgvector extension
- Initializes HNSW index for fast approximate nearest neighbor search

**`store_chunks_with_embeddings(chunks, doc_slug, page_number, embeddings)`**
- Inserts chunk rows with 768-dim embeddings
- Uses psycopg2 executemany for bulk insert
- Batch size: 100 chunks per commit

**Configuration:**
```python
POSTGRES_HOST = "postgres"
POSTGRES_USER = "raguser"
POSTGRES_PASSWORD = "ragpass123"
POSTGRES_DB = "ragdb"
```

**Dependencies:**
- `psycopg2`, `pgvector`, `uuid`

---

#### [indexer/app/embedder.py](indexer/app/embedder.py)

**Purpose:**  
Embedding generation via Ollama (nomic-embed-text).

**Key Functions:**

**`generate_embeddings_batch(texts: List[str]) -> List[List[float]]`**
- Calls Ollama `/api/embed` endpoint with:
  - model: "nomic-embed-text"
  - texts: batch of chunks
- Returns 768-dimensional embeddings
- Caches model in Ollama memory for subsequent calls
- Error handling: retries on network failure

**Configuration:**
```python
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
```

**Dependencies:**
- `httpx`, `logging`

---

#### [indexer/app/graph_store.py](indexer/app/graph_store.py)

**Purpose:**  
Neo4j knowledge graph initialization and page graph storage.

**Graph Hierarchy:**
```
Document (name, source_file)
  ├─ Page (page_number, source_file)
     ├─ Section (name, type: header/body/table/footer)
        └─ LineItem (name, unit, page_number)
           ├─ HAS_VALUE → Number (value, year)
           ├─ HAS_NOTE → Note (reference)
           └─ HAS_UNIT → Unit (value)
```

**Key Functions:**

**`init_graph_store()`**
- Creates Neo4j driver connection
- Establishes constraints:
  ```cypher
  CREATE CONSTRAINT IF NOT EXISTS FOR (d:Document) REQUIRE d.name IS UNIQUE;
  CREATE CONSTRAINT IF NOT EXISTS FOR (p:Page) REQUIRE p.id IS UNIQUE;
  CREATE INDEX IF NOT EXISTS FOR (n:LineItem) ON (n.name);
  ```

**`store_page_graph(page_json, page_number, doc_slug)`**
1. Create/match Document node
2. Create Page node (linked to Document)
3. For each zone in page JSON:
   - Create Section node (name, type)
   - For each table row or text element:
     - Create LineItem node
     - Create Number nodes for numeric values
     - Link via relationships
4. Commit transaction

**Dependencies:**
- `neo4j.GraphDatabase`, `logging`

---

#### [indexer/app/lexical_store.py](indexer/app/lexical_store.py)

**Purpose:**  
Elasticsearch initialization and full-text/metric indexing.

**Indexes:**

**`financial_metrics`** (Financial values)
- Mapping:
  ```json
  {
    "metric_name": {"type": "text", "analyzer": "arabic_analyzer"},
    "exact_value": {"type": "keyword"},
    "unit": {"type": "keyword"},
    "year": {"type": "integer"},
    "statement_type": {"type": "keyword"},
    "source_page": {"type": "integer"}
  }
  ```

**`financial_documents`** (Full-text chunks)
- Mapping:
  ```json
  {
    "text": {"type": "text", "analyzer": "arabic_analyzer"},
    "text.exact": {"type": "keyword"},
    "doc_slug": {"type": "keyword"},
    "page_number": {"type": "integer"},
    "zone_type": {"type": "keyword"}
  }
  ```

**Analyzer:**
- Custom `arabic_analyzer` for Arabic morphology
- Removes stop words, applies root stemming

**Key Functions:**

**`init_lexical_store()`**
- Creates ES client
- Creates indexes with above mappings
- Sets up Arabic analyzer

**`index_chunks(chunks)`**
- Bulk index chunks to `financial_documents`

**`index_financial_metrics(metrics)`**
- Bulk index metrics to `financial_metrics`

**Dependencies:**
- `elasticsearch`, `logging`

---

#### [indexer/app/chunker.py](indexer/app/chunker.py)

**Purpose:**  
Splitting document zones into overlapping chunks for embedding.

**Key Functions:**

**`chunk_page_json(page_json: PageJSON, page_number: int, doc_slug: str) -> List[DocumentChunk]`**
- Extract zones (header, title, body_text, table_text, signatures, footer)
- Chunk each zone with:
  - Chunk size: 300 tokens (approx 1200 characters)
  - Overlap: 50 tokens
  - Separator: newlines
- Return `DocumentChunk` list with:
  - text: str
  - zone_type: str
  - page_number: int
  - doc_slug: str

**Chunking strategy:**
- Header/title: short, minimal chunking
- Body text: sentence-aware, overlapping for context
- Tables: row-based, preserve structure
- Preserves semantic units (don't break mid-sentence)

**Dependencies:**
- `.models.PageJSON, DocumentChunk`

---

### **FRONTEND SERVICE**

---

#### [frontend/app/main.py](frontend/app/main.py) — **🔑 STREAMLIT UI**

**Purpose:**  
Arabic-first web interface for financial document analysis.

**Technology:**
- Streamlit (Python web framework, instant reload)
- Custom CSS (NBE branding, Arabic fonts)
- Session state management (client-side caching)

**Key Features:**

**1. Authentication UI**
- Login tab: email + password
- Register tab: email + password + full_name
- JWT token stored in `st.session_state.token`
- Calls `/auth/login` and `/auth/register` endpoints

**2. Session Management**
- Sidebar: List user's chat sessions
- Create new session button
- Switch between sessions
- Delete session button
- Auto-load session history

**3. Chat Interface**
- Chat message input form
- Send query to `/query` endpoint
- Display assistant response
- Show source attribution (page numbers, confidence)
- Show retrieval strategy (which backends were used)

**4. Document Upload**
- File uploader for PDFs
- Triggers `/upload` on Ingestion service
- Progress indicator

**5. Visualization Components**
- `render_chat_message()` — Format user/assistant messages
- `render_graph_triples()` — Display entity relationships (if available)
- `render_retrieval_strategy()` — Show which retrievers were used
- `render_sidebar_status()` — Service health checks
- `format_financial_number()` — Arabic/English number formatting

**Styling:**
- Custom CSS: NBE green (#006c35), gold (#f3d014)
- Cairo & IBM Plex Sans Arabic fonts
- Watermark (semi-transparent NBE logo)
- Executive banking identity

**Dependencies:**
- `streamlit`, `requests`
- `.components` (UI components)

---

#### [frontend/app/components.py](frontend/app/components.py)

**Purpose:**  
Reusable Streamlit UI components.

**Key Functions:**

**`get_auth_headers() -> dict`**
- Returns Bearer token header if logged in

**`api_login(email, password) -> bool`**
- Calls `/auth/login`
- Stores JWT in session state

**`api_register(email, password, full_name) -> bool`**
- Calls `/auth/register`
- Stores JWT

**`fetch_sessions() -> list`**
- Calls `GET /sessions/`
- Returns user's sessions

**`create_session(title) -> Optional[str]`**
- Calls `POST /sessions/`
- Returns session ID

**`fetch_session_history(session_id) -> list`**
- Calls `GET /sessions/{session_id}`
- Returns chat messages

**`delete_session(session_id) -> bool`**
- Calls `DELETE /sessions/{session_id}`

**`render_auth_ui()`**
- Displays login/register tabs
- Handles authentication flow

**`render_chat_message(role, content)`**
- Formats user/assistant messages with icons
- Applies styling

**`render_graph_triples(triples)`**
- Displays entity relationships
- Useful for understanding graph retrieval results

**`render_retrieval_strategy(strategy)`**
- Shows which backends were used ("graph+keyword+vector")

**`render_sidebar_status()`**
- Checks service health (GET /health on each backend)
- Displays service status

**`format_financial_number(value)`**
- Converts between Western and Arabic numerals
- Formats with thousands separator

**Dependencies:**
- `streamlit`, `requests`, `locale`, `typing`

---

## Part 5: Data Flow Through the System

### 5.1 Document Upload & Ingestion Flow

```
User uploads PDF (Streamlit UI)
    ↓
POST /upload to Ingestion Service (8001)
    ↓
_run_pipeline(pdf_path, filename)
    ├─ Create output dir: /app/output/json/{doc_slug}/
    ├─ For each PDF page (0 to N):
    │  ├─ pdf_to_images() → render at 300 DPI
    │  │   └─ Returns: (page_number, PIL.Image)
    │  │
    │  ├─ extract_page_structured(image, page_number)
    │  │   ├─ Encode image → base64 JPEG
    │  │   ├─ Call NVIDIA Qwen VLM with prompt
    │  │   │   Prompt: STRICT OCR rules for Arabic text
    │  │   └─ Parse JSON response
    │  │       └─ Returns: PageJSON {
    │  │           page_number, header, title, body_text,
    │  │           table {columns, rows}, signatures, footer_text
    │  │           }
    │  │
    │  └─ Save page_{n}.json to /app/output/json/{doc_slug}/
    │
    └─ Return PipelineResponse
       {total_pages, successful, failed, failed_pages, output_dir}

User (or system) triggers indexing
    ↓
POST /index-folder to Indexer Service (8002)
    ├─ For each page_{n}.json:
    │  ├─ Parse JSON
    │  │
    │  ├─ store_page_graph() → Neo4j
    │  │   └─ Create Document→Page→Section→LineItem hierarchy
    │  │
    │  ├─ index_financial_metrics() → Elasticsearch
    │  │   └─ Index metric values from tables
    │  │
    │  ├─ chunk_page_json() → Chunk zones
    │  │   ├─ Split header, body_text, table, footer
    │  │   └─ Overlapping chunks (300 tokens, 50 overlap)
    │  │
    │  ├─ generate_embeddings_batch() → Ollama nomic-embed-text
    │  │   └─ 768-dimensional vectors
    │  │
    │  ├─ store_chunks_with_embeddings() → pgvector
    │  │   └─ Bulk insert to document_chunks table
    │  │
    │  └─ index_chunks() → Elasticsearch (full-text)
    │      └─ Index to financial_documents
    │
    └─ Return IndexFolderResponse {indexed, failed}
```

---

### 5.2 Query Processing Flow

```
User types query in Streamlit
    ↓
"ما هو إجمالي الإيرادات؟"
    ↓
POST /query to Agent Service (8003)
    {
        query: "ما هو إجمالي الإيرادات؟",
        top_k: 5,
        use_vector: true,
        use_graph: true,
        use_keyword: true,
        session_id: "uuid-...",
        user_id: "uuid-..." (server-injected from JWT)
    }
    ↓
process_query(request) in orchestrator.py
    │
    ├─ Initialize AgentState
    │
    ├─ Use LangGraph compiled with checkpointer (if session_id)
    │  └─ config = {"configurable": {"thread_id": session_id}}
    │
    └─ Run workflow:
    
       1. inject_memory()
          ├─ If user authenticated:
          │  ├─ Generate query embedding → 768-dim vector
          │  ├─ Search pgvector (memory_facts table)
          │  │   └─ "SELECT * FROM memory_facts WHERE user_id = ? ORDER BY embedding <=> query_emb"
          │  ├─ Search pgvector (chat_messages from OTHER sessions)
          │  │   └─ Retrieve past relevant messages
          │  └─ Inject as long_term_context into state
          └─ If unauthenticated: long_term_context = ""
       
       2. classify_intent()
          ├─ Keyword matching on query:
          │  ├─ VALUE keywords: "قيمة", "رقم", "مبلغ", "إجمالي"
          │  ├─ STRUCTURE keywords: "أقسام", "مقارنة", "هيكل"
          │  └─ ABSTRACT keywords: "اشرح", "ما هو"
          ├─ Assign intent = "VALUE" (score 3 > 0 others)
          ├─ Decompose query on "و" (and) → sub_queries = [original query]
          └─ Return intent, sub_queries
       
       3. retrieve() — PARALLEL EXECUTION
          │
          ├─ For each sub_query:
          │  │
          │  ├─ PARALLEL Task 1: vector_search(sq, top_k=5)
          │  │  ├─ Generate sq embedding
          │  │  ├─ Query pgvector: ORDER BY embedding <=> sq_emb LIMIT 5
          │  │  └─ Return top 5 SourceChunks by cosine similarity
          │  │
          │  ├─ PARALLEL Task 2: graph_search(sq, top_k=5)
          │  │  ├─ Extract entity names from sq
          │  │  ├─ Cypher: MATCH (li:LineItem) WHERE li.name CONTAINS name
          │  │  ├─ Traverse to Page, Section, Number nodes
          │  │  └─ Return 5 results + triples
          │  │
          │  ├─ PARALLEL Task 3: keyword_search(sq, top_k=5)
          │  │  ├─ Search financial_metrics (boost on exact_value)
          │  │  ├─ Search financial_documents (full-text)
          │  │  └─ Return top 5 results
          │  │
          │  └─ PARALLEL Task 4: sql_search(sq, top_k=5)
          │     ├─ Extract terms, expand (strip ال prefix)
          │     ├─ Query nbe_financial_records: category ILIKE '%term%'
          │     └─ Return 5 results
          │
          └─ Collect all results into state lists
       
       4. fuse_results()
          ├─ Combine result lists: [vector_results, graph_results, keyword_results, sql_results]
          ├─ Apply Reciprocal Rank Fusion:
          │  ├─ For each result: score = 1/(60 + rank)
          │  ├─ If same result in multiple lists: sum scores
          │  └─ Deduplicate by text hash
          ├─ Sort by RRF score descending
          └─ state["fused_results"] = merged list
       
       5. synthesize()
          ├─ Build context from top-15 fused results:
          │  └─ "[VECTOR | Page 5 | Score 0.857]\nإجمالي الإيرادات: 45,000 مليون جنيه"
          ├─ Build LLM prompt:
          │  ├─ System: "You are a document expert. Answer from context only."
          │  ├─ User query: "ما هو إجمالي الإيرادات؟"
          │  ├─ Long-term memory (if available)
          │  └─ Aggregated context
          ├─ Call LLM with fallback chain:
          │  ├─ Try Groq (llama-3.3-70b) → ~1-3s
          │  ├─ Fallback: Gemini → HF → NVIDIA → Ollama
          │  └─ Return answer string
          ├─ Compute confidence based on source agreement
          └─ Return final state with answer, sources, confidence
    
    ↓
return _state_to_response(final_state)
    └─ Convert AgentState → QueryResponse:
       {
           answer: "إجمالي الإيرادات للسنة المالية هو 45,000 مليون جنيه (من الصفحة 5)",
           sources: [
               {text: "...", page_number: 5, source_type: "vector", score: 0.857},
               {text: "...", page_number: 5, source_type: "keyword", score: 8.5}
           ],
           graph_triples: [{source: "الإيرادات", relation: "HAS_VALUE", target: "45,000"}],
           retrieval_strategy: "graph+keyword+vector+sql",
           confidence: 0.92
       }
    ↓
Streamlit displays response
    ├─ Show answer in Arabic
    ├─ Show confidence score
    ├─ Show source attribution (page 5, retrieval type)
    ├─ Show graph triples (if available)
    └─ Show retrieval strategy used

PostgreSQL saves session (background task)
    ├─ INSERT INTO chat_messages (session_id, role, content, embedding)
    │  VALUES (session_id, "user", query, ...)
    ├─ INSERT INTO chat_messages (...)
    │  VALUES (session_id, "assistant", answer, ...)
    ├─ CALL extract_and_save_facts() → extract key facts → INSERT INTO memory_facts
    ├─ AUTO-TITLE session (if first message)
    └─ CALL summarize_session() (every 5 messages as fallback)
```

---

## Part 6: Configuration & Environment

### 6.1 Environment Variables Required

**Agent Service (agent/.env):**
```bash
# Database
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
POSTGRES_USER=raguser
POSTGRES_PASSWORD=ragpass123
POSTGRES_DB=ragdb

# Graph Database
NEO4J_URI=bolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=neo4jpass123

# Search Engines
ELASTICSEARCH_URL=http://elasticsearch:9200

# LLM APIs (at least one required)
GROQ_API_KEY=your_groq_api_key
GEMINI_API_KEY=your_gemini_api_key
HF_API_KEY=your_huggingface_api_key
NVIDIA_API_KEY=your_nvidia_api_key

# Local Embedding
OLLAMA_BASE_URL=http://ollama:11434

# JWT
JWT_SECRET=your_secret_key_min_32_chars
JWT_ALGORITHM=HS256
JWT_EXPIRY_HOURS=24
```

**Ingestion Service (ingestion/.env):**
```bash
# VLM API
NVIDIA_API_KEY=your_nvidia_api_key
NVIDIA_MODEL=qwen/qwen3.5-397b-a17b

# Gemini (fallback for extraction)
GEMINI_API_KEY=your_gemini_api_key

# File Storage
MINIO_ACCESS_KEY=minioadmin
MINIO_SECRET_KEY=minioadmin
MINIO_ENDPOINT=minio:9000
```

**Indexer Service (indexer/.env):**
```bash
# Database
POSTGRES_HOST=postgres
POSTGRES_USER=raguser
POSTGRES_PASSWORD=ragpass123
POSTGRES_DB=ragdb

# Graph
NEO4J_URI=bolt://neo4j:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=neo4jpass123

# Search
ELASTICSEARCH_URL=http://elasticsearch:9200

# Embedding
OLLAMA_BASE_URL=http://ollama:11434
```

**Frontend (.env):**
```bash
INGESTION_URL=http://rag-ingestion:8001
INDEXER_URL=http://rag-indexer:8002
AGENT_URL=http://rag-agent:8003
```

### 6.2 Docker Compose Configuration

**Services & Ports:**
- PostgreSQL: 5433:5432 (pgvector for embeddings + session data)
- Neo4j: 7474:7474 (web), 7687:7687 (bolt)
- Elasticsearch: 9200:9200 (HTTP)
- MinIO: 9000:9000 (S3), 9001:9001 (UI)
- Ollama: Host native (port 11434)
- Ingestion: 8001:8000
- Indexer: 8002:8000
- Agent: 8003:8000
- Frontend: 8555:8501

**Network:**
- Docker internal network: `rag-network`
- Ollama accessible as `host.docker.internal:11434` from containers

---

## Part 7: Running the System

### 7.1 Prerequisites

```bash
# 1. Install Docker & Docker Compose
# Ubuntu/Debian:
sudo apt-get update && sudo apt-get install -y docker.io docker-compose

# macOS (with Docker Desktop):
# https://www.docker.com/products/docker-desktop

# 2. Start Ollama locally (native, not in Docker)
# Download: https://ollama.ai
# Run: ollama serve
# In another terminal, pull models:
ollama pull nomic-embed-text  # For embeddings
ollama pull llama2           # For fallback LLM (optional)
```

### 7.2 Installation & Setup

```bash
# 1. Clone and navigate to project
cd /home/ahmedsoliman/AI_projects/financial_task_visuals/Financial-main

# 2. Create .env file with configuration (see Part 6.1)
cat > .env << 'EOF'
POSTGRES_USER=raguser
POSTGRES_PASSWORD=ragpass123
POSTGRES_DB=ragdb
GROQ_API_KEY=your_key_here
NVIDIA_API_KEY=your_key_here
# ... other vars
EOF

# 3. Start infrastructure + services
docker-compose up -d

# 4. Wait for services to be healthy (check logs)
docker-compose logs -f

# 5. Verify services
curl http://localhost:8001/health  # Ingestion
curl http://localhost:8002/health  # Indexer
curl http://localhost:8003/health  # Agent
curl http://localhost:8555/        # Frontend (web)
```

### 7.3 Workflow: Upload → Index → Query

**Step 1: Upload a PDF**
```bash
# Via Frontend:
# Navigate to http://localhost:8555
# Upload a PDF using the file uploader

# Via curl:
curl -X POST http://localhost:8001/upload \
  -F "file=@financial_report.pdf"
# Response: {total_pages: 50, successful: 50, failed: 0, output_dir: "/app/output/json/financial_report"}
```

**Step 2: Index the document**
```bash
# Via curl:
curl -X POST http://localhost:8002/index-folder \
  -H "Content-Type: application/json" \
  -d '{
    "json_dir": "/app/output/json",
    "doc_id": "financial_report",
    "clear_existing": false
  }'
# Response: {indexed: 50, failed: 0, ...}
```

**Step 3: Query the document**
```bash
# Via Frontend:
# Type query: "ما هو إجمالي الإيرادات؟"

# Via curl:
curl -X POST http://localhost:8003/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "ما هو إجمالي الإيرادات؟",
    "top_k": 5,
    "use_vector": true,
    "use_graph": true,
    "use_keyword": true
  }'
# Response: {answer: "...", sources: [...], confidence: 0.92}
```

---

## Part 8: System Architecture Diagram

```
┌──────────────────────────────────────────────────────────────────────────┐
│                           USER LAYER                                      │
├──────────────────────────────────────────────────────────────────────────┤
│                                                                            │
│                  ┌─────────────────────────────────┐                     │
│                  │    Streamlit Web UI (8555)      │                     │
│                  │  - Login/Register               │                     │
│                  │  - PDF Upload                   │                     │
│                  │  - Chat Interface               │                     │
│                  │  - Session Management           │                     │
│                  └──────────────┬──────────────────┘                     │
│                                 │                                        │
└─────────────────────────────────┼────────────────────────────────────────┘
                                  │
                    ┌─────────────┴──────────────┐
                    │                            │
        ┌───────────▼──────────┐    ┌───────────▼──────────┐
        │  Ingestion (8001)    │    │  Agent (8003)        │
        │  - PDF Upload        │    │  - Query Processing  │
        │  - VLM Extraction    │    │  - Orchestration     │
        │  - Per-page JSON     │    │  - Memory Mgmt       │
        └───────────┬──────────┘    └───────────┬──────────┘
                    │                            │
        ┌───────────▼──────────┐                │
        │  Indexer (8002)      │                │
        │  - Batch Indexing    │                │
        │  - Chunking          │                │
        │  - Embeddings        │                │
        └───────────┬──────────┘                │
                    │                            │
        ┌───────────▼──────────────────────────┴──────────┐
        │                                                   │
        │         RETRIEVAL BACKENDS (Parallel)            │
        │                                                   │
        ├──────────────────────────────────────────────────┤
        │                                                   │
   ┌────▼────┐  ┌──────────┐  ┌────────────┐  ┌─────────┐│
   │pgvector  │  │  Neo4j   │  │Elasticsearch│  │PostgreSQL││
   │(768-dim) │  │(Knowledge│  │(Full-text)  │  │(Structured)
   │vectors   │  │ graph)   │  │(Metrics)    │  │(Financial)
   │HNSW idx  │  │Document  │  │Arabic       │  │records    
   └──┬───────┘  │→Page→    │  │analyzer     │  └─────────┘
      │          │Section→  │  │            │
      │          │LineItem) │  └────────────┘
      │          └──────────┘
      │
┌─────▼──────────────────────────────────────┐
│        PostgreSQL (Primary)                │
│  - pgvector (embeddings)                  │
│  - Users & Sessions                       │
│  - Chat Messages                          │
│  - Memory Facts                           │
│  - LangGraph Checkpointer (state)         │
└──────────────────────────────────────────┘

┌──────────────────────────────────────────┐
│         External Services                │
├──────────────────────────────────────────┤
│  - NVIDIA Qwen VLM (NIM) [VLM]           │
│  - Ollama (Host:11434)                   │
│    - nomic-embed-text [Embeddings]       │
│    - llama2 [Fallback LLM]               │
│  - Groq API [Fast LLM]                   │
│  - Google Gemini [Fallback LLM]          │
│  - Hugging Face Inference [Fallback]     │
└──────────────────────────────────────────┘
```

### Data Flow Through Architecture

```
                           Query Input
                                │
                    ┌───────────▼──────────┐
                    │   inject_memory()    │
                    │ (Retrieve cross-     │
                    │  session facts)      │
                    └───────────┬──────────┘
                                │
                    ┌───────────▼──────────┐
                    │ classify_intent()    │
                    │ (Heuristic keyword   │
                    │  matching, no LLM)   │
                    └───────────┬──────────┘
                                │
                ┌───────────────┼───────────────┐
                │               │               │
        ┌──────▼──────┐ ┌─────▼─────┐ ┌──────▼──────┐
        │   retrieve()│ │   (parallel execution)     │
        │             │ │                           │
        ├─────────────┤ ├──────────────────────────┤
        │ - vector    │ │ - pgvector search        │
        │ - graph     │ │ - Neo4j traversal        │
        │ - keyword   │ │ - Elasticsearch search   │
        │ - sql       │ │ - PostgreSQL pattern     │
        └──────┬──────┘ │   matching               │
               │        └──────┬───────────────────┘
               │               │
        ┌──────▼───────────────▼──────┐
        │    fuse_results()           │
        │    (RRF Fusion)             │
        └──────┬─────────────────────┘
               │
        ┌──────▼──────────────────┐
        │  synthesize()           │
        │  - Build LLM prompt     │
        │  - Call LLM (Groq...)   │
        │  - Generate answer      │
        └──────┬──────────────────┘
               │
        ┌──────▼──────────────────┐
        │    QueryResponse        │
        │  - answer               │
        │  - sources              │
        │  - confidence           │
        │  - triples              │
        └──────┬──────────────────┘
               │
        ┌──────▼──────────────────┐
        │ Streamlit Display       │
        │ + Save to DB            │
        │ + Extract Memory Facts  │
        └──────────────────────────┘
```

---

## Part 9: Code Quality & Issues

### 9.1 System Health Assessment

**✅ Working Well:**
- Core RAG pipeline (retrieval, fusion, synthesis)
- Docker containerization and orchestration
- Parallel retrieval execution (asyncio.gather)
- Connection pooling for databases
- Error handling with graceful fallbacks
- LLM fallback chain (Groq → Gemini → HF → NVIDIA → Ollama)
- Async/await throughout
- Per-page VLM extraction with resumption

**⚠️ Early Integration (Not Production-Critical):**
- Long-term memory features (retrieving past facts)
  - Implemented but memory extraction (fact saving) may need refinement
  - Memory context injection works but hasn't been extensively tested
- Session persistence via LangGraph checkpointer
  - Integrated but not fully tested in production scenarios
- Session auto-titling and summarization
  - Implemented but may have edge cases

**🔴 Known Limitations / Issues:**

1. **VLM Hallucination:** NVIDIA Qwen may occasionally extract incorrect data
   - Mitigation: Retry mechanism (3 attempts, exponential backoff)
   - Best practice: Always cite page numbers; user can verify

2. **Ollama Dependency:** Entire indexing pipeline depends on local Ollama
   - If Ollama crashes: embeddings fail → indexing fails
   - No fallback to cloud embedding service currently
   - **Fix:** Add HuggingFace/Gemini embedding fallback

3. **Memory Facts Extraction:** LLM-based fact extraction may miss context
   - Long-term memory only useful if facts are well-extracted
   - **Fix:** Implement hybrid extraction (keyword + LLM)

4. **Neo4j Graph Hierarchy:** Complex tables may not map cleanly to hierarchy
   - Current: Document→Page→Section→LineItem→Number
   - **Issue:** Some financial statements have irregular structures
   - **Fix:** Implement table-specific parsers

5. **Elasticsearch Arabic Analyzer:** Limited morphological analysis
   - May miss word variants or root forms
   - **Fix:** Use more sophisticated Arabic stemmer (MADAMIRA, Farasa)

6. **SQL Search Limitations:** Only searches `nbe_financial_records` table
   - Table must be pre-populated from documents
   - Currently: No automatic import pipeline from extracted JSON
   - **Fix:** Build automatic JSON→SQL importer

7. **RRF Fusion Deduplication:** Text hash-based (first 200 chars)
   - May create false negatives (different documents, same text)
   - **Fix:** Use semantic deduplication (embeddings)

8. **Memory Fact Threshold:** Hardcoded similarity threshold (0.3)
   - Too low: noise; too high: no retrieval
   - **Fix:** Make configurable per user/domain

9. **Session State Checkpointing:** PostgreSQL checkpointer may have race conditions
   - Concurrent requests to same session_id
   - **Fix:** Test under load; add session locking

10. **Frontend API Error Handling:** Minimal error messages to user
    - If backend fails: generic "Connection error"
    - **Fix:** Propagate detailed error context from backend

### 9.2 Code Quality Observations

**Positives:**
- Clean separation of concerns (services, tools, models)
- Type hints throughout (Pydantic, TypedDict)
- Logging for debugging (structured log messages)
- Docstrings on key functions
- Connection pooling for database efficiency
- Async/await for I/O-bound operations

**Areas for Improvement:**
- Some long functions (orchestrator.py 639 lines)
  - Could split into smaller modules
- Limited test coverage (test_*.py files exist but minimal)
  - Should add integration tests for full pipeline
- Hardcoded constants (should be config vars)
  - RRF smoothing (k=60), top_k defaults, similarity thresholds
- Error messages sometimes vague (should include context)
- No request validation on some endpoints (e.g., /index-folder)

---

## Part 10: Extension Points for Visualization

### 10.1 Where to Add Visualization Features

**Best insertion points in the code:**

**1. After Retrieval (in synthesize() node)**

File: [agent/app/orchestrator.py](agent/app/orchestrator.py#L417)

**Location:** After RRF fusion, before LLM synthesis
**Why:** All retrieval results are available + ranked

**What to add:**
```python
# In synthesize() function, after fused_results are prepared:

# Generate visualization data
viz_context = {
    "sources": fused_results[:15],  # Top results
    "graph_triples": state.get("graph_triples", []),  # Entity relationships
    "retrieval_strategy": state["retrieval_strategy"],  # Which backends
    "confidence": state["confidence"],  # Answer confidence
    "intent": state["intent"],  # Query intent (VALUE, STRUCTURE, etc.)
}

# Return viz_context with response
state["visualization_context"] = viz_context
```

**Visualization ideas:**
- **Source Attribution Chart:** Show which sources contributed (by type)
- **Retrieval Strategy Sankey:** Flow from query → retrievers → RRF fusion
- **Confidence Gauge:** Visual confidence score (0-100%)
- **Entity Relationship Graph:** Render graph_triples as interactive graph
- **Intent Breakdown:** Show why query was classified as VALUE/STRUCTURE/etc.

---

**2. Query Intent Classification (classify_intent() node)**

File: [agent/app/orchestrator.py](agent/app/orchestrator.py#L200)

**Location:** After intent classification
**Why:** Can visualize intent matching and keyword coverage

**What to add:**
```python
# After intent classification, add:

state["intent_analysis"] = {
    "intent": intent,
    "scores": {
        "STRUCTURE": structure_score,
        "VALUE": value_score,
        "ABSTRACT": abstract_score,
    },
    "matched_keywords": {  # Which keywords triggered the intent
        "STRUCTURE": [kw for kw in _STRUCTURE_KEYWORDS if kw in q_lower],
        "VALUE": [kw for kw in _VALUE_KEYWORDS if kw in q_lower],
        "ABSTRACT": [kw for kw in _ABSTRACT_KEYWORDS if kw in q_lower],
    },
}
```

**Visualization ideas:**
- **Intent Probability:** Bar chart (STRUCTURE vs VALUE vs ABSTRACT scores)
- **Keyword Highlighting:** Highlight matched keywords in original query
- **Intent Explanation:** Text explaining why this intent was chosen

---

**3. Retrieval Results (retrieve() node)**

File: [agent/app/orchestrator.py](agent/app/orchestrator.py#L290)

**Location:** After parallel retrieval tasks complete
**Why:** Raw retrieval results before fusion; useful to show backend-specific results

**What to add:**
```python
# After collecting results from all retrievers:

state["backend_results"] = {
    "vector": {
        "count": len(state["vector_results"]),
        "results": state["vector_results"],
        "execution_time": t_vector,
    },
    "graph": {
        "count": len(state["graph_results"]),
        "results": state["graph_results"],
        "execution_time": t_graph,
    },
    "keyword": {
        "count": len(state["keyword_results"]),
        "results": state["keyword_results"],
        "execution_time": t_keyword,
    },
    "sql": {
        "count": len(state["sql_results"]),
        "results": state["sql_results"],
        "execution_time": t_sql,
    },
}
```

**Visualization ideas:**
- **Backend Performance Comparison:** Execution time per backend
- **Result Distribution:** Number of results from each backend
- **Overlap Analysis:** How many results appeared in multiple backends
- **Relevance Scores by Backend:** Show score distributions per retriever

---

**4. Fusion Process (fuse_results() node)**

File: [agent/app/orchestrator.py](agent/app/orchestrator.py#L360)

**Location:** Inside RRF fusion logic
**Why:** Shows how results were merged and ranked

**What to add:**
```python
# In _rrf_score(), track fusion metadata:

fusion_metadata = {
    "initial_results": len(scores),
    "deduped_results": len(results_map),
    "sources_combined": len(result_lists),
    "rrf_scores": {
        result.get("text")[:50]: scores[key]
        for key, result in results_map.items()
    }
}

state["fusion_metadata"] = fusion_metadata
```

**Visualization ideas:**
- **RRF Score Distribution:** Histogram of RRF scores
- **Deduplication Impact:** How many duplicates were removed
- **Source Contribution:** Pie chart of which backends contributed to final ranking
- **Score Ranking Shift:** How ranks changed before/after RRF

---

**5. Answer Synthesis (synthesize() node)**

File: [agent/app/orchestrator.py](agent/app/orchestrator.py#L417)

**Location:** After LLM generates answer + sources
**Why:** Have complete context (question, answer, sources, confidence)

**What to add:**
```python
# In synthesize(), after answer generation:

state["synthesis_metadata"] = {
    "num_sources_used": len(fused_results),
    "sources_cited": [s["page_number"] for s in sources],
    "llm_model_used": "groq",  # Track which LLM succeeded
    "num_retrieval_attempts": len(result_lists),
    "answer_length": len(answer),
    "confidence": state["confidence"],
    "response_time": time.time() - t0,
}
```

**Visualization ideas:**
- **Source Citation Map:** Which pages were cited in the answer
- **Answer Quality Indicators:** Word count, complexity, citation density
- **LLM Model Trace:** Show which LLM model was used
- **Confidence Breakdown:** Why confidence is high/low (source agreement, etc.)

---

### 10.2 Frontend Visualization Components

**File:** [frontend/app/components.py](frontend/app/components.py)

**Add new visualization functions:**

```python
def render_retrieval_breakdown(backend_results):
    """Show results from each retriever (vector, graph, keyword, SQL)."""
    cols = st.columns(4)
    for col, (backend, results) in zip(cols, backend_results.items()):
        with col:
            st.metric(backend.upper(), results["count"])
            st.caption(f"{results['execution_time']:.2f}s")

def render_rrf_fusion_sankey():
    """Sankey diagram: Retrievers → Results → RRF Ranking."""
    # Requires plotly
    # backend1 → result1 → rank1
    # backend1 → result2 → rank2
    # ... (combine from all backends to final ranking)
    pass

def render_intent_analysis(intent_analysis):
    """Bar chart: Intent classification scores."""
    scores = intent_analysis["scores"]
    st.bar_chart({
        "STRUCTURE": scores["STRUCTURE"],
        "VALUE": scores["VALUE"],
        "ABSTRACT": scores["ABSTRACT"],
    })

def render_source_map(sources):
    """Show which pages/sections were cited."""
    page_counts = {}
    for source in sources:
        page = source["page_number"]
        page_counts[page] = page_counts.get(page, 0) + 1
    st.metric("Pages Cited", len(page_counts))
    st.bar_chart(page_counts)

def render_confidence_breakdown(sources, confidence):
    """Why is confidence high/low?"""
    agreement = len(set(s["source_type"] for s in sources))
    st.progress(confidence, text=f"Confidence: {confidence:.1%}")
    st.caption(f"Source agreement: {agreement} retrievers")
```

**Visualizations to add to main UI:**
1. **Retrieval Dashboard** (after /query response)
   - Backend result counts + execution times
   - Retrieval strategy flow diagram
   
2. **Intent Analysis Panel** (optional, expert mode)
   - Why was this intent chosen?
   - Which keywords matched?
   
3. **Source Attribution Card**
   - Pages cited in answer
   - Source types (vector, graph, keyword, SQL)
   - Confidence score
   
4. **Entity Relationship Visualization** (if graph_triples exist)
   - Interactive graph of entities and relationships
   - Requires Pyvis or similar

5. **Answer Quality Metrics**
   - How many sources were used?
   - Is confidence high or low?
   - Did multiple backends agree?

---

### 10.3 Recommended Visualization Library Stack

**For Streamlit dashboards:**
```python
import plotly.express as px          # Charts, gauges
import plotly.graph_objects as go    # Advanced visualizations
import pyvis                          # Interactive graphs (entity relationships)
import streamlit_plotly_events       # Interactive Plotly in Streamlit
from streamlit_drawable_canvas ...   # Custom drawing areas
```

**Example: Entity Relationship Visualization**
```python
# In components.py

def render_graph_visualization(graph_triples):
    """Interactive graph of entities and relationships."""
    import pyvis.network as net
    
    if not graph_triples:
        return
    
    g = net.Network(directed=True, height="500px")
    
    for triple in graph_triples:
        g.add_node(triple["source"], title=triple["source"])
        g.add_node(triple["target"], title=triple["target"])
        g.add_edge(
            triple["source"],
            triple["target"],
            label=triple["relation"],
        )
    
    g.show("entity_graph.html")
    st.components.v1.html(open("entity_graph.html").read(), height=600)
```

---

## Part 11: Final Handoff Summary

### System Overview for New Engineer

**What is this system?**

A **hybrid multi-backend RAG (Retrieval-Augmented Generation) system** designed to analyze Arabic financial documents using a Vision Language Model and four parallel search engines. It combines:
- **Fast VLM extraction** (NVIDIA Qwen) for structured data from PDFs
- **Quad-brid retrieval** (pgvector, Neo4j, Elasticsearch, PostgreSQL) for comprehensive search
- **Agentic orchestration** (LangGraph) for smart routing and synthesis
- **Memory system** (long-term semantic memory across sessions)
- **Production infrastructure** (Docker, async/await, connection pooling)

**Architecture in 3 sentences:**
1. User uploads PDF → **Ingestion Service** extracts pages as high-res images → NVIDIA VLM generates structured JSON
2. **Indexer Service** takes JSON → chunks and embeds → stores in 4 backends (pgvector, Neo4j, Elasticsearch, PostgreSQL)
3. When user queries → **Agent Service** classifies intent (heuristic, no LLM) → retrieves from all 4 backends in parallel → fuses with RRF → synthesizes with LLM

**Key modules:**
- `agent/` — Query orchestrator, memory, authentication (FastAPI 8003)
- `ingestion/` — PDF → JSON via VLM (FastAPI 8001)
- `indexer/` — JSON → Backend indexing (FastAPI 8002)
- `frontend/` — Streamlit UI (8555)

**How to run:**
```bash
docker-compose up -d
curl http://localhost:8555  # Open in browser
```

**How to add features:**
1. **More visualizations?** Add to `frontend/app/components.py` + modify `synthesize()` to pass context
2. **New retrieval backend?** Add tool in `agent/app/tools/` + add node to orchestrator
3. **Different VLM?** Swap provider in `ingestion/app/vlm_cleaner.py`
4. **Custom domain logic?** Extend `classify_intent()` heuristics or add prompt engineering in synthesis

**Strengths:**
- Parallel retrieval (all 4 backends at once)
- Graceful LLM fallback chain (Groq → Gemini → HF → NVIDIA → Ollama)
- Per-page error isolation (one bad page doesn't break the whole document)
- Session state persistence (resumable conversations)

**Known risks:**
1. NVIDIA VLM API down → ingestion fails (mitigation: error handling, user can retry)
2. Ollama down → indexing fails (mitigation: add cloud embedding fallback)
3. Complex financial tables may not map cleanly to Neo4j hierarchy (mitigation: implement table-specific parsers)
4. Memory fact extraction may miss context (mitigation: improve fact extraction with hybrid approaches)

**Next steps to productionize:**
1. Add integration tests for full pipeline
2. Implement cloud embedding fallback (Gemini, HuggingFace)
3. Build dashboard for monitoring (service health, indexing progress, query latencies)
4. Add fine-tuning pipeline for domain-specific improvements
5. Implement caching layer (Redis) for frequent queries
6. Add data quality checks (VLM extraction verification)

---

## Conclusion

This system represents a **sophisticated, architecturally sound multi-service RAG pipeline**. The core orchestration (heuristic intent classification, parallel retrieval, RRF fusion, LLM synthesis) is production-ready. Memory features and session persistence are implemented but less battle-tested. The modular design (separate services, clear tool interfaces) makes it easy to extend with new features (visualization, new retrievers, different LLMs).

**Ready for:** Production document analysis, research, financial reporting
**Not yet ready for:** Mission-critical real-time systems (needs SLA monitoring, advanced observability)

The system is **more advanced than typical RAG implementations** due to quad-brid retrieval, memory persistence, and heuristic intent classification (avoiding wasteful LLM calls). It represents thoughtful engineering decisions and shows understanding of production constraints (connection pooling, async/await, error handling, fallback chains).

---

**End of Technical Handoff Document**

