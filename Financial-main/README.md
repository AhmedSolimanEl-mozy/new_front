# General-Purpose Hybrid document RAG System

A comprehensive, generalized retrieval-augmented generation (RAG) system built for analysing complex documents and statements. The system extracts structured data from PDF reports using vision language models, stores it across four parallel retrieval backends, and exposes a chat interface powered by an ultra-fast agentic LLM orchestrator.

The architecture has evolved into a highly generalized solution capable of interpreting unstructured VLM outputs as well as structured database representations, making it highly versatile.

## What This System Does

1. Takes any PDF document or financial statement as input.
2. Renders each page as a high-resolution image.
3. Sends each image to a vision language model (NVIDIA Qwen 3.5 via NIM) for structured data extraction — bypassing traditional and highly error-prone OCR.
4. Stores the extracted data in four complementary backends for retrieval (Vector, Graph, Lexical, SQL).
5. Accepts natural language queries, classifies intent using blazing fast heuristics, retrieves simultaneously from the Quad-brid backends, and returns synthesized answers with exact figures, cross-session memory, and page citations in under 10 seconds.


## System Architecture

```mermaid
graph TD
    %% Styling
    classDef user fill:#2b3a55,stroke:#fff,stroke-width:2px,color:#fff
    classDef service fill:#1e88e5,stroke:#fff,stroke-width:2px,color:#fff
    classDef db fill:#00c853,stroke:#fff,stroke-width:2px,color:#fff
    classDef external fill:#ff9800,stroke:#fff,stroke-width:2px,color:#fff
    
    %% Users and Inputs
    U((User)):::user
    PDF[Uploaded Document]:::external

    %% Services
    subgraph "Dockerized Microservices"
        UI[Streamlit Frontend\n:8555]:::service
        ING[Ingestion Service\nFastAPI :8001]:::service
        IDX[Indexer Service\nFastAPI :8002]:::service
        AGT[Agent Service + Auth\nFastAPI :8003]:::service
    end

    %% Storage and Databases
    subgraph "Quad-brid Storage Layer"
        PG[(PostgreSQL + pgvector\nVector Store & Memory)]:::db
        SQL[(PostgreSQL\nStructured Data)]:::db
        ES[(Elasticsearch\nLexical Store)]:::db
        NEO[(Neo4j\nGraph Store)]:::db
        VOL[Shared Volume\noutput/json/]:::db
    end

    %% External APIs
    VLM[NVIDIA Qwen 3.5 VLM]:::external
    LLM[Groq / Gemini / HF / Local]:::external

    %% Flow 0: Authentication
    U -->|Login / Register| UI
    UI <-->|Issues/Validates JWT| AGT
    AGT <-->|Stores Users & Sessions| PG

    %% Flow 1: Ingestion
    U -->|Uploads PDF/Image| UI
    UI -->|Triggers| ING
    ING -->|Extracts pages to images| PDF
    ING <-->|Sends Image, gets JSON| VLM
    ING -->|Saves Per-Page JSON| VOL

    %% Flow 2: Indexing
    UI -->|Triggers| IDX
    IDX -->|Reads JSON files| VOL
    IDX -->|Embeds & Stores Chunks| PG
    IDX -->|Stores Keyword Docs| ES
    IDX -->|Stores Graph Triples| NEO
    IDX -->|Stores Structured SQL| SQL

    %% Flow 3: Query & Retrieval
    U -->|Asks Question| UI
    UI -->|Sends Query| AGT
    
    subgraph "Agent Orchestrator (LangGraph workflow)"
        MEM{1. Long-Term Memory Injection}
        INTENT{2. Fast Heuristic Intent Classifier}
        RET_VEC[3. Vector Retrieval]
        RET_LEX[3. Lexical Retrieval]
        RET_GRA[3. Graph Retrieval]
        RET_SQL[3. SQL Structured Retrieval]
        RRF[4. Reciprocal Rank Fusion]
        SYN[5. Synthesis Generation]
    end

    AGT --> MEM
    MEM <-->|Fetch Cross-Session Context| PG
    MEM --> INTENT
    
    %% Parallel Retrieval Flow
    INTENT -.->|Parallel Execution| RET_VEC
    INTENT -.->|Parallel Execution| RET_LEX
    INTENT -.->|Parallel Execution| RET_GRA
    INTENT -.->|Parallel Execution| RET_SQL

    RET_VEC <-->|Similarity Search| PG
    RET_LEX <-->|Exact/Fuzzy Match| ES
    RET_GRA <-->|Cypher Query| NEO
    RET_SQL <-->|SQL Pattern Match| SQL

    RET_VEC --> RRF
    RET_LEX --> RRF
    RET_GRA --> RRF
    RET_SQL --> RRF

    RRF --> SYN
    SYN <-->|Generate Answer via LLM Chain| LLM
    SYN -->|Final Response| UI
```

