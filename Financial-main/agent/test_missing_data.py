import asyncio
import logging
import sys

logging.basicConfig(level=logging.INFO, stream=sys.stdout)
from app.orchestrator import process_query
from app.models import QueryRequest

async def main():
    q = "اجمالي الدخل الشامل"
    print("Testing query:", q)
    req = QueryRequest(query=q, top_k=5, use_vector=True, use_graph=False, use_keyword=True)
    res = await process_query(req)
    print("\n\n--- ANSWER ---\n" + res.answer)

if __name__ == "__main__":
    asyncio.run(main())
