"""Stage 2 — Structural layout analysis (optional).

Attempts to detect document structure (headers, paragraphs, table
boundaries) using locally-available layout analysis libraries.

If neither Docling nor Marker is installed, this module gracefully
returns an empty string, allowing Stage 3 (Gemini VLM) to handle
layout analysis directly from the image.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PIL import Image

logger = logging.getLogger(__name__)


def analyze_layout_from_pdf(
    pdf_path: str | Path,
    page_number: int,
) -> str:
    """Attempt structural layout analysis on the PDF.

    Tries Docling first, then Marker.  Returns rough Markdown or empty
    string if no layout analyser is available.

    Args:
        pdf_path:    Path to the original PDF file.
        page_number: 1-indexed page number to analyse.

    Returns:
        Rough Markdown string, or "" on failure / unavailability.
    """
    # ── Try Docling ────────────────────────────────────────────────
    md = _try_docling(pdf_path, page_number)
    if md:
        return md

    # ── Try Marker ─────────────────────────────────────────────────
    md = _try_marker(pdf_path, page_number)
    if md:
        return md

    logger.info(
        "No layout analyser available for page %d — Gemini will handle layout.",
        page_number,
    )
    return ""


# ─── Docling Backend ────────────────────────────────────────────────


def _try_docling(pdf_path: str | Path, page_number: int) -> str:
    """Try IBM Docling for layout detection."""
    try:
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        logger.info("Using Docling for layout analysis on page %d (forcing OCR) …", page_number)
        
        # Enforce zero text-layer trust
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = True
        pipeline_options.do_table_structure = True
        pipeline_options.force_full_page_ocr = True

        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )
        result = converter.convert(str(pdf_path))

        # Docling returns full-document Markdown — extract the page we need
        full_md = result.document.export_to_markdown()
        if full_md:
            logger.info(
                "Docling produced %d chars of Markdown (full doc).", len(full_md)
            )
            return full_md
        return ""

    except ImportError:
        logger.debug("Docling not installed, skipping.")
        return ""
    except Exception as exc:
        logger.warning("Docling failed on page %d: %s", page_number, exc)
        return ""


# ─── Marker Backend ─────────────────────────────────────────────────


def _try_marker(pdf_path: str | Path, page_number: int) -> str:
    """Try Marker-PDF for layout detection."""
    try:
        from marker.converters.pdf import PdfConverter  # type: ignore
        from marker.models import create_model_dict  # type: ignore

        logger.info("Using Marker for layout analysis on page %d …", page_number)
        models = create_model_dict()
        converter = PdfConverter(artifact_dict=models)
        rendered = converter(str(pdf_path))

        full_md = rendered.markdown
        if full_md:
            logger.info(
                "Marker produced %d chars of Markdown (full doc).", len(full_md)
            )
            return full_md
        return ""

    except ImportError:
        logger.debug("Marker not installed, skipping.")
        return ""
    except Exception as exc:
        logger.warning("Marker failed on page %d: %s", page_number, exc)
        return ""
