import json

with open(r"c:\Users\Taha\nbeocr\output\json\NBE\page_6.json", "r", encoding="utf-8") as f:
    raw = json.load(f)

print(f"Table in raw: {'table' in raw}")
print(f"Type of table: {type(raw.get('table'))}")

zones = []
graph_nodes = []

if raw.get("body_text"):
    zones.append({"type": "BODY", "content": raw["body_text"]})
    
if raw.get("table") and isinstance(raw["table"], dict):
    table = raw["table"]
    cols = table.get("columns", [])
    rows = table.get("rows", [])
    print(f"Cols: {len(cols)}, Rows: {len(rows)}")
    
    if cols and rows:
        md_lines = ["| Indicator | " + " | ".join(cols) + " |"]
        md_lines.append("|---|" + "|".join(["---"] * len(cols)) + "|")
        for r in rows:
            label = r.get("label", "")
            vals = [str(r.get("values", {}).get(c, "")) for c in cols]
            md_lines.append(f"| {label} | " + " | ".join(vals) + " |")
            
            for c, v in zip(cols, vals):
                if v and v.strip() and v != "-":
                    graph_nodes.append({
                        "entity": label,
                        "value": v,
                        "year": c,
                        "relationship": "HAS_ITEM",
                        "unit": raw.get("metadata", {}).get("currency", "") or ""
                    })
        zones.append({"type": "TABLE", "table_markdown": "\n".join(md_lines)})

print(f"Generated zones: {len(zones)}")
print(f"Generated graph_nodes: {len(graph_nodes)}")
print(f"Sample node: {graph_nodes[0] if graph_nodes else 'None'}")
