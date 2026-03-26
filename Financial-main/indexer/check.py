import logging
import sys
import json
from app.models import ParsedDocument
from app.chunker import chunk_document

logging.basicConfig(level=logging.INFO, stream=sys.stdout)

try:
    with open("../output/NBE_parsed.json", "r", encoding="utf-8") as f:
        doc_data = json.load(f)
    d = ParsedDocument(**doc_data)
    chunks = chunk_document(d)
    print("TOTAL CHUNKS:", len(chunks))
    if chunks:
        print("FIRST CHUNK:", chunks[0])
except Exception as e:
    print("ERROR:", e)
