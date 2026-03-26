"""Unified LLM client for Groq, Gemini, and Ollama APIs.

Optimized for speed: Groq-first fallback chain with reduced timeouts.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import List, Optional

import httpx

logger = logging.getLogger(__name__)

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://ollama:11434")
HF_API_KEY = os.getenv("HF_API_KEY", "")
HF_MODEL = os.getenv("HF_MODEL", "Qwen/Qwen3-VL-235B-A22B-Instruct")

# ─── Shared HTTP client (connection reuse) ───────────────────────────
_http_client: httpx.AsyncClient | None = None


def _get_http_client() -> httpx.AsyncClient:
    """Get or create a shared async HTTP client for connection reuse."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(timeout=30.0)
    return _http_client


async def call_groq(
    messages: List[dict],
    model: str = "llama-3.3-70b-versatile",
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> str:
    """Call the Groq API for fast LLM inference (LPU — ~1-3s)."""
    if not GROQ_API_KEY or GROQ_API_KEY.startswith("your_"):
        raise ValueError("GROQ_API_KEY not set.")

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    client = _get_http_client()
    resp = await client.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers=headers,
        json=payload,
    )
    if resp.status_code != 200:
        logger.error(f"Groq API Error {resp.status_code}: {resp.text}")
    resp.raise_for_status()
    result = resp.json()
    return result["choices"][0]["message"]["content"]


async def call_gemini(
    messages: List[dict],
    model: str = "gemini-2.5-flash",
    temperature: float = 0.2,
    max_tokens: int = 1024,
) -> str:
    """Call the Google Gemini API for fast LLM inference.

    Converts OpenAI-style messages to Gemini format.
    """
    if not GEMINI_API_KEY or GEMINI_API_KEY.startswith("your_"):
        raise ValueError("GEMINI_API_KEY not set.")

    # Convert messages to Gemini format
    system_instruction = None
    contents = []

    for msg in messages:
        role = msg["role"]
        content = msg["content"]

        if role == "system":
            system_instruction = content
        elif role == "user":
            contents.append({"role": "user", "parts": [{"text": content}]})
        elif role == "assistant":
            contents.append({"role": "model", "parts": [{"text": content}]})

    payload = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": max_tokens,
        },
    }

    if system_instruction:
        payload["systemInstruction"] = {
            "parts": [{"text": system_instruction}]
        }

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={GEMINI_API_KEY}"
    )

    client = _get_http_client()
    resp = await client.post(url, json=payload)
    resp.raise_for_status()
    result = resp.json()

    candidates = result.get("candidates", [])
    if candidates:
        parts = candidates[0].get("content", {}).get("parts", [])
        if parts:
            return parts[0].get("text", "")

    raise ValueError(f"Gemini returned empty response: {str(result)[:200]}")


async def call_huggingface(
    messages: List[dict],
    model: str = "",
    temperature: float = 0.05,
    max_tokens: int = 1024,
) -> str:
    """Call HuggingFace Inference API (OpenAI-compatible) for LLM inference.

    Uses Qwen3-VL-235B-A22B-Instruct with thinking disabled.
    """
    if not HF_API_KEY or HF_API_KEY.startswith("your_"):
        raise ValueError("HF_API_KEY not set.")

    actual_model = "qwen/qwen3-vl-235b-a22b-instruct"

    headers = {
        "Authorization": f"Bearer {HF_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": actual_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "top_p": 0.95,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    client = _get_http_client()
    resp = await client.post(
        "https://router.huggingface.co/v1/chat/completions",
        headers=headers,
        json=payload,
    )
    if resp.status_code != 200:
        logger.error(f"HuggingFace API Error {resp.status_code}: {resp.text}")
    resp.raise_for_status()
    result = resp.json()
    return result["choices"][0]["message"]["content"]


async def call_nvidia(
    messages: List[dict],
    model: str = "qwen/qwen3.5-397b-a17b",
    temperature: float = 0.05,
    max_tokens: int = 400,
) -> str:
    """Call the NVIDIA NIM API (OpenAI-compatible) for LLM inference.

    Uses Qwen 3.5 397B-a17b (MoE — only 17B active params per request).
    Thinking is disabled for faster responses.
    """
    if not NVIDIA_API_KEY or NVIDIA_API_KEY.startswith("your_"):
        raise ValueError("NVIDIA_API_KEY not set.")

    headers = {
        "Authorization": f"Bearer {NVIDIA_API_KEY}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "top_p": 0.95,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    client = _get_http_client()
    resp = await client.post(
        "https://integrate.api.nvidia.com/v1/chat/completions",
        headers=headers,
        json=payload,
    )
    if resp.status_code != 200:
        logger.error(f"NVIDIA API Error {resp.status_code}: {resp.text}")
    resp.raise_for_status()
    result = resp.json()
    return result["choices"][0]["message"]["content"]


async def call_ollama(
    prompt: str,
    model: str = "qwen2.5:7b",
    system: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 1024,
) -> str:
    """Call Ollama for local LLM inference."""
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": temperature,
            "num_predict": max_tokens,
        },
    }
    if system:
        payload["system"] = system

    client = _get_http_client()
    resp = await client.post(
        f"{OLLAMA_BASE_URL}/api/generate",
        json=payload,
    )
    resp.raise_for_status()
    result = resp.json()
    return result.get("response", "")


async def generate_embedding(
    text: str,
    model: str = "nomic-embed-text:latest",
) -> List[float]:
    """Generate an embedding vector using Ollama."""
    client = _get_http_client()
    resp = await client.post(
        f"{OLLAMA_BASE_URL}/api/embeddings",
        json={"model": model, "prompt": text},
    )
    resp.raise_for_status()
    data = resp.json()
    return data["embedding"]
