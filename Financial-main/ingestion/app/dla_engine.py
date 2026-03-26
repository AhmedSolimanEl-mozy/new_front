"""Document Layout Analysis (DLA) Engine — bounding-box detection via VLM.

Sends rendered page images to the NVIDIA NIM VLM with a specialized prompt
that requests normalized bounding boxes [ymin, xmin, ymax, xmax] for each
detected structural element: headers, footers, signatures, tables.

Results are returned as structured JSON matching the DLA schema.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
from pathlib import Path
from typing import List, Optional

from PIL import Image
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage

logger = logging.getLogger(__name__)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_MODEL = "qwen/qwen-2.5-vl-72b-instruct"


# ─── Image Encoding ─────────────────────────────────────────────────


def _encode_image_base64(image: Image.Image, max_side: int = 1536) -> str:
    """Encode PIL Image to base64 JPEG, resizing if needed."""
    if max(image.size) > max_side:
        image = image.copy()
        image.thumbnail((max_side, max_side), Image.LANCZOS)
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


# ─── DLA Prompt ─────────────────────────────────────────────────────


DLA_PROMPT = """You are an advanced Document Layout Analysis (DLA) and OCR Extraction Engine specializing in complex bilingual (Arabic/English) financial documents. Your task is to perform zero-shot spatial reasoning and semantic extraction on the provided document page image with absolute exhaustiveness.

**Objective:**
Identify, classify, and extract EVERY structural element from the page: `header`, `footer`, `signature`, and `table`. You must process the entire image from top to bottom. DO NOT ignore or skip any sections of the document.

**Critical Heuristics for Arabic Financial Layouts (RTL):**
1. **Wide Tables:** In Arabic financial statements, table row labels (e.g., "صافي أرباح العام") are often located on the FAR RIGHT, while the corresponding numerical columns are located on the FAR LEFT, separated by significant whitespace. 
2. **Bounding Box Integrity:** You MUST NOT crop just the numbers. A `table` bounding box MUST span the entire width necessary to encapsulate BOTH the right-aligned Arabic text labels AND the left-aligned numerical data columns. Treat them as a single cohesive element.
3. **Markdown Construction:** When transcribing the `content` of a table, you must logically connect the right-aligned text label with its corresponding numbers in the same markdown row.

**Extraction Rules:**
- **Header:** Top-margin entities (e.g., logos, bank names like "البنك الأهلي المصري", document titles).
- **Footer:** Bottom-margin entities (e.g., page numbers, legal disclaimers, auditor notes).
- **Table:** Grid-based financial data. Must include row headers and data.
- **Signature:** Handwritten signatures, official bank stamps, or seals. 

**Objective:**
Extract EVERY structural element from the image: `header`, `footer`, `signature`, and `table`.

**Coordinate System:**
- Use format: `<box>[ymin, xmin, ymax, xmax]</box>`
- Range: 0 (top-left) to 1000 (bottom-right).

**Output Schema (Strict JSON Array):**
[
  {
    "page_number": <int>,
    "element_type": "header|footer|signature|table",
    "element_id": "type_N",
    "content": "OCR text OR Markdown table",
    "bounding_box_raw": "<box>[ymin, xmin, ymax, xmax]</box>"
  }
]

