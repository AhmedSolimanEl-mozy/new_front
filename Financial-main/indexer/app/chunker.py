"""Intelligent chunker for per-page JSON format.

Processes the new PageJSON structure:
  - TABLE zones → row-level sentence chunks for semantic search
  - BODY zones  → overlapping text chunks for contextual retrieval
  - graph_nodes → passed through to graph/lexical stores (not chunked here)
"""

from __future__ import annotations

import hashlib
import logging
from typing import List

from .models import PageJSON, TextChunk
from .table_parser import (
    build_row_sentence,
    get_statement_info,
    parse_markdown_table,
)

logger = logging.getLogger(__name__)

MAX_CHUNK_SIZE = 1000
OVERLAP_SIZE = 150


def _make_chunk_id(text: str, page: int, index: int) -> str:
    """Deterministic chunk ID from content hash."""
    h = hashlib.sha256(f"{page}:{index}:{text[:100]}".encode("utf-8")).hexdigest()[:16]
    return f"p{page}_c{index}_{h}"


def _chunk_text(
    text: str, max_size: int = MAX_CHUNK_SIZE, overlap: int = OVERLAP_SIZE
) -> List[str]:
    """Split text into overlapping chunks, preferring sentence boundaries."""
    if len(text) <= max_size:
        return [text]

    chunks: List[str] = []
    start = 0

    while start < len(text):
        end = start + max_size

        if end < len(text):
            for sep in [".\n", "\n", ". ", "،", " "]:
                last_sep = text[start:end].rfind(sep)
                if last_sep > max_size // 2:
                    end = start + last_sep + len(sep)
                    break

        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)

        start = end - overlap
        if start >= len(text):
            break

    return chunks


def _chunk_table_rows(
    table_markdown: str,
    page_number: int,
    chunk_counter: int,
    source: str,
) -> tuple[List[TextChunk], int]:
    """Decompose a Markdown table into row-level sentence chunks.

    Returns:
        Tuple of (list of TextChunks, updated chunk_counter).
    """
    row_chunks: List[TextChunk] = []
    headers, rows = parse_markdown_table(table_markdown)

    if not rows:
        logger.warning("Table on page %d could not be parsed.", page_number)
        return row_chunks, chunk_counter

    statement_type, _ = get_statement_info(page_number)

    for row in rows:
        sentence = build_row_sentence(row, headers, page_number)
        if not sentence:
            continue

        row_chunks.append(
            TextChunk(
                chunk_id=_make_chunk_id(sentence, page_number, chunk_counter),
                text=sentence,
                page_number=page_number,
                element_type="financial_table_row",
                chunk_index=chunk_counter,
                metadata={
                    "type": "financial_table_row",
                    "page": page_number,
                    "statement_type": statement_type,
                    "source": source,
                },
            )
        )
        chunk_counter += 1

    return row_chunks, chunk_counter


