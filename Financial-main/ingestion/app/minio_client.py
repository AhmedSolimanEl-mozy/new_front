"""MinIO object storage client for page image upload/retrieval.

Uploads rendered PDF page images to MinIO so they can be referenced
by the DLA engine and downstream services.
"""

from __future__ import annotations

import io
import logging
import os
from typing import Optional

from minio import Minio
from minio.error import S3Error
from PIL import Image

logger = logging.getLogger(__name__)

MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "localhost:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "documents")
MINIO_SECURE = os.getenv("MINIO_SECURE", "false").lower() == "true"


def get_minio_client() -> Minio:
    """Create and return a MinIO client instance."""
    return Minio(
        MINIO_ENDPOINT,
        access_key=MINIO_ACCESS_KEY,
        secret_key=MINIO_SECRET_KEY,
        secure=MINIO_SECURE,
    )


def ensure_bucket(client: Minio, bucket_name: str = MINIO_BUCKET) -> None:
    """Create the bucket if it doesn't already exist."""
    if not client.bucket_exists(bucket_name):
        client.make_bucket(bucket_name)
        logger.info("Created MinIO bucket: %s", bucket_name)
    else:
        logger.debug("MinIO bucket already exists: %s", bucket_name)


def upload_element_image(
    client: Minio,
    image: Image.Image,
    doc_id: str,
    page_number: int,
    element_id: str,
    bucket_name: str = MINIO_BUCKET,
) -> str:
    """Upload a cropped PIL Image of a specific element to MinIO as PNG.

    Args:
        client: MinIO client instance.
        image: Cropped PIL Image.
        doc_id: Document identifier (e.g. 'NBE').
        page_number: 1-indexed page number.
        element_id: The ID of the element (e.g. 'table_1')
        bucket_name: Target bucket.

    Returns:
        The MinIO object path (e.g. 'NBE/elements/page_1_table_1.png').
    """
    ensure_bucket(client, bucket_name)

    object_name = f"{doc_id}/elements/page_{page_number}_{element_id}.png"

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    file_size = buf.getbuffer().nbytes

    client.put_object(
        bucket_name,
        object_name,
        buf,
        length=file_size,
        content_type="image/png",
    )

    logger.debug(
        "Uploaded element %s:%d:%s to MinIO: %s (%d bytes)",
        doc_id, page_number, element_id, object_name, file_size,
    )
    return object_name


def get_presigned_url(
    client: Minio,
    object_name: str,
    bucket_name: str = MINIO_BUCKET,
    expires_hours: int = 24,
) -> str:
    """Get a presigned URL for an object in MinIO."""
    from datetime import timedelta

    return client.presigned_get_object(
        bucket_name,
        object_name,
        expires=timedelta(hours=expires_hours),
    )
