import urllib.request
import json
import os

url = "http://localhost:8003/query"
headers = {"Content-Type": "application/json"}
payload = {"query": "ما هي نسبة النمو في صافي أرباح العام المالي 2024 مقارنة بـ 2023؟"}

data = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(url, method="POST", headers=headers, data=data)

try:
    with urllib.request.urlopen(req, timeout=120) as response:
        result = json.loads(response.read().decode("utf-8"))
        answer = result.get("answer", "No answer found")
        sources = result.get("sources", [])
        
        with open("api_response.txt", "w", encoding="utf-8") as f:
            f.write(f"Answer:\n{answer}\n\nSources:\n")
            for s in sources:
                f.write(f"{s.get('text')}\n---\n")
                
        print("API test successful. Output saved to api_response.txt")
except Exception as e:
    with open("api_response.txt", "w", encoding="utf-8") as f:
        f.write(f"Error: {e}")
    print(f"API test failed: {e}")