Four application services and four data backends, all orchestrated through Docker Compose.


## Quad-Brid Data Sources

The system maintains four parallel data sources to maximize retrieval accuracy across all types of complex queries:

1. **Vector Store (pgvector)**: 768-dimensional embeddings via Ollama `nomic-embed-text` for semantic, conceptual cosine search.
2. **Lexical Store (Elasticsearch)**: Arabic-analysed text chunks, perfect for exact phrase, keyword, and numeric value lookups.
3. **Graph Store (Neo4j)**: Hierarchical tree representations mapping document → page → section → line item, excellent for extracting structural relationships.
4. **Structured SQL (PostgreSQL)**: Classical relational tables mapped to tabular aspects of the documents, bridging unstructured VLM extraction with strict structured analysis.


## Project Structure

```text
nbeocr/
  .env                            Environment variables (API keys, DB creds)
  docker-compose.yml              Service orchestration (8 containers)
  migrate_sqlite_to_pg.py         Script to load unstructured data to PostgreSQL

  ingestion/                      PDF-to-JSON extraction service
    app/
      main.py                     FastAPI
      pdf_converter.py            PyMuPDF page rendering
      vlm_cleaner.py              NVIDIA Qwen 3.5 VLM structured extraction

  indexer/                        Multi-backend indexing service
    app/
      main.py                     FastAPI
      chunker.py                  TABLE rows to sentences, BODY to chunks
      embedder.py                 Ollama nomic-embed-text
      vector_store.py             pgvector upsert with index
      graph_store.py              Neo4j hierarchical tree builder
      lexical_store.py            Elasticsearch Arabic-analysed indexes

  agent/                          Query orchestration service (LangGraph)
    app/
      main.py                     FastAPI
      orchestrator.py             5-node parallel pipeline
      llm_client.py               Multi-LLM fallback chain
      tools/                      Parallel Search Tools (vector, keyword, graph, sql)

  frontend/                       Streamlit web interface
    app/
      main.py                     Chat, upload, settings
      components.py               Chat bubbles, graph visualisation, clean sidebar

  output/json/                    Per-page JSON files (shared between services)
```


## Services Overview

### 1. Ingestion Service (port 8001)

Converts uploaded PDF documents into structured per-page JSON files. Concurrency optimizations scale the extraction process dramatically.

- Renders each PDF page at 300 DPI using PyMuPDF.
- Processes images via Vision Language Models (optimized for NVIDIA Qwen 3.5) with minimal compression and resolution adjustments to speed up processing.
- Outputs clean JSON with page number, header, title, body text, table data, signatures, footer text, and meta context.

### 2. Indexer Service (port 8002)

Reads per-page JSON files and funnels content across the four retrieval backends simultaneously.

- **Chunking**: Specialized table parsing converts rows to context-aware sentences. Body text overlaps for semantic consistency.
- **pgvector**: Dense representations of textual/tabular chunks.
- **Neo4j**: Maps hierarchy and item-to-value relationships recursively.
- **Elasticsearch**: Custom tokenisation, stemming, and exact-match metric indexing.

### 3. Agent Service (port 8003)

