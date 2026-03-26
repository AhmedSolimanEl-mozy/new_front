"""Stage 1 — High-resolution page rendering using PyMuPDF (fitz).

Renders every page of a PDF into a 300-DPI PNG image.
No text extraction is performed — the PDF is treated purely as images.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Tuple

import fitz  # PyMuPDF
from PIL import Image

logger = logging.getLogger(__name__)

DEFAULT_DPI = 300


def pdf_to_images(
    pdf_path: str | Path,
    dpi: int = DEFAULT_DPI,
) -> List[Tuple[int, Image.Image]]:
    """Render every page of a PDF into high-resolution PIL Images.

    Uses PyMuPDF (fitz) for rendering — ignores the text layer entirely.

    Args:
        pdf_path: Path to the input PDF file.
        dpi: Rendering resolution (default 300 for financial docs).

    Returns:
        List of (page_number, PIL.Image) tuples (1-indexed).
    """
    pdf_path = Path(pdf_path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")

    logger.info("Opening %s with PyMuPDF at %d DPI …", pdf_path.name, dpi)

    doc = fitz.open(str(pdf_path))
    results: List[Tuple[int, Image.Image]] = []

    zoom = dpi / 72.0  # fitz default is 72 DPI
    matrix = fitz.Matrix(zoom, zoom)

    for page_idx in range(len(doc)):
        page = doc[page_idx]
        pix = page.get_pixmap(matrix=matrix, alpha=False)

        # Convert fitz Pixmap → PIL Image
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        results.append((page_idx + 1, img))

        logger.info(
            "Page %d rendered: %dx%d px",
            page_idx + 1,
            pix.width,
            pix.height,
        )

    doc.close()
    logger.info("Rendered %d pages total.", len(results))
    return results
