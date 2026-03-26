import logging
import sys
import asyncio
import json

logging.basicConfig(level=logging.ERROR, stream=sys.stdout)
from app.tools.keyword_search import keyword_search
from app.models import SourceChunk

async def main():
    q = "اجمالي الدخل الشامل"
    print(f"Testing keyword_search for: {q}")
    docs = await keyword_search(q, 5)
    print("Found docs:", len(docs))
    for i, d in enumerate(docs):
        print(f"--- Doc {i} (Score: {d.score}) ---")
        print(d.text)

if __name__ == "__main__":
    asyncio.run(main())
