"""Elasticsearch lexical store — indexes financial metrics for exact-match search.

Enhanced mapping for the Tri-brid architecture:
  - metric_name: Arabic-analysed text field for fuzzy metric search
  - exact_value: keyword field for precise value lookup
  - year: integer for year filtering
  - source_page: integer for page tracing
  - full_text: original chunk text for context retrieval
"""

from __future__ import annotations

import logging
import os
from typing import List

from elasticsearch import Elasticsearch

from .models import GraphNode, TextChunk

logger = logging.getLogger(__name__)

INDEX_METRICS = "financial_metrics"
INDEX_CHUNKS = "financial_documents"

# ─── Financial Metrics Index (new — for graph nodes) ─────────────────

METRICS_MAPPING = {
    "settings": {
        "analysis": {
            "analyzer": {
                "arabic_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": [
                        "lowercase",
                        "arabic_normalization",
                        "arabic_stop",
                        "arabic_stemmer",
                    ],
                },
            },
            "filter": {
                "arabic_stop": {"type": "stop", "stopwords": "_arabic_"},
                "arabic_stemmer": {"type": "stemmer", "language": "arabic"},
            },
        },
        "number_of_shards": 1,
        "number_of_replicas": 0,
    },
    "mappings": {
        "properties": {
            "metric_name": {
                "type": "text",
                "analyzer": "arabic_analyzer",
                "fields": {
                    "keyword": {"type": "keyword", "ignore_above": 256},
                },
            },
            "exact_value": {"type": "keyword"},
            "numeric_value": {"type": "double"},
            "year": {"type": "integer"},
            "source_page": {"type": "integer"},
            "unit": {"type": "keyword"},
            "relationship": {"type": "keyword"},
            "statement_type": {"type": "keyword"},
        }
    },
}

# ─── Full-text Chunks Index (existing — for body text) ───────────────

CHUNKS_MAPPING = {
    "settings": {
        "analysis": {
            "analyzer": {
                "arabic_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": [
                        "lowercase",
                        "arabic_normalization",
                        "arabic_stop",
                        "arabic_stemmer",
                    ],
                },
                "exact_analyzer": {
                    "type": "custom",
                    "tokenizer": "keyword",
                    "filter": ["lowercase"],
                },
            },
            "filter": {
                "arabic_stop": {"type": "stop", "stopwords": "_arabic_"},
                "arabic_stemmer": {"type": "stemmer", "language": "arabic"},
            },
        },
        "number_of_shards": 1,
        "number_of_replicas": 0,
    },
    "mappings": {
        "properties": {
            "chunk_id": {"type": "keyword"},
            "text": {
                "type": "text",
                "analyzer": "arabic_analyzer",
                "fields": {
                    "exact": {"type": "text", "analyzer": "exact_analyzer"},
                    "keyword": {"type": "keyword", "ignore_above": 512},
                },
            },
            "page_number": {"type": "integer"},
            "element_type": {"type": "keyword"},
            "chunk_index": {"type": "integer"},
        }
    },
}


def _get_client() -> Elasticsearch:
    """Create Elasticsearch client."""
    url = os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200")
    return Elasticsearch(url)


def init_lexical_store() -> None:
    """Create both Elasticsearch indexes if they do not exist."""
    es = _get_client()
    try:
        # Financial metrics index
        if not es.indices.exists(index=INDEX_METRICS):
            es.indices.create(index=INDEX_METRICS, body=METRICS_MAPPING)
            logger.info("Created ES index '%s'.", INDEX_METRICS)
        else:
            logger.info("ES index '%s' already exists.", INDEX_METRICS)

        # Full-text chunks index
        if not es.indices.exists(index=INDEX_CHUNKS):
            es.indices.create(index=INDEX_CHUNKS, body=CHUNKS_MAPPING)
            logger.info("Created ES index '%s'.", INDEX_CHUNKS)
        else:
            logger.info("ES index '%s' already exists.", INDEX_CHUNKS)
    except Exception as exc:
        logger.error("Failed to create ES indexes: %s", exc)
        raise
    finally:
        es.close()


def _parse_numeric_value(value_str: str) -> float | None:
    """Try to parse a string value into a float."""
    try:
        clean = value_str.replace(",", "").replace(" ", "").strip()
        return float(clean)
    except (ValueError, AttributeError):
        return None


def index_financial_metrics(
    graph_nodes: List[GraphNode],
    page_number: int,
    statement_type: str = "unknown",
) -> int:
    """Index financial metrics from graph nodes into Elasticsearch.

    Returns:
        Number of documents indexed.
    """
    es = _get_client()
    indexed = 0

    try:
        for node in graph_nodes:
            if not node.entity or not node.value:
                continue

            doc_id = f"p{page_number}_{node.entity}_{node.year}".replace(" ", "_")
            numeric = _parse_numeric_value(node.value)

            doc = {
                "metric_name": node.entity.strip(),
                "exact_value": node.value.strip(),
                "numeric_value": numeric,
                "year": int(node.year) if node.year.isdigit() else 0,
                "source_page": page_number,
                "unit": node.unit or "",
                "relationship": node.relationship,
                "statement_type": statement_type,
            }
            es.index(index=INDEX_METRICS, id=doc_id, document=doc)
            indexed += 1

        if indexed > 0:
            es.indices.refresh(index=INDEX_METRICS)
        logger.info("Indexed %d financial metrics from page %d.", indexed, page_number)
    except Exception as exc:
        logger.error("Failed to index metrics from page %d: %s", page_number, exc)
    finally:
        es.close()

    return indexed


def index_chunks(chunks: List[TextChunk]) -> int:
    """Index text chunks in Elasticsearch for lexical search.

    Returns:
        Number of documents indexed.
    """
    es = _get_client()
    indexed = 0

    try:
        for chunk in chunks:
            doc = {
                "chunk_id": chunk.chunk_id,
                "text": chunk.text,
                "page_number": chunk.page_number,
                "element_type": chunk.element_type,
                "chunk_index": chunk.chunk_index,
            }
            es.index(index=INDEX_CHUNKS, id=chunk.chunk_id, document=doc)
            indexed += 1

        if indexed > 0:
            es.indices.refresh(index=INDEX_CHUNKS)
        logger.info("Indexed %d chunks in Elasticsearch.", indexed)
    except Exception as exc:
        logger.error("Failed to index chunks in ES: %s", exc)
    finally:
        es.close()

    return indexed
