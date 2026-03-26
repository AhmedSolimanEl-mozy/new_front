"""Standalone DLA CLI — Document Layout Analysis with MinIO storage.

Converts PDF → page images → uploads to MinIO → runs VLM-based DLA
→ saves per-page JSON with bounding boxes to output/dla/{doc_id}/.

Usage:
    python run_dla.py NBE.pdf
    python run_dla.py C:\\path\\to\\document.pdf
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Load .env before other imports
from dotenv import load_dotenv
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

# Add ingestion to path so we can import its modules
sys.path.insert(0, str(Path(__file__).parent / "ingestion"))

from app.pdf_converter import pdf_to_images
from app.minio_client import get_minio_client, upload_element_image, ensure_bucket
from app.dla_engine import analyze_page_layout


def _make_doc_id(filename: str) -> str:
    """Create a safe document ID from a filename."""
    stem = Path(filename).stem
    slug = re.sub(r'[^\w\-]', '_', stem)
    slug = re.sub(r'_+', '_', slug).strip('_')
    return slug or 'unknown'


async def run_dla_pipeline(pdf_path: str) -> dict:
    """Run the full DLA pipeline on a PDF.

    Steps:
        1. Render all PDF pages to images (300 DPI)
        2. Upload each page image to MinIO
        3. Run DLA on each page via NVIDIA VLM
        4. Save per-page DLA JSON + combined summary

    Returns:
        Combined DLA result dict.
    """
    pdf_path = Path(pdf_path).resolve()
    if not pdf_path.exists():
        logger.error("PDF not found: %s", pdf_path)
        sys.exit(1)

    doc_id = _make_doc_id(pdf_path.name)
    output_dir = Path("output/dla") / doc_id
    output_dir.mkdir(parents=True, exist_ok=True)

    # ── Stage 1: Render PDF pages ────────────────────────────────
    logger.info("═══ Stage 1: Rendering %s to images ═══", pdf_path.name)
    page_images = pdf_to_images(pdf_path)
    total_pages = len(page_images)
    logger.info("Rendered %d pages.", total_pages)

    # ── Stage 2: Initialize MinIO ────────────────────────────────
    logger.info("═══ Stage 2: Initializing MinIO ═══")
    minio_client = get_minio_client()
    ensure_bucket(minio_client)

    # ── Stage 3: Run DLA & Crop Elements ─────────────────────────
    logger.info("═══ Stage 3: Running layout analysis & cropping elements ═══")

    all_pages = []
    for page_num, image in page_images:
        logger.info("─── DLA Page %d/%d ───", page_num, total_pages)
        width, height = image.size

        dla_result = await analyze_page_layout(image, page_num)
        elements = dla_result.get("elements", [])
        
        # Prepare debug overlay image
        debug_overlay = image.copy()
        draw = ImageDraw.Draw(debug_overlay)
        
        # Crop each element, assign image path
        processed_elements = []
        for elem in elements:
            if "bounding_box" not in elem:
                continue
                
            # Extract 1000-based [ymin, xmin, ymax, xmax]
            y1_v, x1_v, y2_v, x2_v = elem["bounding_box"]
            
            # Safety: Ensure coordinates are in correct order (ymin < ymax, xmin < xmax)
            ymin_n = min(y1_v, y2_v) / 1000.0
            ymax_n = max(y1_v, y2_v) / 1000.0
            xmin_n = min(x1_v, x2_v) / 1000.0
            xmax_n = max(x1_v, x2_v) / 1000.0
            
            element_id = elem.get("element_id", "unknown")
            e_type = elem.get("element_type", "unknown")
            
            # Convert normalized floats to absolute pixels
            left = int(xmin_n * width)
            top = int(ymin_n * height)
            right = int(xmax_n * width)
            bottom = int(ymax_n * height)
            
            # Ensure at least 1x1 pixel crop
            if right <= left: right = min(width, left + 1)
            if bottom <= top: bottom = min(height, top + 1)
            
            logger.info("  Cropping %s (%s): [%d, %d, %d, %d] from %dx%d image", 
                        element_id, e_type, left, top, right, bottom, width, height)
            
            # Draw on debug overlay
            color = {"table": "red", "header": "blue", "footer": "green", "signature": "orange"}.get(e_type, "magenta")
            
            # Heuristic: Force tables to full width
            if e_type == "table":
                # Ensure it covers at least from 5% to 95% of the page
                left = min(left, int(0.05 * width))
                right = max(right, int(0.95 * width))
                logger.info("  [Heuristic] Expanded table %s to full width", element_id)

            draw.rectangle([left, top, right, bottom], outline=color, width=5)
            draw.text((left + 10, max(0, top - 20)), f"{element_id} ({e_type})", fill=color)

            # Crop the image using PIL
            try:
                cropped_img = image.crop((left, top, right, bottom))
                
                # Upload cropped to MinIO
                obj_path = upload_element_image(minio_client, cropped_img, doc_id, page_num, element_id)
                elem["image_path"] = obj_path
                
                # Save cropped PNG locally
                local_png_path = output_dir / f"page_{page_num}_{element_id}.png"
                cropped_img.save(local_png_path)
                
                # Save element JSON locally
                local_json_path = output_dir / f"page_{page_num}_{element_id}.json"
                
                elem_output = {
                    "document_id": doc_id,
                    "page_number": page_num,
                    **elem
                }
                with open(local_json_path, "w", encoding="utf-8") as f:
                    json.dump(elem_output, f, ensure_ascii=False, indent=2)
                    
            except Exception as exc:
                logger.error("Page %d: Failed to process element %s: %s", page_num, element_id, exc)
                elem["image_path"] = ""
                
            processed_elements.append(elem)

        # Save debug overlay
        debug_path = output_dir / f"debug_overlay_page_{page_num}.png"
        debug_overlay.save(debug_path)
        logger.info("Saved debug overlay: %s", debug_path)

        page_result = {
            "page_number": page_num,
            "elements": processed_elements,
        }

        if "error" in dla_result:
            page_result["error"] = dla_result["error"]

        all_pages.append(page_result)

    # ── Stage 4: Save combined summary ───────────────────────────
    combined = {
        "doc_id": doc_id,
        "total_pages": total_pages,
        "pages": all_pages,
    }

    summary_path = output_dir / "dla_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(combined, f, ensure_ascii=False, indent=2)
    logger.info("═══ DLA Complete: %s ═══", summary_path)

    # Print summary stats
    total_elements = sum(len(p.get("elements", [])) for p in all_pages)
    element_types = {}
    for p in all_pages:
        for e in p.get("elements", []):
            t = e.get("element_type", "unknown")
            element_types[t] = element_types.get(t, 0) + 1

    logger.info(
        "Summary: %d pages, %d total elements — %s",
        total_pages, total_elements,
        ", ".join(f"{v} {k}(s)" for k, v in sorted(element_types.items())),
    )

    return combined


def main():
    if len(sys.argv) < 2:
        print("Usage: python run_dla.py <pdf_path>")
        print("Example: python run_dla.py NBE.pdf")
        sys.exit(1)

    pdf_path = sys.argv[1]
    asyncio.run(run_dla_pipeline(pdf_path))


if __name__ == "__main__":
    main()
