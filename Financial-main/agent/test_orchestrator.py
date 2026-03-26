import asyncio
import os
import sys

# Ensure agent package is in path
sys.path.insert(0, "/app")

from app.orchestrator import process_query
from app.models import QueryRequest

async def main():
    print("STARTING TEST QUERY...")
    req = QueryRequest(
        query="اجمالي الاصول واجمالي الالتزامات",
        top_k=3,
        use_vector=True,
        use_graph=False,
        use_keyword=True
    )
    
    try:
        res = await process_query(req)
        print("\n\n=== FINAL ANSWER ===")
        print(res.answer)
        print("====================")
    except Exception as e:
        print(f"FAILED WITH Exception: {e}")

if __name__ == "__main__":
    asyncio.run(main())
