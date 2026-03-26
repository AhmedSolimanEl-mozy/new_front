"""Stage 3 — VLM Structured Extractor using NVIDIA NIM (Qwen3.5-397B-A17B).

Uses only 17B active parameters via MoE architecture for fast inference.
Thinking disabled, temperature=0.05 for deterministic output.
Single-pass extraction (no audit) for maximum speed.

Output: Clean JSON per page with header, title, body_text, table, signatures, metadata.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
from typing import Optional

from PIL import Image
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from langchain_core.messages import HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

NVIDIA_API_KEY = os.getenv("NVIDIA_API_KEY", "")
NVIDIA_MODEL = os.getenv("NVIDIA_MODEL", "qwen/qwen3.5-397b-a17b")


# ─── Image Encoding ─────────────────────────────────────────────────


def _encode_image_base64(image: Image.Image, max_side: int = 1536) -> str:
    """Encode PIL Image to base64 JPEG, resizing if too large.

    Uses max_side=1536 and JPEG quality=80 for fast payloads while
    maintaining sufficient resolution for Arabic financial text OCR.
    """
    if max(image.size) > max_side:
        image.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=80)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


# ─── Extraction Prompt ──────────────────────────────────────────────

EXTRACTION_PROMPT = """You are performing STRICT OCR on an Arabic financial document page.
Your task is VERBATIM TRANSCRIPTION into clean structured JSON.

## RULES:
1. Transcribe every Arabic word EXACTLY as printed. Never auto-correct or paraphrase.
2. Keep all numbers in their original format (Eastern Arabic ٠١٢٣٤٥٦٧٨٩ or Western 0-9).
3. Strip spaces inside numbers: "١٨ ٠٠٤" → "١٨٠٠٤".
4. Parenthesized numbers are negatives: "(٥٠٠)" → "-٥٠٠".
5. Extract EVERY line, row, word on the page. Zero content may be skipped.
6. Look for currency unit at top of tables (e.g. "جميع المبالغ الواردة بالمليون جنيه").
7. The "إيضاح" column contains note references — extract ONLY the number into "note".

## OUTPUT (return ONLY this JSON, no markdown, no commentary):
{
  "page_number": <int>,
  "page_number_displayed": "<as printed or null>",
  "header": "<entity name / report header or null>",
  "title": "<section title or null>",
  "body_text": "<full verbatim body text or null>",
  "table": {
    "columns": ["<year1>", "<year2>"],
    "rows": [
      {"label": "<Arabic label>", "note": "<note ref or empty>", "values": {"<year1>": "<val>", "<year2>": "<val>"}}
    ]
  },
  "signatures": [{"title": "<role>", "name": "<name>"}],
  "footer_text": "<footer text or null>",
  "metadata": {"statement_type": "<type>", "currency": "<unit>", "entity": "<name>"}
}

If no table exists, set "table" to null. If no signatures, set to [].
Return ONLY the JSON object."""


# ─── NVIDIA NIM API Call ────────────────────────────────────────────


async def _call_nvidia_vlm(b64_image: str, page_number: int) -> str:
    """Call NVIDIA NIM (Qwen 3.5 397B-A17B, 17B active) via ChatNVIDIA streaming.

    Thinking disabled, temperature=0.05, max_tokens=2500.
    """
    if not NVIDIA_API_KEY:
        raise ValueError("NVIDIA_API_KEY not set.")

    def _before_retry(retry_state):
        logger.warning("Page %d: Retry #%d ...", page_number, retry_state.attempt_number)

    @retry(
        retry=retry_if_exception_type(Exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=5, max=30),
        before_sleep=_before_retry,
        reraise=True,
    )
    async def _do_call():
        logger.info("Page %d: → NVIDIA NIM (%s, 17B active) ...", page_number, NVIDIA_MODEL)

        client = ChatNVIDIA(
            model=NVIDIA_MODEL,
            api_key=NVIDIA_API_KEY,
            temperature=0.05,
            max_tokens=8000,
            top_p=0.95,
            timeout=120,
        )

        messages = [
            SystemMessage(content="You are a precision OCR engine. Output only valid JSON."),
            HumanMessage(content=[
                {"type": "text", "text": EXTRACTION_PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64_image}"}},
            ])
        ]

        chunks = []
        async for chunk in client.astream(
            messages,
            chat_template_kwargs={"enable_thinking": False}
        ):
            if chunk.content:
                chunks.append(chunk.content)

        if not chunks:
            raise RuntimeError("Empty response from NVIDIA NIM")

        result = "".join(chunks)
        logger.info("Page %d: ← Got %d chars", page_number, len(result))
        return result

    return await _do_call()


# ─── JSON Parsing ───────────────────────────────────────────────────


def _parse_json_response(raw_text: str, page_number: int) -> dict:
    """Parse VLM response into a clean dict."""
    text = raw_text.strip()

    # Strip markdown fences
    text = re.sub(r"^\s*```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?\s*```\s*$", "", text)
    text = text.strip()

    # Try direct parse
    try:
        data = json.loads(text)
        data["page_number"] = page_number
        return data
    except json.JSONDecodeError:
        pass

    # Try extracting JSON from surrounding text
    first = text.find("{")
    last = text.rfind("}")
    if first != -1 and last > first:
        try:
            data = json.loads(text[first:last + 1])
            data["page_number"] = page_number
            return data
        except json.JSONDecodeError:
            pass

    logger.warning("Page %d: JSON parse failed (len=%d)", page_number, len(raw_text))
    return {
        "page_number": page_number,
        "header": None,
        "title": None,
        "body_text": raw_text[:500],
        "table": None,
        "signatures": [],
        "footer_text": None,
        "metadata": {"statement_type": "unknown", "parse_error": True},
    }


# ─── Public Entry Point ────────────────────────────────────────────


async def extract_page_structured(
    image: Image.Image,
    page_number: int,
) -> dict:
    """Extract structured data from a page image using NVIDIA NIM.

    Single-pass extraction for maximum speed. No audit pass.
    Returns clean JSON directly from the VLM.
    """
    b64 = _encode_image_base64(image)

    if not NVIDIA_API_KEY:
        logger.error("No NVIDIA_API_KEY — cannot process page %d.", page_number)
        return {
            "page_number": page_number,
            "error": "NVIDIA_API_KEY not configured",
        }

    try:
        raw = await _call_nvidia_vlm(b64, page_number)
        result = _parse_json_response(raw, page_number)

        # Count table rows for logging
        table = result.get("table")
        row_count = len(table.get("rows", [])) if isinstance(table, dict) else 0

        logger.info(
            "Page %d: ✓ Done (%d table rows, type=%s)",
            page_number,
            row_count,
            result.get("metadata", {}).get("statement_type", "?"),
        )
        return result

    except Exception as exc:
        logger.error("Page %d: ✗ Failed: %s", page_number, exc)
        return {
            "page_number": page_number,
            "error": str(exc),
            "metadata": {"statement_type": "unknown", "parse_error": True},
        }
