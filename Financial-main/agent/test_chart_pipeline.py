"""test_chart_pipeline.py — Standalone tests for the chart generation pipeline.

Tests the chart_generator_node with pre-built chart_specs (simulating what
the LLM-powered data_extractor_node would produce) WITHOUT requiring Docker,
running containers, or any API keys.

The data_extractor_node now makes a live LLM call, so it is NOT tested here
(would require API keys).  Instead we validate:
  1. chart_generator_node correctness for every chart type
  2. Edge cases: empty series, mismatched lengths, non-numeric values

Run from the agent directory:
    cd /home/ahmedsoliman/AI_projects/financial_task_visuals/Financial-main/agent
    python test_chart_pipeline.py

Exit code 0 = all tests passed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

# ── Path setup ────────────────────────────────────────────────────────────────
_AGENT_DIR = Path(__file__).parent
sys.path.insert(0, str(_AGENT_DIR))

from app.graph.nodes.chart_generator_node import chart_generator_node
from app.graph.nodes.data_extractor_node import _parse_and_validate, _validate_spec

# ─────────────────────────────────────────────────────────────────────────────
# Test helpers
# ─────────────────────────────────────────────────────────────────────────────

_PASS = 0
_FAIL = 0


def check(condition: bool, message: str) -> None:
    global _PASS, _FAIL
    if condition:
        _PASS += 1
        print(f"  ✅  {message}")
    else:
        _FAIL += 1
        print(f"  ❌  FAIL: {message}")


def section(title: str) -> None:
    print(f"\n{'─' * 60}")
    print(f"  {title}")
    print("─" * 60)


def run_generator(spec: dict) -> dict:
    state = {"chart_spec": spec}
    return chart_generator_node(state)


# ─────────────────────────────────────────────────────────────────────────────
# ── PART A: chart_generator_node tests (no LLM needed) ──────────────────────
# ─────────────────────────────────────────────────────────────────────────────

section("A1: Grouped bar — 2-year comparison (revenue categories)")

GROUPED_SPEC = {
    "chart_type": "grouped_bar",
    "title": "مقارنة الإيرادات 2023 و2024",
    "x_label": "الفئة",
    "y_label": "القيمة (مليون جنيه)",
    "x": ["إيرادات القروض", "إيرادات الرسوم", "إيرادات أخرى"],
    "series": {
        "2023": [605181, 18724, 17000],
        "2024": [948965, 28464, 7086],
    },
}

s = run_generator(GROUPED_SPEC)
check(s["chart_object"] is not None,       "chart_object produced")
if s["chart_object"]:
    fig = json.loads(s["chart_object"])
    traces = fig.get("data", [])
    check(len(traces) == 2,                 "2 traces (one per year)")
    check(traces[0]["name"] == "2023",      "First trace named '2023'")
    check(traces[1]["name"] == "2024",      "Second trace named '2024'")
    check(fig["layout"]["barmode"] == "group", "barmode = 'group'")
    # Colours
    check(traces[0]["marker"]["color"] == "#2E86AB", "2023 bar is blue (#2E86AB)")
    check(traces[1]["marker"]["color"] == "#E84855", "2024 bar is red  (#E84855)")


# ─────────────────────────────────────────────────────────────────────────────

section("A2: Simple bar chart")

BAR_SPEC = {
    "chart_type": "bar",
    "title": "إجمالي الأصول",
    "x_label": "السنة",
    "y_label": "مليار جنيه",
    "x": ["2021", "2022", "2023", "2024"],
    "y": [1200, 1450, 1700, 2100],
}

s2 = run_generator(BAR_SPEC)
check(s2["chart_object"] is not None,      "chart_object produced")
if s2["chart_object"]:
    fig2 = json.loads(s2["chart_object"])
    check(len(fig2["data"]) == 1,           "Single trace")
    check(fig2["data"][0]["type"] == "bar", "Trace type is 'bar'")


# ─────────────────────────────────────────────────────────────────────────────

section("A3: Line chart (trend over 5 years)")

LINE_SPEC = {
    "chart_type": "line",
    "title": "تطور صافي الربح",
    "x_label": "السنة",
    "y_label": "مليار جنيه",
    "x": ["2020", "2021", "2022", "2023", "2024"],
    "series": {
        "صافي الربح": [800, 950, 1100, 1300, 1600],
    },
}

s3 = run_generator(LINE_SPEC)
check(s3["chart_object"] is not None,      "chart_object produced")
if s3["chart_object"]:
    fig3 = json.loads(s3["chart_object"])
    check(fig3["data"][0]["type"] == "scatter", "Trace type is 'scatter' (line)")
    # Animation: initial trace uses "lines+markers"; final frame adds "+text"
    last_frame_mode = fig3["frames"][-1]["data"][0]["mode"]
    check(last_frame_mode == "lines+markers+text", "Mode = lines+markers+text (final frame)")


# ─────────────────────────────────────────────────────────────────────────────

section("A4: Pie / donut chart (composition)")

PIE_SPEC = {
    "chart_type": "pie",
    "title": "توزيع الإيرادات 2024",
    "labels": ["إيرادات القروض", "إيرادات الرسوم", "إيرادات أخرى"],
    "values": [948965, 28464, 7086],
}

s4 = run_generator(PIE_SPEC)
check(s4["chart_object"] is not None,      "chart_object produced")
if s4["chart_object"]:
    fig4 = json.loads(s4["chart_object"])
    check(fig4["data"][0]["type"] == "pie",  "Trace type is 'pie'")
    check(fig4["data"][0]["hole"] == 0.35,   "Donut hole = 0.35")


# ─────────────────────────────────────────────────────────────────────────────

section("A5: chart_type='none' → graceful skip")

NONE_SPEC = {"chart_type": "none"}
s5 = run_generator(NONE_SPEC)
check(s5["chart_object"] is None,          "chart_object is None for 'none' type")


# ─────────────────────────────────────────────────────────────────────────────

section("A6: Missing chart_spec → graceful skip")

s6 = chart_generator_node({})
check(s6["chart_object"] is None,          "chart_object is None when chart_spec absent")


# ─────────────────────────────────────────────────────────────────────────────

section("A7: Mismatched series lengths — auto pad / truncate")

MISMATCHED_SPEC = {
    "chart_type": "grouped_bar",
    "title": "test",
    "x": ["أ", "ب", "ج"],
    "series": {
        "2023": [100, 200],           # too short → should pad
        "2024": [300, 400, 500, 600], # too long  → should truncate
    },
}

s7 = run_generator(MISMATCHED_SPEC)
check(s7["chart_object"] is not None,      "chart_object produced despite mismatch")
if s7["chart_object"]:
    fig7 = json.loads(s7["chart_object"])
    for trace in fig7["data"]:
        check(len(trace["y"]) == 3,         f"Trace '{trace['name']}' has 3 y-values")


# ─────────────────────────────────────────────────────────────────────────────

section("A8: Non-numeric values in series → replaced with 0.0")

NON_NUMERIC_SPEC = {
    "chart_type": "grouped_bar",
    "title": "test",
    "x": ["أ", "ب", "ج"],
    "series": {
        "2023": [100, "N/A", 300],
        "2024": [150, None, 350],
    },
}

s8 = run_generator(NON_NUMERIC_SPEC)
check(s8["chart_object"] is not None,      "chart_object produced despite non-numeric")
if s8["chart_object"]:
    fig8 = json.loads(s8["chart_object"])
    trace_2023 = next(t for t in fig8["data"] if t["name"] == "2023")
    check(trace_2023["y"][1] == 0.0,        "N/A replaced with 0.0")


# ─────────────────────────────────────────────────────────────────────────────
# ── PART B: _parse_and_validate helper tests (LLM response parsing) ──────────
# ─────────────────────────────────────────────────────────────────────────────

section("B1: Parse clean JSON from LLM (no fences)")

CLEAN_RAW = '''{
  "chart_type": "grouped_bar",
  "title": "test",
  "x": ["A", "B"],
  "series": {"2023": [100, 200], "2024": [150, 250]}
}'''

spec_b1 = _parse_and_validate(CLEAN_RAW)
check(spec_b1["chart_type"] == "grouped_bar", "chart_type = grouped_bar")
check(spec_b1["series"]["2023"] == [100.0, 200.0], "series values correct")


section("B2: Parse JSON wrapped in ```json fences")

FENCED_RAW = '''```json
{"chart_type": "bar", "title": "t", "x": ["A", "B"], "y": [10, 20]}
```'''

spec_b2 = _parse_and_validate(FENCED_RAW)
check(spec_b2["chart_type"] == "bar",          "chart_type = bar")
check(spec_b2["y"] == [10.0, 20.0],            "y values correct")


section("B3: Malformed JSON → returns {chart_type: none}")

BAD_RAW = "Sorry, I cannot extract chart data from this text."
spec_b3 = _parse_and_validate(BAD_RAW)
check(spec_b3["chart_type"] == "none",         "Malformed → chart_type = none")


section("B4: LLM returns {chart_type: none} → respected")

NONE_RAW = '{"chart_type": "none"}'
spec_b4 = _parse_and_validate(NONE_RAW)
check(spec_b4["chart_type"] == "none",         "Explicit none → chart_type = none")


section("B5: pie spec validated correctly")

PIE_RAW = '''{
  "chart_type": "pie",
  "title": "توزيع",
  "labels": ["أ", "ب", "ج"],
  "values": [300, 500, 200]
}'''

spec_b5 = _parse_and_validate(PIE_RAW)
check(spec_b5["chart_type"] == "pie",          "chart_type = pie")
check(len(spec_b5["values"]) == 3,             "3 values parsed")
check(spec_b5["values"][1] == 500.0,           "second value = 500.0")


# ─────────────────────────────────────────────────────────────────────────────
# Summary
# ─────────────────────────────────────────────────────────────────────────────

print(f"\n{'═' * 60}")
total = _PASS + _FAIL
print(f"  Results: {_PASS}/{total} tests passed", end="")
if _FAIL == 0:
    print("  🎉 ALL TESTS PASSED")
else:
    print(f"\n  ⚠️  {_FAIL} test(s) FAILED")
print("═" * 60)

sys.exit(0 if _FAIL == 0 else 1)
