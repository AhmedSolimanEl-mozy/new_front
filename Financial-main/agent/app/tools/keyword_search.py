"""Keyword search tool — lexical retrieval from Elasticsearch.

Uses a module-level client singleton for connection reuse.

Searches both the financial_metrics index (for precise value lookups)
and the financial_documents index (for full-text search).
"""

from __future__ import annotations

import logging
import os
from typing import List

from elasticsearch import Elasticsearch

from ..models import SourceChunk

logger = logging.getLogger(__name__)

INDEX_METRICS = "financial_metrics"
INDEX_CHUNKS = "financial_documents"

# ─── Elasticsearch Client Singleton ──────────────────────────────────
_es_client: Elasticsearch | None = None


def _get_client() -> Elasticsearch:
    """Get or create the Elasticsearch client (keeps connections alive)."""
    global _es_client
    if _es_client is None:
        url = os.getenv("ELASTICSEARCH_URL", "http://elasticsearch:9200")
        _es_client = Elasticsearch(url)
    return _es_client


async def keyword_search(query: str, top_k: int = 5) -> List[SourceChunk]:
    """Search both financial_metrics and financial_documents indexes.

    Strategy:
    1. Search financial_metrics for exact metric matches (higher boost).
    2. Search financial_documents for full-text matches.
    3. Combine and return ranked results.

    Args:
        query: User query text.
        top_k: Number of results to return per index.

    Returns:
        List of SourceChunk results ranked by relevance.
    """
    results: List[SourceChunk] = []

    try:
        es = _get_client()

        # ── Search 1: Financial Metrics (precise value lookup) ────
        try:
            metrics_body = {
                "query": {
                    "bool": {
                        "should": [
                            {
                                "match": {
                                    "metric_name": {
                                        "query": query,
                                        "boost": 3.0,
                                    }
                                }
                            },
                            {
                                "match_phrase": {
                                    "metric_name": {
                                        "query": query,
                                        "boost": 10.0,
                                    }
                                }
                            },
                            {
                                "term": {
                                    "exact_value": {
                                        "value": query.strip(),
                                        "boost": 10.0,
                                    }
                                }
                            },
                        ]
                    }
                },
                "size": top_k,
            }

            metrics_resp = es.search(index=INDEX_METRICS, body=metrics_body)

            for hit in metrics_resp["hits"]["hits"]:
                source = hit["_source"]
                # Build a rich text representation
                text = (
                    f"{source.get('metric_name', '')} "
                    f"({source.get('year', '')}): "
                    f"{source.get('exact_value', '')} "
                    f"{source.get('unit', '')}"
                )
                if source.get("statement_type"):
                    text += f" [{source['statement_type']}]"

                results.append(
                    SourceChunk(
                        text=text.strip(),
                        page_number=source.get("source_page", 0),
                        element_type="financial_metric",
                        score=float(hit["_score"]) if hit.get("_score") else 0.0,
                        source_type="keyword",
                    )
                )
        except Exception as exc:
            logger.warning("Metrics search failed: %s", exc)

        # ── Search 2: Full-text Chunks (contextual search) ────────
        try:
            chunks_body = {
                "query": {
                    "bool": {
                        "should": [
                            {
                                "match": {
                                    "text": {
                                        "query": query,
                                        "analyzer": "arabic_analyzer",
                                        "boost": 2.0,
                                    }
                                }
                            },
                            {
                                "match": {
                                    "text.exact": {
                                        "query": query,
                                        "boost": 3.0,
                                    }
                                }
                            },
                            {
                                "match_phrase": {
                                    "text": {
                                        "query": query,
                                        "boost": 5.0,
                                    }
                                }
                            },
                        ]
                    }
                },
                "size": top_k,
            }

            chunks_resp = es.search(index=INDEX_CHUNKS, body=chunks_body)

            for hit in chunks_resp["hits"]["hits"]:
                source = hit["_source"]
                results.append(
                    SourceChunk(
                        text=source.get("text", ""),
                        page_number=source.get("page_number", 0),
                        element_type=source.get("element_type", ""),
                        score=float(hit["_score"]) if hit.get("_score") else 0.0,
                        source_type="keyword",
                    )
                )
        except Exception as exc:
            logger.warning("Chunks search failed: %s", exc)

        # Sort by score descending
        results.sort(key=lambda x: x.score, reverse=True)

        logger.info("Keyword search returned %d results.", len(results))
    except Exception as exc:
        logger.warning("Keyword search unavailable: %s", exc)

    return results
