"""Ingestion Service — FastAPI application.

Per-Page Isolation Pipeline:
  Stage 1: PyMuPDF (fitz) renders each PDF page to a 300-DPI PNG image.
  Stage 2: Gemini VLM extracts structured JSON (zones, graph nodes, metadata).
  Stage 3: Save each page as an individual JSON file, then cleanup the PNG.

Error Handling:
  If any page fails, log to failed_pages.log and continue to next page.
  Only final JSONs remain in output/json/.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from .models import PipelineResponse
from .pdf_converter import pdf_to_images
from .vlm_cleaner import extract_page_structured

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)

OUTPUT_BASE = Path("/app/output/json")
UPLOADS_DIR = Path("/app/uploads")


def _make_doc_slug(filename: str) -> str:
    """Create a safe directory name from a filename."""
    stem = Path(filename).stem
    slug = re.sub(r'[^\w\-]', '_', stem)
    slug = re.sub(r'_+', '_', slug).strip('_')
    return slug or 'unknown'

app = FastAPI(
    title="Vision Ingestion Service",
    description=(
        "Per-page isolation pipeline: renders PDF pages as images, "
        "extracts structured JSON via Gemini VLM, saves individual page JSONs."
    ),
    version="4.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ─── Pipeline Core ──────────────────────────────────────────────────


async def _run_pipeline(pdf_path: Path, filename: str) -> PipelineResponse:
    """Execute the per-page isolation pipeline on a PDF.

    Each document gets its own subdirectory under output/json/{doc_slug}/.
    For each page:
      1. Render page_{n}.png at 300 DPI
      2. Send to Gemini VLM for structured extraction
      3. Save result to output/json/{doc_slug}/page_{n}.json
      4. Delete the temporary page_{n}.png
      5. On error: log to failed_pages.log, continue

    Args:
        pdf_path: Absolute path to the PDF file.
        filename: Display name for the file.

    Returns:
        PipelineResponse with processing summary.
    """
    doc_slug = _make_doc_slug(filename)
    doc_output_dir = OUTPUT_BASE / doc_slug

    # ─── Resume Check ───────────────────────────────────────────
    doc_output_dir.mkdir(parents=True, exist_ok=True)
    
    # Get list of already processed pages to skip
    existing_pages = set()
    for p in doc_output_dir.glob("page_*.json"):
        if p.stat().st_size > 500:
            try:
                page_num = int(p.stem.split("_")[1])
                existing_pages.add(page_num)
            except (ValueError, IndexError):
                continue
    
    if existing_pages:
        logger.info("Resuming ingestion: skipping %d already processed pages.", len(existing_pages))

    failed_log = doc_output_dir / "failed_pages.log"

    # Stage 1: Render all pages to images
    logger.info("Stage 1: Rendering %s to images …", filename)
    page_images = pdf_to_images(pdf_path)
    total_pages = len(page_images)
    logger.info("Rendered %d pages total.", total_pages)

    pages_processed = len(existing_pages)
    pages_failed = []

    # ── Concurrent page processing ──────────────────────────────────
    CONCURRENCY = 3  # Set to 3 for faster parallel throughput
    semaphore = asyncio.Semaphore(CONCURRENCY)

    async def _process_page(page_num: int, image) -> bool:
        """Process a single page. Returns True if successful."""
        if page_num in existing_pages:
            logger.info("Page %d/%d: ALREADY PROCESSED (skipping)", page_num, total_pages)
            return True

        async with semaphore:
            temp_png = doc_output_dir / f"page_{page_num}.png"
            try:
                json_path = doc_output_dir / f"page_{page_num}.json"

                # Save temporary PNG
                image.save(str(temp_png), format="PNG")
                logger.info("Page %d/%d: PNG saved, sending to VLM via NVIDIA NIM …", page_num, total_pages)

                # Stage 2: Structured extraction via VLM
                result = await extract_page_structured(image, page_num)

                # Stage 3: Save individual page JSON
                with open(json_path, "w", encoding="utf-8") as f:
                    json.dump(result, f, ensure_ascii=False, indent=2)

                logger.info("Page %d/%d: JSON saved to %s", page_num, total_pages, json_path.name)
                return True

            except Exception as exc:
                logger.error("Page %d/%d FAILED: %s", page_num, total_pages, exc)
                pages_failed.append(page_num)

                # Log to failed_pages.log
                with open(failed_log, "a", encoding="utf-8") as f:
                    f.write(
                        f"[{datetime.now().isoformat()}] Page {page_num}: {exc}\n"
                    )
                return False

            finally:
                # Cleanup Protocol: delete temporary PNG
                if temp_png.exists():
                    temp_png.unlink()
                    logger.info("Page %d: temp PNG cleaned up.", page_num)

    # Launch all pages concurrently (semaphore limits to CONCURRENCY at a time)
    tasks = [_process_page(page_num, image) for page_num, image in page_images]
    results = await asyncio.gather(*tasks)
    pages_processed = sum(1 for r in results if r)

    # Cleanup any other stale temp files
    for stale in doc_output_dir.glob("*.png"):
        stale.unlink()
    for stale in doc_output_dir.glob("*.txt"):
        if stale.name != "failed_pages.log":
            stale.unlink()

    return PipelineResponse(
        success=pages_processed > 0,
        message=(
            f"Processed {pages_processed}/{total_pages} pages. "
            f"{len(pages_failed)} failed."
        ),
        filename=filename,
        doc_id=doc_slug,
        total_pages=total_pages,
        pages_processed=pages_processed,
        pages_failed=pages_failed,
        output_dir=str(doc_output_dir),
    )


# ─── API Endpoints ──────────────────────────────────────────────────


@app.get("/health")
async def health():
    """Health check endpoint."""
    # Count pages across all document subdirectories
    json_count = 0
    doc_count = 0
    if OUTPUT_BASE.exists():
        for doc_dir in OUTPUT_BASE.iterdir():
            if doc_dir.is_dir():
                pages = list(doc_dir.glob("page_*.json"))
                if pages:
                    doc_count += 1
                    json_count += len(pages)
    return {
        "status": "healthy",
        "service": "ingestion",
        "version": "5.0.0",
        "output_dir": str(OUTPUT_BASE),
        "documents": doc_count,
        "pages_available": json_count,
    }


@app.post("/ingest", response_model=PipelineResponse)
async def ingest_document(filename: str):
    """Process a locally mounted PDF through the per-page isolation pipeline.

    The PDF must be mounted at /app/uploads/ via Docker volume.
    Each page is saved as output/json/page_{n}.json.
    """
    pdf_path = UPLOADS_DIR / filename
    if not pdf_path.exists():
        return PipelineResponse(
            success=False,
            message=f"PDF not found: {pdf_path}",
            filename=filename,
        )

    return await _run_pipeline(pdf_path, filename)


@app.post("/ingest/upload", response_model=PipelineResponse)
async def ingest_uploaded_document(file: UploadFile = File(...)):
    """Upload a PDF and process through the per-page isolation pipeline."""
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = UPLOADS_DIR / file.filename

    content = await file.read()
    with open(pdf_path, "wb") as f:
        f.write(content)

    try:
        return await _run_pipeline(pdf_path, file.filename)
    finally:
        # Clean up uploaded file
        if pdf_path.exists():
            pdf_path.unlink()


@app.get("/output")
async def list_output_files():
    """List all per-page JSON output files grouped by document."""
    if not OUTPUT_BASE.exists():
        return {"documents": {}, "total_count": 0}

    documents = {}
    total = 0
    for doc_dir in sorted(OUTPUT_BASE.iterdir()):
        if doc_dir.is_dir():
            files = sorted(doc_dir.glob("page_*.json"))
            if files:
                documents[doc_dir.name] = [f.name for f in files]
                total += len(files)
    return {
        "documents": documents,
        "total_count": total,
        "output_dir": str(OUTPUT_BASE),
    }


@app.get("/output/{page_number}")
async def get_page_json(page_number: int, doc_id: str):
    """Get the extracted JSON for a specific page of a document."""
    json_path = OUTPUT_BASE / doc_id / f"page_{page_number}.json"
    if not json_path.exists():
        from fastapi import HTTPException
        raise HTTPException(
            status_code=404,
            detail=f"Page {page_number} not found for document '{doc_id}'.",
        )

    with open(json_path, "r", encoding="utf-8") as f:
        return json.load(f)


# ─── DLA (Document Layout Analysis) Endpoints ──────────────────────


@app.post("/dla/analyze")
async def dla_analyze_document(filename: str):
    """Run Document Layout Analysis on a PDF.

    Renders each page, uploads images to MinIO, and runs VLM-based
    bounding-box detection for headers, footers, signatures, and tables.
    """
    from .dla_engine import analyze_page_layout
    from .minio_client import get_minio_client, upload_element_image, ensure_bucket

    pdf_path = UPLOADS_DIR / filename
    if not pdf_path.exists():
        return {"success": False, "error": f"PDF not found: {pdf_path}"}

    doc_id = _make_doc_slug(filename)
    dla_output_dir = Path("/app/output/dla") / doc_id
    dla_output_dir.mkdir(parents=True, exist_ok=True)

    # Stage 1: Render pages
    logger.info("DLA Stage 1: Rendering %s to images …", filename)
    page_images = pdf_to_images(pdf_path)
    total_pages = len(page_images)

    # Stage 2: Initialize MinIO
    logger.info("DLA Stage 2: Initializing MinIO …")
    minio_client = get_minio_client()
    ensure_bucket(minio_client)

    # Stage 3: Run DLA & crop elements
    logger.info("DLA Stage 3: Running layout analysis & cropping elements …")
    all_pages = []
    for page_num, image in page_images:
        width, height = image.size
        dla_result = await analyze_page_layout(image, page_num)
        elements = dla_result.get("elements", [])
        
        processed_elements = []
        for elem in elements:
            if "bounding_box" not in elem:
                continue
                
            ymin, xmin, ymax, xmax = elem["bounding_box"]
            element_id = elem.get("element_id", "unknown")
            
            # Convert normalized coordinates to absolute pixels
            left = int(xmin * width)
            top = int(ymin * height)
            right = int(xmax * width)
            bottom = int(ymax * height)
            
            try:
                # Crop the original page image
                cropped_img = image.crop((left, top, right, bottom))
                
                # Upload the cropped element directly to MinIO
                obj_path = upload_element_image(minio_client, cropped_img, doc_id, page_num, element_id)
                elem["image_path"] = obj_path
                
                # We can also save the JSON details mapped to this specific element locally
                elem_output = {
                    "document_id": doc_id,
                    "page_number": page_num,
                    **elem
                }
                
                local_json_path = dla_output_dir / f"page_{page_num}_{element_id}.json"
                with open(local_json_path, "w", encoding="utf-8") as f:
                    json.dump(elem_output, f, ensure_ascii=False, indent=2)
                    
            except Exception as exc:
                logger.error("Page %d: Failed to process element %s: %s", page_num, element_id, exc)
                elem["image_path"] = ""
                
            processed_elements.append(elem)
            
        page_result = {
            "page_number": page_num,
            "elements": processed_elements,
        }
        if "error" in dla_result:
            page_result["error"] = dla_result["error"]

        all_pages.append(page_result)

    result = {
        "success": True,
        "doc_id": doc_id,
        "total_pages": total_pages,
        "pages": all_pages,
    }

    # Save combined summary
    summary_path = dla_output_dir / "dla_summary.json"
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)

    logger.info("DLA complete: %d pages analyzed", total_pages)
    return result