def chunk_page_json(page_json: PageJSON, source: str = "NBE.pdf") -> List[TextChunk]:
    """Chunk a per-page JSON into text chunks for embedding.

    Strategy:
    - TABLE zones → row-level chunks + full table chunk
    - BODY/TITLE zones → overlapping paragraph chunks
    - HEADER/FOOTER → skipped (metadata only)
    """
    all_chunks: List[TextChunk] = []
    chunk_counter = 0
    page_number = page_json.page_number
    body_buffer: List[str] = []

    for zone in page_json.zones:
        zone_type = zone.type.upper()

        if zone_type in ("HEADER", "FOOTER", "STAMP", "SIGNATURE"):
            continue

        if zone_type == "TABLE":
            # Flush body buffer first
            if body_buffer:
                merged = "\n".join(body_buffer)
                for sub_text in _chunk_text(merged):
                    all_chunks.append(
                        TextChunk(
                            chunk_id=_make_chunk_id(sub_text, page_number, chunk_counter),
                            text=sub_text,
                            page_number=page_number,
                            element_type="paragraph",
                            chunk_index=chunk_counter,
                            metadata={"source": source},
                        )
                    )
                    chunk_counter += 1
                body_buffer = []

            # Process table
            table_text = zone.table_markdown or zone.content
            if table_text and table_text.strip():
                # Row-level chunks
                row_chunks, chunk_counter = _chunk_table_rows(
                    table_text.strip(), page_number, chunk_counter, source
                )
                all_chunks.extend(row_chunks)

                # Full table as single chunk for backward compat
                all_chunks.append(
                    TextChunk(
                        chunk_id=_make_chunk_id(table_text, page_number, chunk_counter),
                        text=table_text.strip(),
                        page_number=page_number,
                        element_type="table",
                        chunk_index=chunk_counter,
                        metadata={"source": source},
                    )
                )
                chunk_counter += 1

        elif zone_type in ("BODY", "TITLE"):
            if zone.content and zone.content.strip():
                body_buffer.append(zone.content.strip())

    # Flush remaining body text
    if body_buffer:
        merged = "\n".join(body_buffer)
        for sub_text in _chunk_text(merged):
            all_chunks.append(
                TextChunk(
                    chunk_id=_make_chunk_id(sub_text, page_number, chunk_counter),
                    text=sub_text,
                    page_number=page_number,
                    element_type="paragraph",
                    chunk_index=chunk_counter,
                    metadata={"source": source},
                )
            )
            chunk_counter += 1

    logger.info("Page %d: created %d chunks.", page_number, len(all_chunks))
    return all_chunks


# ─── Legacy compat ───────────────────────────────────────────────────
# Keep chunk_document for backward compatibility with old /index endpoint

def _parse_markdown_to_elements(md_text: str):
    """Segment a full Markdown string into Table and Paragraph elements."""
    from .models import PageElement
    blocks = md_text.split('\n\n')
    elements = []
    for block in blocks:
        block = block.strip()
        if not block:
            continue
        if '|---' in block.replace(' ', '') and '|' in block:
            elements.append(PageElement(type='Table', content=block))
        else:
            elements.append(PageElement(type='Paragraph', content=block))
    return elements


def chunk_document(document) -> List[TextChunk]:
    """Chunk a parsed document (legacy format)."""
    all_chunks: List[TextChunk] = []
    chunk_counter = 0

    for page in document.pages:
        paragraph_buffer: List[str] = []

        if hasattr(page, 'clean_markdown') and page.clean_markdown:
            elements = _parse_markdown_to_elements(page.clean_markdown)
        else:
            elements = page.elements

        for element in elements:
            if element.element_type.lower() == "table":
                if paragraph_buffer:
                    merged = "\n".join(paragraph_buffer)
                    for sub_text in _chunk_text(merged):
                        all_chunks.append(
                            TextChunk(
                                chunk_id=_make_chunk_id(sub_text, page.page_number, chunk_counter),
                                text=sub_text,
                                page_number=page.page_number,
                                element_type="paragraph",
                                chunk_index=chunk_counter,
                                metadata={"source": document.filename},
                            )
                        )
                        chunk_counter += 1
                    paragraph_buffer = []

                if element.text.strip():
                    row_chunks, chunk_counter = _chunk_table_rows(
                        element.text.strip(), page.page_number, chunk_counter, document.filename
                    )
                    all_chunks.extend(row_chunks)

                    all_chunks.append(
                        TextChunk(
                            chunk_id=_make_chunk_id(element.text, page.page_number, chunk_counter),
                            text=element.text.strip(),
                            page_number=page.page_number,
                            element_type="table",
                            chunk_index=chunk_counter,
                            metadata={"source": document.filename},
                        )
                    )
                    chunk_counter += 1
            else:
                if element.text.strip():
                    paragraph_buffer.append(element.text.strip())

        if paragraph_buffer:
            merged = "\n".join(paragraph_buffer)
            for sub_text in _chunk_text(merged):
                all_chunks.append(
                    TextChunk(
                        chunk_id=_make_chunk_id(sub_text, page.page_number, chunk_counter),
                        text=sub_text,
                        page_number=page.page_number,
                        element_type="paragraph",
                        chunk_index=chunk_counter,
                        metadata={"source": document.filename},
                    )
                )
                chunk_counter += 1

    logger.info("Created %d chunks from %d pages.", len(all_chunks), document.total_pages)
    return all_chunks
