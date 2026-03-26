# 🚀 Financial RAG System - Quick Start Guide

**Status:** ✅ **READY TO USE**  
**All Services Online:** March 16, 2026

---

## 🎯 What This System Does

This is a **Financial Document RAG (Retrieval-Augmented Generation)** system that:
- 📄 Ingests PDF financial documents
- 🔍 Extracts and indexes structured data
- 🧠 Uses AI to answer questions about your financial data
- 📊 Provides Arabic and English support
- 🔗 Retrieves information from 4 different backends (vector, graph, keyword, SQL)

---

## 🌐 Access Points

| Service | URL | Purpose |
|---------|-----|---------|
| **Frontend** (Streamlit UI) | [http://localhost:8555](http://localhost:8555) | Upload PDFs, ask questions, view results |
| **Agent API** | http://localhost:8003 | Query processing & LLM responses |
| **Indexer API** | http://localhost:8002 | Document indexing & storage |
| **Ingestion API** | http://localhost:8001 | PDF upload & page extraction |
| **PostgreSQL** | localhost:5433 | Vector embeddings database |
| **Neo4j** | [http://localhost:7474](http://localhost:7474) | Knowledge graph database |
| **Elasticsearch** | [http://localhost:9200](http://localhost:9200) | Full-text search |

---

## 📋 How to Use

### Step 1: Open the Web Interface
Go to **[http://localhost:8555](http://localhost:8555)** in your browser

You'll see a Streamlit interface with:
- PDF upload area
- Chat interface for asking questions
- Results with source attribution

### Step 2: Upload a Financial Document
1. Click "Upload PDF" in the sidebar
2. Select your financial document (Excel statements, annual reports, etc.)
3. System will:
   - Extract pages as high-res images
   - Use VLM (Vision Language Model) to extract structured data
   - Create embeddings for semantic search
   - Store in all 4 retrieval backends

### Step 3: Ask Questions
Type questions about your financial data:
- "ما هو إجمالي الإيرادات؟" (What are total revenues?)
- "قارن بين 2022 و 2023" (Compare 2022 vs 2023)
- "اشرح سياسة التوزيع" (Explain the distribution policy)

### Step 4: Get AI-Powered Answers
The system will:
1. Understand your question (intent classification)
2. Retrieve relevant data from 4 backends in parallel
3. Fuse results using intelligent ranking
4. Generate comprehensive answers with citations

---

## 🔧 API Examples

### Query the Agent Directly
```bash
curl -X POST http://localhost:8003/query \
  -H "Content-Type: application/json" \
  -d '{
    "query": "ما هو إجمالي الإيرادات؟",
    "top_k": 5,
    "use_vector": true,
    "use_graph": true,
    "use_keyword": true
  }'
```

### Upload a Document
```bash
curl -X POST http://localhost:8001/ingest/upload \
  -F "file=@/path/to/document.pdf"
```

### Index Extracted Pages
```bash
curl -X POST http://localhost:8002/index-folder \
  -H "Content-Type: application/json" \
  -d '{
    "json_dir": "/app/output/json/document_name",
    "doc_id": "doc_001",
    "clear_existing": false
  }'
```

---

## 📊 System Architecture

```
┌─────────────────────────────────────────────────────────┐
│              Streamlit Frontend (8555)                  │
│          (User Interface - Upload & Query)              │
└────────────────────┬────────────────────────────────────┘
                     │
        ┌────────────┼────────────┐
        │            │            │
    Upload PDF    Query RAG   Dashboard
        │            │            │
┌───────▼──────┐ ┌──▼───────────┐ └──────┐
│ Ingestion    │ │ Agent        │        │
│ Service      │ │ Service      │        │
│ (8001)       │ │ (8003)       │        │
└───────┬──────┘ └──┬────────┬──┘        │
        │           │        │           │
        └─────┬─────┘        │           │
              │              │           │
         PDF→PNG         ┌────┴──────────┴───────────┐
         VLM Extract     │   4 Parallel Retrievers   │
         JSON Save       │  ┌─────────────────────┐  │
                         │  │ 1. Vector Search    │  │
                         │  │    (pgvector)       │  │
                         │  ├─────────────────────┤  │
                         │  │ 2. Graph Search     │  │
                         │  │    (Neo4j)          │  │
                         │  ├─────────────────────┤  │
                         │  │ 3. Keyword Search   │  │
                         │  │    (Elasticsearch)  │  │
                         │  ├─────────────────────┤  │
                         │  │ 4. SQL Search       │  │
                         │  │    (PostgreSQL)     │  │
                         │  └─────────────────────┘  │
                         └────────┬──────────────────┘
                                  │
                            ┌─────▼──────┐
                            │ RRF Fusion  │
                            │ Merge & Rank
                            └─────┬──────┘
                                  │
                            ┌─────▼──────┐
                            │ LLM Gen    │
                            │ (Groq API) │
                            └────────────┘
```

---

## 🔑 Environment Setup (Optional)

To enable LLM features (answer generation), set these environment variables:

```bash
# In docker-compose.yml or .env file
export GROQ_API_KEY="your_groq_key"
export GEMINI_API_KEY="your_gemini_key"
export NVIDIA_API_KEY="your_nvidia_key"
```

Without these, the system will:
- Still retrieve relevant documents
- Still show sources and results
- Use local Ollama LLM for responses (slower but free)

---

## 📁 File Organization

```
Financial-main/
├── agent/                      # Query processing & LLM
│   ├── app/
│   │   ├── main.py            # FastAPI app
│   │   ├── orchestrator.py     # 5-node RAG workflow
│   │   ├── db/
│   │   │   ├── models.py       # SQLAlchemy ORM (fixed ✅)
│   │   │   └── database.py     # DB initialization (fixed ✅)
│   │   └── tools/
│   │       ├── vector_search.py
│   │       ├── graph_search.py
│   │       ├── keyword_search.py
│   │       └── sql_search.py
│   └── requirements.txt
│
├── ingestion/                  # PDF processing pipeline
│   ├── app/
│   │   ├── main.py            # FastAPI upload endpoint
│   │   ├── pdf_converter.py    # PDF → PNG
│   │   ├── vlm_cleaner.py      # Image → JSON via VLM
│   │   └── layout_analyzer.py  # Zone detection
│   └── requirements.txt
│
├── indexer/                    # Document indexing
│   ├── app/
│   │   ├── main.py            # FastAPI indexing endpoint
│   │   ├── chunker.py          # Split pages into chunks
│   │   ├── embedder.py         # Generate embeddings
│   │   ├── vector_store.py     # pgvector operations (fixed ✅)
│   │   ├── graph_store.py      # Neo4j operations
│   │   └── lexical_store.py    # Elasticsearch operations
│   └── requirements.txt
│
├── frontend/                   # Streamlit UI
│   ├── app/
│   │   ├── main.py            # Streamlit app
│   │   └── components.py       # UI components
│   └── Dockerfile
│
├── docker-compose.yml          # Full system orchestration
├── POSTGRESQL_FIXES.md         # Detailed fix documentation
├── FIXES_SUMMARY.md            # Quick reference
├── system_analysis_handoff.md  # Architecture deep-dive
└── system_runtime_trace_report.md # Runtime behavior analysis
```

---

## ⚠️ Troubleshooting

### Services Won't Start
```bash
# Check service status
docker compose ps

# View logs
docker compose logs -f

# Restart all services
docker compose down -v
docker compose up -d
```

### Database Connection Issues
```bash
# Verify database
docker exec rag-postgres psql -U raguser -d raguser -c "SELECT 'vector'::regtype;"

# Should output: regtype
```

### Upload/Indexing Slow
- First run processes PDFs through VLM (slow, 10-30s per page)
- Subsequent uploads with smaller documents are faster
- Check progress in service logs: `docker compose logs rag-ingestion -f`

### Queries Returning No Results
1. Ensure document was uploaded (check Ingestion service logs)
2. Verify indexing completed (check Indexer service logs)
3. Check Neo4j graph for nodes: http://localhost:7474
4. Check Elasticsearch status: http://localhost:9200/_cluster/health

---

## 📈 Performance Notes

| Operation | Time | Notes |
|-----------|------|-------|
| Upload PDF (1 page) | 5-15s | Includes VLM extraction |
| Index PDF (1 page) | 2-5s | Embeddings + graph + ES |
| Query Processing | 0.5-3s | Excluding LLM |
| LLM Response | 1-5s | Groq (fast), Ollama (slower) |
| Total (end-to-end) | 1.5-8s | Depends on LLM |

---

## 🔗 Database Details

### PostgreSQL (port 5433)
```
Host: localhost
Port: 5433
User: raguser
Password: ragpass123
Database: raguser
Table: document_chunks (vectors)
```

### Neo4j (port 7474)
```
URL: http://localhost:7474
User: neo4j
Password: neo4jpass123
Database: neo4j
```

### Elasticsearch (port 9200)
```
URL: http://localhost:9200
Indexes: financial_metrics, financial_documents
```

---

## ✅ What's Fixed

All PostgreSQL/pgvector errors have been resolved:
- ✅ HNSW index compatibility (switched to IVFFlat)
- ✅ Database name consistency (all use `raguser`)
- ✅ Service startup synchronization (retry logic)
- ✅ Operator class configuration (automatic setup)

See [POSTGRESQL_FIXES.md](POSTGRESQL_FIXES.md) for details.

---

## 🆘 Need Help?

**Documentation:**
- [FIXES_SUMMARY.md](FIXES_SUMMARY.md) - What was fixed
- [POSTGRESQL_FIXES.md](POSTGRESQL_FIXES.md) - Detailed technical docs
- [system_analysis_handoff.md](system_analysis_handoff.md) - Architecture overview
- [system_runtime_trace_report.md](system_runtime_trace_report.md) - Runtime behavior

**Quick Commands:**
```bash
# Stop system
docker compose down

# Start system fresh
docker compose up -d

# View all logs
docker compose logs -f

# Check specific service
docker compose logs rag-agent -f
docker compose logs rag-indexer -f
docker compose logs rag-ingestion -f

# Reset everything
docker compose down -v
docker compose up -d
```

---

## 🎓 Learning Resources

The system is a production-grade financial RAG with:
- **LangGraph** orchestration (5-node workflow)
- **pgvector** for semantic search
- **Neo4j** for knowledge graphs
- **Elasticsearch** for full-text search
- **FastAPI** microservices architecture
- **Streamlit** frontend
- **Vision Language Model** for document extraction

See `system_analysis_handoff.md` for complete technical breakdown.

---

**🎉 System Ready!**  
**Start using at:** [http://localhost:8555](http://localhost:8555)
