"""Embedding generator using Ollama's nomic-embed-text model."""

from __future__ import annotations

import logging
from typing import List

import httpx

logger = logging.getLogger(__name__)


async def generate_embedding(
    text: str,
    ollama_base_url: str,
    model: str = "nomic-embed-text:latest",
) -> List[float]:
    """Generate a single embedding vector for the given text.

    Args:
        text: The text to embed.
        ollama_base_url: Base URL for the Ollama API.
        model: Embedding model name.

    Returns:
        List of floats representing the embedding vector.
    """
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.post(
            f"{ollama_base_url}/api/embeddings",
            json={"model": model, "prompt": text},
        )
        resp.raise_for_status()
        data = resp.json()
        return data["embedding"]


async def generate_embeddings_batch(
    texts: List[str],
    ollama_base_url: str,
    model: str = "nomic-embed-text:latest",
    batch_size: int = 10,
) -> List[List[float]]:
    """Generate embeddings for a batch of texts.

    Processes texts sequentially in batches to avoid overwhelming Ollama.

    Returns:
        List of embedding vectors, one per input text.
    """
    all_embeddings: List[List[float]] = []

    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        logger.info(
            "Embedding batch %d-%d of %d …",
            i + 1,
            min(i + batch_size, len(texts)),
            len(texts),
        )
        for text in batch:
            try:
                embedding = await generate_embedding(text, ollama_base_url, model)
                all_embeddings.append(embedding)
            except Exception as exc:
                logger.error("Failed to embed text (len=%d): %s", len(text), exc)
                # Return a zero vector as fallback so indices stay aligned
                all_embeddings.append([0.0] * 768)

    return all_embeddings