The brain of the system, implementing an optimized pipeline heavily powered by LangGraph. Built to respond in `~5-10 seconds`.

1. **Long-Term Memory Injection**: Reads user UUID history via pgvector to inform the context based on multi-session histories.
2. **Intent Classifier (Heuristic)**: Runs a rapid keyword/regex heuristic analysis, instantly decomposing and classifying sub-queries instead of waiting for a slow LLM sequence.
3. **Parallel Multi-Retrieval**: Routes the query across Vector, Keyword, Graph, and SQL concurrently. Connection pooling ensures zero latency startup.
4. **RRF Fusion**: Merges all returned documents natively via Reciprocal Rank Fusion, gracefully sorting distinct document shapes.
5. **Synthesiser**: Passes fused, dense context alongside the intent instruction to an LLM Fallback Chain via streaming.

**LLM Fallback Chain Sequence**: Groq (Fastest) -> Gemini -> HuggingFace -> NVIDIA -> Ollama (Local)

### 4. Frontend (port 8555)

A clean frontend utilizing Streamlit, optimized for Arabic / generalized interface layouts. Includes JWT Authentication and Session Management.

- Clean sidebar UI free of distracting diagnostic clutter.
- Drag-and-drop document upload and extraction.
- Chat UI with native message bubbles.
- Dynamic Knowledge Graph visualisations via PyVis.
- Dark theme styling with custom fonts.


## Environment Variables

Defined in `.env` and injected via `docker-compose.yml`.

| Variable             | Purpose                                  |
|----------------------|------------------------------------------|
| NVIDIA_API_KEY       | NVIDIA NIM API key for VLM extraction    |
| HF_API_KEY           | HuggingFace Inference API key            |
| GROQ_API_KEY         | Groq FAST api key for inference (Prioritized) |
| GEMINI_API_KEY       | Google Gemini API key                    |
| POSTGRES_USER        | PostgreSQL username                      |
| POSTGRES_PASSWORD    | PostgreSQL password                      |
| POSTGRES_DB          | PostgreSQL database name                 |
| NEO4J_URI            | Neo4j Bolt URI                           |
| NEO4J_USER           | Neo4j username                           |
| NEO4J_PASSWORD       | Neo4j password                           |
| ELASTICSEARCH_URL    | Elasticsearch URL                        |
| OLLAMA_BASE_URL      | Ollama API base URL                      |


## Getting Started

### Prerequisites

- Docker and Docker Compose installed.
- Ollama installed natively with models pulled:
  - `ollama pull nomic-embed-text`
  - `ollama pull qwen2.5:7b` (for localized fallback)
- API keys (Groq highly recommended for generation speed).

### Setup

1. Clone the repository and configure `.env`:
   ```bash
   cp .env.example .env
   # Edit .env with your specific API keys and DB credentials.
   ```

2. Load any pre-existing structured data/records if migrating from SQLite:
   ```bash
   python migrate_sqlite_to_pg.py
   ```

3. Start all services natively via Docker Compose:
   ```bash
   docker compose up --build -d
   ```

4. Wait for the containers' health checks to show healthy/running:
   ```bash
   docker compose ps
   ```

5. Open the Streamlit frontend at `http://localhost:8555`.
6. Upload your document safely through the UI or click "Ingest".
7. Click "Index" to push the extracted knowledge to all backends.
8. Begin querying!


## Troubleshooting

| Problem                              | Solution                                     |
|--------------------------------------|----------------------------------------------|
| VLM extraction timeout/failure       | Lower extraction settings or verify NVIDIA_API_KEY |
| LangGraph Checkpointer fails         | Ensure PostgreSQL volume hasn't corrupted. Restart DB. |
| Empty search results                 | Verify `indexer` pipeline logs to ensure chunks completed |
| Slow Response Times (\>10s)          | Ensure Groq is successfully hitting (check Agent logs) |
| Missing Database Schemas             | Restart the containers to trigger initial migration |

---
*Built via Tri-brid / Quad-brid Architectural principles for uncompromised accuracy and low-latency interaction.*