**Final Constraint:** For tables, the box MUST cover the full width (xmin near 0, xmax near 1000). Verify that ymin < ymax. Skip elements that are not clearly one of the four types. Respond ONLY with the JSON."""


# ─── VLM Call ───────────────────────────────────────────────────────


async def _call_vlm_dla(b64_image: str, page_number: int) -> str:
    """Call VLM with the DLA prompt."""
    if not OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY not set.")

    def _before_retry(retry_state):
        logger.warning(
            "DLA Page %d: Retry #%d ...",
            page_number, retry_state.attempt_number,
        )

    @retry(
        retry=retry_if_exception_type(Exception),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=5, max=30),
        before_sleep=_before_retry,
        reraise=True,
    )
    async def _do_call():
        logger.info(
            "DLA Page %d: → VLM API (%s) ...",
            page_number, OPENROUTER_MODEL,
        )

        client = ChatOpenAI(
            model=OPENROUTER_MODEL,
            api_key=OPENROUTER_API_KEY,
            base_url="https://openrouter.ai/api/v1",
            temperature=0.05,
            max_tokens=4000,
            top_p=0.95,
            timeout=240,
        )

        messages = [
            SystemMessage(
                content="You are a precision document layout analysis engine. "
                        "Output only valid JSON with bounding box coordinates."
            ),
            HumanMessage(content=[
                {"type": "text", "text": DLA_PROMPT},
                {
                    "type": "image_url",
                    "image_url": {
                        "url": f"data:image/jpeg;base64,{b64_image}",
                    },
                },
            ]),
        ]

        chunks = []
        async for chunk in client.astream(
            messages,
        ):
            if chunk.content:
                chunks.append(chunk.content)

        if not chunks:
            raise RuntimeError("Empty response from VLM API (DLA)")

        result = "".join(chunks)
        logger.info("DLA Page %d: ← Got %d chars", page_number, len(result))
        return result

    return await _do_call()


# ─── JSON Parsing ───────────────────────────────────────────────────


def _parse_dla_response(raw_text: str, page_number: int) -> dict:
    """Parse VLM DLA response into a clean dict with validated bounding boxes."""
    logger.info("DLA Page %d: Raw response: %s", page_number, raw_text)
    text = raw_text.strip()

    # Strip markdown fences
    text = re.sub(r"^\s*```(?:json)?\s*\n?", "", text)
    text = re.sub(r"\n?\s*```\s*$", "", text)
    text = text.strip()

    # Try direct parse
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Try extracting JSON from surrounding text
        first_obj = text.find("{")
        last_obj = text.rfind("}")
        first_arr = text.find("[")
        last_arr = text.rfind("]")
        
        # Decide which one is the outermost JSON envelope
        if first_arr != -1 and last_arr > first_arr and (first_obj == -1 or first_arr < first_obj):
            try:
                data = json.loads(text[first_arr:last_arr + 1])
            except json.JSONDecodeError:
                pass
        elif first_obj != -1 and last_obj > first_obj:
            try:
                data = json.loads(text[first_obj:last_obj + 1])
            except json.JSONDecodeError:
                pass

    if data is None:
        logger.warning(
            "DLA Page %d: JSON parse failed (len=%d)", page_number, len(raw_text)
        )
        return {"elements": []}

    # Validate and extract bounding boxes from <box> tags
    if isinstance(data, list):
        elements = data
    else:
        elements = data.get("elements", [])

    valid_elements = []
    box_pattern = re.compile(r"\[?(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\]?")

    for elem in elements:
        raw_box = elem.get("bounding_box_raw") or str(elem.get("bounding_box", ""))
        match = box_pattern.search(raw_box)
        if match:
            try:
                # Qwen often outputs [ymin, xmin, ymax, xmax]
                coords = [int(g) for g in match.groups()]
                # Ensure they are within 0-1000
                elem["bounding_box"] = [max(0, min(1000, c)) for c in coords]
                valid_elements.append(elem)
            except (ValueError, TypeError):
                continue
        else:
            logger.warning("DLA Page %d: No valid box found in %s", page_number, raw_box)

    return {"elements": valid_elements}


# ─── Public Entry Point ────────────────────────────────────────────


async def analyze_page_layout(
    image: Image.Image,
    page_number: int,
) -> dict:
    """Analyze a single page image for structural elements with bounding boxes.

    Args:
        image: PIL Image of the rendered page.
        page_number: 1-indexed page number.

    Returns:
        Dict with 'elements' list containing detected elements and bounding boxes.
    """
    b64 = _encode_image_base64(image)

    if not OPENROUTER_API_KEY:
        logger.error("No OPENROUTER_API_KEY — cannot run DLA on page %d.", page_number)
        return {"elements": [], "error": "OPENROUTER_API_KEY not configured"}

    try:
        raw = await _call_vlm_dla(b64, page_number)
        result = _parse_dla_response(raw, page_number)

        logger.info(
            "DLA Page %d: ✓ Found %d elements",
            page_number, len(result.get("elements", [])),
        )
        return result

    except Exception as exc:
        logger.error("DLA Page %d: ✗ Failed: %s", page_number, exc)
        return {"elements": [], "error": str(exc)}
