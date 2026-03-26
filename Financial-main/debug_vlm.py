import asyncio
import os
import sys
from dotenv import load_dotenv
import fitz
from PIL import Image
import io

# Add the ingestion directory to path
sys.path.append(os.path.abspath(os.path.join(os.getcwd(), "ingestion")))

from ingestion.app.dla_engine import analyze_page_layout

load_dotenv()

async def debug_vlm():
    print(f"CWD: {os.getcwd()}")
    # print(f"Files in CWD: {os.listdir()}")
    load_dotenv()
    print(f"API KEY SET: {bool(os.getenv('OPENROUTER_API_KEY'))}")
    
    doc_path = "NBE.pdf"
    doc = fitz.open(doc_path)
    page = doc.load_page(2) # Page 3 index 2
    pix = page.get_pixmap()
    img_data = pix.tobytes("png")
    image = Image.open(io.BytesIO(img_data))
    
    print("Calling VLM for Page 3 (Index 2)...")
    result = await analyze_page_layout(image, 3)
    print("\n--- RESULT ---")
    print(result)

if __name__ == "__main__":
    asyncio.run(debug_vlm())
