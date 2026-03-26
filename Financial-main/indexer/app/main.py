"""Indexer Service — FastAPI application.

Consumes per-page JSON files from the Ingestion service output folder
and distributes content to three retrieval backends:
  - pgvector (semantic search via embeddings)
  - Neo4j (structural graph search)
  - Elasticsearch (lexical metric search)
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import List

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from .chunker import chunk_document, chunk_page_json
from .embedder import generate_embeddings_batch
from .graph_store import init_graph_store, store_page_graph
from .lexical_store import (
    index_chunks,
    index_financial_metrics,
    init_lexical_store,
)
from .models import (
    GraphNode,
    IndexFolderRequest,
    IndexFolderResponse,
    IndexRequest,
    IndexResponse,
    PageJSON,
    Zone,
)
from .vector_store import init_vector_store, store_chunks_with_embeddings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")

app = FastAPI(
    title="Knowledge Graph & Indexing Service",
    description=(
        "Batch-processes per-page JSONs and distributes to "
        "pgvector, Neo4j, and Elasticsearch."
    ),
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def startup():
    """Initialise all data stores on service startup with retry logic."""
    import asyncio
    import psycopg2
    
    # ─── Phase 1: Wait for PostgreSQL + pgvector extension ──────────────────
    max_retries = 30
    retry_count = 0
    pg_ready = False
    
    while retry_count < max_retries and not pg_ready:
        try:
            # Check if pgvector extension is available
            _pg_user = os.getenv("POSTGRES_USER", "raguser")
            _pg_pass = os.getenv("POSTGRES_PASSWORD", "ragpass123")
            _pg_host = os.getenv("POSTGRES_HOST", "postgres")
            _pg_port = os.getenv("POSTGRES_PORT", "5432")
            _pg_db = os.getenv("POSTGRES_DB", "raguser")
            
            conn = psycopg2.connect(
                host=_pg_host,
                port=int(_pg_port),
                user=_pg_user,
                password=_pg_pass,
                dbname=_pg_db,
                connect_timeout=5,
            )
            
            with conn.cursor() as cur:
                # Test if vector type exists
                cur.execute("SELECT 'vector'::regtype;")
                pg_ready = True
                conn.close()
                logger.info("✅ PostgreSQL + pgvector ready.")
        except Exception as exc:
            retry_count += 1
            if retry_count < max_retries:
                logger.warning(
                    "⏳ PostgreSQL not ready (attempt %d/%d). Retrying in 2s... (%s)",
                    retry_count, max_retries, str(exc)[:50]
                )
                await asyncio.sleep(2)
            else:
                logger.error("❌ PostgreSQL failed after %d retries: %s", max_retries, exc)
    
    # ─── Phase 2: Initialize vector store ─────────────────────────────────────
    try:
        init_vector_store()
        logger.info("✅ pgvector store ready.")
    except Exception as exc:
        logger.error("❌ pgvector init failed: %s", exc)

    # ─── Phase 3: Initialize graph store ──────────────────────────────────────
    try:
        init_graph_store()
        logger.info("✅ Neo4j graph store ready.")
    except Exception as exc:
        logger.error("❌ Neo4j init failed: %s", exc)

    # ─── Phase 4: Initialize lexical store ────────────────────────────────────
    try:
        init_lexical_store()
        logger.info("✅ Elasticsearch store ready.")
    except Exception as exc:
        logger.error("❌ Elasticsearch init failed: %s", exc)


@app.get("/health")
async def health():
    """Health check endpoint."""
    return {"status": "healthy", "service": "indexer", "version": "2.0.0"}


# ─── New: Batch JSON Folder Indexing ─────────────────────────────────


@app.post("/index-folder", response_model=IndexFolderResponse)
async def index_folder(request: IndexFolderRequest = IndexFolderRequest()):
    """Index all page_{n}.json files from the output folder.

    Supports per-document subdirectories (output/json/{doc_id}/).
    If doc_id is provided, only that document's subfolder is indexed.
    If doc_id is empty, all subdirectories are indexed.

    Pipeline for each page:
    1. Parse page JSON.
    2. Store graph_nodes in Neo4j (structural tree).
    3. Index graph_nodes as financial_metrics in Elasticsearch.
    4. Chunk zones into text chunks.
    5. Generate embeddings and store in pgvector.
    6. Index chunks in Elasticsearch (full-text).
    """
    json_dir = Path(request.json_dir)
    if not json_dir.exists():
        raise HTTPException(
            status_code=404,
            detail=f"JSON directory not found: {json_dir}",
        )

    # ── Clear existing data if requested ──────────────────────────
    if request.clear_existing:
        logger.info("Clearing existing data from all stores ...")
        try:
            # Clear pgvector
            import psycopg2
            conn = psycopg2.connect(
                host=os.getenv("POSTGRES_HOST", "postgres"),
                port=int(os.getenv("POSTGRES_PORT", "5432")),
                user=os.getenv("POSTGRES_USER", "raguser"),
                password=os.getenv("POSTGRES_PASSWORD", "ragpass123"),
                dbname=os.getenv("POSTGRES_DB", "ragdb"),
            )
            with conn.cursor() as cur:
                cur.execute("DELETE FROM document_chunks")
            conn.commit()
            conn.close()
            logger.info("  pgvector: cleared all chunks.")
        except Exception as exc:
            logger.warning("  pgvector clear failed: %s", exc)

        try:
            # Clear Neo4j
            from neo4j import GraphDatabase
            neo_uri = os.getenv("NEO4J_URI", "bolt://neo4j:7687")
            neo_user = os.getenv("NEO4J_USER", "neo4j")
            neo_pass = os.getenv("NEO4J_PASSWORD", "neo4jpass123")
            driver = GraphDatabase.driver(neo_uri, auth=(neo_user, neo_pass))
            with driver.session() as session:
                session.run("MATCH (n) DETACH DELETE n")
            driver.close()
            logger.info("  Neo4j: cleared all nodes and relationships.")
        except Exception as exc:
            logger.warning("  Neo4j clear failed: %s", exc)

        try:
            # Clear Elasticsearch indexes
            from elasticsearch import Elasticsearch
            es_url = os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200")
            es = Elasticsearch(es_url)
            for idx in ["financial_metrics", "financial_documents"]:
                if es.indices.exists(index=idx):
                    es.delete_by_query(
                        index=idx,
                        body={"query": {"match_all": {}}},
                        refresh=True,
                    )
            es.close()
            logger.info("  Elasticsearch: cleared all documents.")
        except Exception as exc:
            logger.warning("  Elasticsearch clear failed: %s", exc)

        # Re-initialise stores (recreate constraints/indexes)
        try:
            init_graph_store()
        except Exception:
            pass
        try:
            init_lexical_store()
        except Exception:
            pass

    # ── Collect JSON files from per-document subdirectories ────────
    # Build list of (json_file_path, doc_name) tuples
    file_doc_pairs = []

    if request.doc_id:
        # Index only a specific document's subfolder
        doc_dir = json_dir / request.doc_id
        if doc_dir.exists() and doc_dir.is_dir():
            for jf in sorted(
                doc_dir.glob("page_*.json"),
                key=lambda f: int(f.stem.split("_")[1]) if f.stem.split("_")[1].isdigit() else 0,
            ):
                file_doc_pairs.append((jf, f"{request.doc_id}.pdf"))
        else:
            logger.warning("doc_id '%s' subfolder not found, checking flat files.", request.doc_id)
    
    if not file_doc_pairs:
        # Scan all subdirectories for page JSONs
        for sub_dir in sorted(json_dir.iterdir()):
            if sub_dir.is_dir():
                doc_name = f"{sub_dir.name}.pdf"
                for jf in sorted(
                    sub_dir.glob("page_*.json"),
                    key=lambda f: int(f.stem.split("_")[1]) if f.stem.split("_")[1].isdigit() else 0,
                ):
                    file_doc_pairs.append((jf, doc_name))
    
    if not file_doc_pairs:
        # Fallback: scan flat files in json_dir (backward compat with old layout)
        flat_files = sorted(
            json_dir.glob("page_*.json"),
            key=lambda f: int(f.stem.split("_")[1]) if f.stem.split("_")[1].isdigit() else 0,
        )
        for jf in flat_files:
            file_doc_pairs.append((jf, "unknown.pdf"))

    if not file_doc_pairs:
        return IndexFolderResponse(
            success=False,
            message="No page_*.json files found in any document directory.",
        )

    logger.info("Found %d page JSON files to index.", len(file_doc_pairs))

    pages_indexed = 0
    pages_failed: List[int] = []
    total_chunks_pgvector = 0
    total_entities_neo4j = 0
    total_docs_es = 0

    for json_file, doc_name in file_doc_pairs:
        try:
            with open(json_file, "r", encoding="utf-8") as f:
                raw = json.load(f)

            page_num = 0
            try:
                page_num = int(json_file.stem.split("_")[1])
            except (IndexError, ValueError):
                pass

            logger.info("Indexing file %s (doc: %s) …", json_file.name, doc_name)
            chunks = []

            if isinstance(raw, list):
                # Pre-chunked format (output of generate_page_jsons.py)
                from .models import TextChunk
                for item in raw:
                    chunks.append(TextChunk(
                        chunk_id=item.get("chunk_id", ""),
                        text=item.get("text", ""),
                        page_number=item.get("page_number", page_num),
                        element_type=item.get("element_type", "paragraph"),
                        chunk_index=item.get("chunk_index", 0),
                        metadata={"source": doc_name, "type": item.get("element_type", "paragraph")}
                    ))
            else:
                # Intercept new OCR layout and map to PageJSON schema
                if "table" in raw or "body_text" in raw:
                    zones = []
                    graph_nodes = []
                    
                    if raw.get("body_text"):
                        zones.append({"type": "BODY", "content": raw["body_text"]})
                        
                    if raw.get("table") and isinstance(raw["table"], dict):
                        table = raw["table"]
                        cols = table.get("columns", [])
                        rows = table.get("rows", [])
                        
                        if cols and rows:
                            md_lines = ["| Indicator | " + " | ".join(cols) + " |"]
                            md_lines.append("|---|" + "|".join(["---"] * len(cols)) + "|")
                            for r in rows:
                                label = r.get("label", "")
                                vals = [str(r.get("values", {}).get(c, "")) for c in cols]
                                md_lines.append(f"| {label} | " + " | ".join(vals) + " |")
                                
                                for c, v in zip(cols, vals):
                                    if v and v.strip() and v != "-":
                                        graph_nodes.append({
                                            "entity": label,
                                            "value": v,
                                            "year": c,
                                            "relationship": "HAS_ITEM",
                                            "unit": raw.get("metadata", {}).get("currency", "") or ""
                                        })
                            zones.append({"type": "TABLE", "table_markdown": "\\n".join(md_lines)})
                    
                    raw["zones"] = zones
                    raw["graph_nodes"] = graph_nodes

                # Full PageJSON format (output of VLM ingestion)
                page_json = PageJSON(
                    page_number=raw.get("page_number", page_num),
                    zones=[Zone(**z) for z in raw.get("zones", [])],
                    graph_nodes=[GraphNode(**g) for g in raw.get("graph_nodes", [])],
                    metadata=raw.get("metadata", {}),
                )
                statement_type = page_json.metadata.get("statement_type", "unknown")

                # ── Step 1: Neo4j Graph ───────────────────────
                entities, rels = store_page_graph(
                    document_name=doc_name,
                    page_number=page_json.page_number,
                    graph_nodes=page_json.graph_nodes,
                    statement_type=statement_type,
                )
                total_entities_neo4j += entities
                logger.info("  Neo4j: %d entities, %d relationships.", entities, rels)

                # ── Step 2: ES Financial Metrics ────────────────
                es_metrics = index_financial_metrics(
                    graph_nodes=page_json.graph_nodes,
                    page_number=page_json.page_number,
                    statement_type=statement_type,
                )
                total_docs_es += es_metrics
                logger.info("  ES metrics: %d documents.", es_metrics)

                # ── Step 3: Chunk zones for embedding ─────────────
                chunks = chunk_page_json(page_json, source=doc_name)

            if chunks:
                # ── Step 4: Generate embeddings ───────────────
                texts = [c.text for c in chunks]
                embeddings = await generate_embeddings_batch(texts, OLLAMA_BASE_URL)

                # ── Step 5: Store in pgvector ─────────────────
                stored = store_chunks_with_embeddings(
                    chunk_ids=[c.chunk_id for c in chunks],
                    texts=texts,
                    page_numbers=[c.page_number for c in chunks],
                    element_types=[c.element_type for c in chunks],
                    chunk_indices=[c.chunk_index for c in chunks],
                    embeddings=embeddings,
                    metadata_list=[c.metadata for c in chunks],
                )
                total_chunks_pgvector += stored
                logger.info("  pgvector: %d chunks.", stored)

                # ── Step 6: ES full-text chunks ───────────────
                es_chunks = index_chunks(chunks)
                total_docs_es += es_chunks
                logger.info("  ES chunks: %d documents.", es_chunks)

            pages_indexed += 1
            logger.info("File %s indexed successfully.", json_file.name)

        except Exception as exc:
            page_num = 0
            try:
                page_num = int(json_file.stem.split("_")[1])
            except (IndexError, ValueError):
                pass
            logger.error("Failed to index %s: %s", json_file.name, exc)
            pages_failed.append(page_num)

    return IndexFolderResponse(
        success=pages_indexed > 0,
        message=(
            f"Indexed {pages_indexed}/{len(file_doc_pairs)} pages. "
            f"{len(pages_failed)} failed."
        ),
        pages_indexed=pages_indexed,
        pages_failed=pages_failed,
        chunks_in_pgvector=total_chunks_pgvector,
        entities_in_neo4j=total_entities_neo4j,
        docs_in_elasticsearch=total_docs_es,
    )


# ─── Legacy: Single Document Indexing ────────────────────────────────


@app.post("/index", response_model=IndexResponse)
async def index_document(request: IndexRequest):
    """Index a parsed document (legacy endpoint for backward compat)."""
    document = request.document
    logger.info(
        "Legacy indexing: '%s' (%d pages) …",
        document.filename,
        document.total_pages,
    )

    try:
        chunks = chunk_document(document)
        if not chunks:
            return IndexResponse(
                success=False,
                message="No chunks produced from document.",
            )

        texts = [c.text for c in chunks]
        embeddings = await generate_embeddings_batch(texts, OLLAMA_BASE_URL)

        stored = store_chunks_with_embeddings(
            chunk_ids=[c.chunk_id for c in chunks],
            texts=texts,
            page_numbers=[c.page_number for c in chunks],
            element_types=[c.element_type for c in chunks],
            chunk_indices=[c.chunk_index for c in chunks],
            embeddings=embeddings,
            metadata_list=[c.metadata for c in chunks],
        )

        es_indexed = index_chunks(chunks)

        return IndexResponse(
            success=True,
            message=f"Indexed {stored} chunks in pgvector, {es_indexed} in ES.",
            chunks_indexed=stored,
        )

    except Exception as exc:
        logger.exception("Indexing failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))
