# General-Purpose Hybrid RAG Architecture

This document illustrates the complete architecture of the General-Purpose Quad-brid RAG System (Retrieval-Augmented Generation). The system has been generalized to handle any uploaded documents, transitioning from a highly specific financial statement analyser to a flexible, multi-backend document analysis engine.

## System Architecture Diagram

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

### Flow Definitions:

1. **Ingestion**: The uploaded PDF or document is visually parsed page-by-page by a Vision Language Model (e.g., NVIDIA Qwen 3.5), resulting in structured JSON representations (Tables, Headers, Paragraphs, Graph Triples) which are saved individually to isolate errors. This bypasses traditional OCR.
2. **Indexing**: Background processes chunk these JSON sections and simultaneously index them across four different datastores: pgvector for semantic meaning, Elasticsearch for exact numbers and full-text keyword matching, Neo4j for hierarchical/graph relationships, and PostgreSQL for structured tabular data.
3. **Retrieval & Synthesis**:
   - **Long-Term Memory**: The system injects relevant cross-session context for the user from pgvector.
   - **Fast Heuristic Intent Classification**: Evaluates the user's intent rapidly using keyword heuristics (bypassing slow LLM calls). 
   - **Parallel Retrieval**: Executes searches across all four datastores concurrently, drastically reducing response time. 
   - **Reciprocal Rank Fusion (RRF)**: Merges the results from the datastores.
   - **Synthesis**: The LangGraph agent synthesizes a highly accurate response using the fused context and long-term memory via an LLM fallback chain (prioritizing ultra-fast open weights via Groq), citing exact page numbers.
