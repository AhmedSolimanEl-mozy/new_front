"""Data Extractor Node — LLM-powered semantic chart spec generator.

This node makes a SECOND LLM call after the main synthesis, asking the LLM
to interpret the financial answer text and extract a structured chart
specification.  This replaces the previous regex / JSON-fence approach with
a semantically-aware extraction that:

  • Identifies what is being compared (categories, years, metrics).
  • Ignores years-as-labels, page numbers and footnotes.
  • Selects the most appropriate chart type automatically.
  • Returns a validated, ready-to-plot chart_spec dict.

The node is **async** so it can use the existing async LLM client chain.
LangGraph's ``ainvoke`` handles async nodes transparently.

chart_spec output format (stored in state["chart_spec"]):
  grouped_bar → {"chart_type", "title", "x_label", "y_label", "x", "series"}
  bar         → {"chart_type", "title", "x_label", "y_label", "x", "y"}
  line        → {"chart_type", "title", "x_label", "y_label", "x", "series"}
  pie         → {"chart_type", "title", "labels", "values"}
  none        → {"chart_type": "none"}
"""

from __future__ import annotations

import json
import logging
import os
import re
import textwrap
from datetime import datetime
from typing import Any, Dict

logger = logging.getLogger(__name__)


print("🔥 DATA EXTRACTOR NODE EXECUTED")
# ─── Trace file setup ────────────────────────────────────────────────────────

_TRACE_DIR = os.path.join("/app", "output")
try:
    os.makedirs(_TRACE_DIR, exist_ok=True)
except PermissionError:
    # Fallback for local test runs outside Docker (no /app mount)
    _TRACE_DIR = os.path.normpath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "output")
    )
    os.makedirs(_TRACE_DIR, exist_ok=True)
_TRACE_PATH = os.path.join(_TRACE_DIR, "tracing_viz.log")


def _trace(header: str, body: Any = "") -> None:
    """Write a labelled trace entry to both stdout and tracing_viz.log."""
    ts = datetime.now().strftime("%H:%M:%S.%f")[:-3]
    sep = "─" * 70
    lines = [
        f"\n{sep}",
        f"[{ts}] {header}",
        sep,
        str(body) if body != "" else "",
    ]
    block = "\n".join(lines)
    print(block)
    with open(_TRACE_PATH, "a", encoding="utf-8") as fh:
        fh.write(block + "\n")


def _trace_kv(**kwargs: Any) -> None:
    """Trace a set of key-value pairs."""
    lines = [f"  {k}: {v}" for k, v in kwargs.items()]
    _trace("KEY-VALUE PAIRS", "\n".join(lines))


# ─── Extraction prompt ───────────────────────────────────────────────────────

_EXTRACTION_SYSTEM = (
    "You are a data extraction specialist for financial chart generation. "
    "Output ONLY raw valid JSON — no markdown fences, no explanation."
)

_EXTRACTION_PROMPT_TEMPLATE = """\
Given this financial answer text:
---
{answer_text}
---

Original user question: "{user_question}"

Your job is to extract structured chart data and return ONLY a valid JSON object.

Rules:
0. EXPLICIT CHART TYPE — HIGHEST PRIORITY:
   If the user question contains ANY of the following words, you MUST use
   that chart_type exactly — do not override it with heuristics:
     Arabic line keywords  : خطي, مخطط خطي, خط بياني, رسم خطي
     Arabic bar keywords   : عمودي, أعمدة, شريطي, مخطط عمودي
     Arabic grouped keywords: مقارنة, جانب, متجمع
     Arabic pie keywords   : دائري, كعكة, نسبة, مخطط دائري
     English line keywords : line, trend, linear
     English bar keywords  : bar, column
     English pie keywords  : pie, donut
   Example: if the user wrote "خطي" → chart_type MUST be "line".
1. If no explicit chart type is given, identify what is being compared
   (categories, years, metrics) and pick automatically:
   - "grouped_bar" → comparing multiple metrics across 2+ named time periods
   - "bar"         → single metric across categories or time points
   - "line"        → trend data (any number of time points) WITHOUT an explicit
                     category comparison — OR when user requests it explicitly
   - "pie"         → composition/breakdown of a single total (e.g. "ما نسبة...")
2. Extract ONLY meaningful financial values — ignore years used as column headers,
   page numbers, footnotes, and row indexes.
3. For grouped_bar: "series" keys are the time periods (years/quarters);
   values are lists matching "x" categories exactly.
4. For line: "series" keys are the metric names; "x" values are the time labels
   (years, quarters, months) in order.  This applies even with only 2 time points
   when the user explicitly requests a line chart.
5. Category names ("x") should be in the same language as the answer text.
6. ALL numeric values must be raw numbers — no commas, no units.

Return EXACTLY one of these JSON structures (no other text):

For grouped_bar:
{{
  "chart_type": "grouped_bar",
  "title": "<chart title in answer language>",
  "x_label": "<category axis label>",
  "y_label": "<value axis label, e.g. Million EGP>",
  "x": ["Category1", "Category2"],
  "series": {{
    "2023": [value1, value2],
    "2024": [value1, value2]
  }}
}}

For bar:
{{
  "chart_type": "bar",
  "title": "<chart title>",
  "x_label": "<x axis label>",
  "y_label": "<y axis label>",
  "x": ["label1", "label2"],
  "y": [value1, value2]
}}

For line:
{{
  "chart_type": "line",
  "title": "<chart title>",
  "x_label": "<time axis label e.g. السنة>",
  "y_label": "<value label>",
  "x": ["2023", "2024"],
  "series": {{
    "MetricName1": [v1, v2],
    "MetricName2": [v1, v2]
  }}
}}

For pie:
{{
  "chart_type": "pie",
  "title": "<chart title>",
  "labels": ["Label1", "Label2"],
  "values": [value1, value2]
}}

If no chart-worthy structured data exists, return exactly:
{{"chart_type": "none"}}
"""


# ─── Main async node ─────────────────────────────────────────────────────────


async def data_extractor_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """LangGraph async node: call the LLM to extract a structured chart spec.

    Falls back to ``{"chart_type": "none"}`` on any error so the pipeline
    always continues gracefully.

    Args:
        state: The shared AgentState dictionary.

    Returns:
        Updated state with ``chart_spec`` set.
    """
    from ...llm_client import call_groq, call_gemini, call_huggingface, call_nvidia, call_ollama

    # ── Session header ────────────────────────────────────────────────────────
    _trace(
        "╔══ [DATA EXTRACTOR] SESSION START ══╗",
        f"Run at {datetime.now().isoformat()}",
    )

    answer_text: str = state.get("answer", "")
    user_question: str = state.get("query", "")

    # ── 1. INPUT STATE ────────────────────────────────────────────────────────
    _trace(
        "=== [DATA EXTRACTOR] INPUT STATE ===",
        f"QUERY   : {user_question}\n"
        f"ANSWER  :\n{textwrap.indent(answer_text[:800], '  ')}"
        + ("... [truncated]" if len(answer_text) > 800 else ""),
    )

    if not answer_text.strip():
        _trace("=== [DATA EXTRACTOR] EARLY EXIT ===", "Empty answer — returning chart_type=none")
        state["chart_spec"] = {"chart_type": "none"}
        state["data_points"] = []
        return state

    extraction_prompt = _EXTRACTION_PROMPT_TEMPLATE.format(
        answer_text=answer_text,
        user_question=user_question,
    )

    # ── 2. PROMPT SENT TO LLM ────────────────────────────────────────────────
    _trace(
        "=== [DATA EXTRACTOR] PROMPT SENT TO LLM ===",
        f"SYSTEM : {_EXTRACTION_SYSTEM}\n\nUSER PROMPT (first 600 chars):\n"
        + textwrap.indent(extraction_prompt[:600], "  ")
        + ("..." if len(extraction_prompt) > 600 else ""),
    )

    messages = [
        {"role": "system", "content": _EXTRACTION_SYSTEM},
        {"role": "user",   "content": extraction_prompt},
    ]

    raw = ""
    provider_used = "none"

    for caller, name in [
        (lambda m: call_groq(m, temperature=0.0, max_tokens=600),        "Groq"),
        (lambda m: call_gemini(m, temperature=0.0, max_tokens=600),      "Gemini"),
        (lambda m: call_huggingface(m, temperature=0.0, max_tokens=600), "HuggingFace"),
        (lambda m: call_nvidia(m, temperature=0.0, max_tokens=600),      "NVIDIA"),
    ]:
        try:
            raw = await caller(messages)
            if raw.strip():
                provider_used = name
                break
        except Exception as exc:
            _trace(f"[DATA EXTRACTOR] LLM PROVIDER FAILED: {name}", str(exc))
            logger.warning("Data extractor LLM (%s) failed: %s", name, exc)

    if not raw.strip():
        try:
            prompt_text = f"{_EXTRACTION_SYSTEM}\n\n{extraction_prompt}"
            raw = await call_ollama(prompt_text, temperature=0.0, max_tokens=600)
            if raw.strip():
                provider_used = "Ollama"
        except Exception as exc:
            _trace("[DATA EXTRACTOR] OLLAMA FALLBACK FAILED", str(exc))
            logger.warning("Data extractor Ollama failed: %s", exc)

    # ── 3. RAW LLM OUTPUT ────────────────────────────────────────────────────
    _trace(
        "=== [DATA EXTRACTOR] RAW LLM OUTPUT ===",
        f"Provider: {provider_used}\nRaw length: {len(raw)} chars\n\n{raw}",
    )

    # ── 4. PARSE ──────────────────────────────────────────────────────────────
    parsed_spec = _parse_json_only(raw)
    _trace(
        "=== [DATA EXTRACTOR] AFTER _parse_json_only() ===",
        f"parsed_spec = {json.dumps(parsed_spec, ensure_ascii=False, indent=2)}\n"
        f"chart_type KEY in parsed_spec   : {'chart_type' in parsed_spec}\n"
        f"'type' KEY in parsed_spec       : {'type' in parsed_spec}",
    )

    # ── 5. VALIDATE ───────────────────────────────────────────────────────────
    validated_spec = _validate_spec(parsed_spec)
    _trace(
        "=== [DATA EXTRACTOR] AFTER _validate_spec() ===",
        f"validated_spec = {json.dumps(validated_spec, ensure_ascii=False, indent=2)}\n"
        f"CHART TYPE : {validated_spec.get('chart_type', 'MISSING')}",
    )

    # ── 6. GUARD — invalid chart_type falls back to none gracefully ────────────
    valid_types = {"bar", "line", "pie", "grouped_bar", "none"}
    final_type = validated_spec.get("chart_type", "none")
    if final_type not in valid_types:
        _trace(
            "⚠️  INVALID chart_type — falling back to none",
            f"Got: '{final_type}'  Expected one of: {valid_types}",
        )
        logger.warning(
            "Data extractor: invalid chart_type '%s' — defaulting to none.",
            final_type,
        )
        validated_spec = {"chart_type": "none"}
        final_type = "none"

    # ── 7. FULL TRACE SUMMARY ─────────────────────────────────────────────────
    _trace(
        "=== FULL TRACE SUMMARY ===",
        f"query                : {user_question}\n"
        f"provider_used        : {provider_used}\n"
        f"raw_llm_output_len   : {len(raw)}\n"
        f"parsed_chart_type    : {parsed_spec.get('chart_type') or parsed_spec.get('type', 'N/A')}\n"
        f"validated_chart_type : {final_type}",
    )

    # ── 8. WRITE STATE ────────────────────────────────────────────────────────
    _trace(
        "=== [DATA EXTRACTOR] FINAL STATE WRITE ===",
        f"chart_spec: {json.dumps(validated_spec, ensure_ascii=False)}",
    )

    state["chart_spec"] = validated_spec
    state["data_points"] = _spec_to_data_points(validated_spec)

    logger.info(
        "Data extractor: chart_type=%s, provider=%s, raw_len=%d",
        final_type, provider_used, len(raw),
    )
    return state


# ─── Public parse-and-validate helper ───────────────────────────────────────
# Exposed as a single entry point used by tests and external callers.


def _parse_and_validate(raw: str) -> Dict[str, Any]:
    """Parse raw LLM output and validate into a canonical chart_spec.

    Combines ``_parse_json_only`` + ``_validate_spec`` in one call.
    Always returns a dict with at least ``{"chart_type": "none"}``.
    Never raises — safe to call from tests without mocking.
    """
    parsed = _parse_json_only(raw)
    return _validate_spec(parsed)


# ─── Parse helpers ────────────────────────────────────────────────────────────


def _parse_json_only(raw: str) -> Dict[str, Any]:
    """Strip fences and extract the first complete JSON object from LLM output."""
    text = re.sub(r"```(?:json)?|```", "", raw).strip()

    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, end_idx = decoder.raw_decode(text, i)
            if isinstance(obj, dict):
                _trace(
                    "[DATA EXTRACTOR] JSON found at offset",
                    f"offset={i}, end={end_idx}, keys={list(obj.keys())}",
                )
                return obj
        except json.JSONDecodeError:
            continue

    _trace(
        "⚠️  [DATA EXTRACTOR] JSON PARSE FAILED",
        f"Could not find a valid JSON object in raw output:\n{raw[:300]}",
    )
    logger.warning("Data extractor: could not parse LLM JSON response. raw=%s", raw[:200])
    return {"chart_type": "none"}


def _validate_spec(spec: Dict[str, Any]) -> Dict[str, Any]:
    """Light validation: ensure required keys exist and values are numeric.

    Accepts both 'chart_type' (extractor format) and 'type' (synthesis format).
    Returns the spec with fixups applied, or {"chart_type": "none"} if unworkable.
    """
    # Accept either key name; normalise to "chart_type"
    chart_type = spec.get("chart_type") or spec.get("type", "none")
    if not chart_type:
        chart_type = "none"
    spec["chart_type"] = chart_type  # normalise key

    _trace(
        "[DATA EXTRACTOR] _validate_spec — chart_type resolved",
        f"chart_type = '{chart_type}'  (keys in spec: {list(spec.keys())})",
    )

    if chart_type == "none":
        return {"chart_type": "none"}

    if chart_type in ("grouped_bar", "line"):
        x = spec.get("x", [])
        series = spec.get("series", {})
        if not x or not series:
            _trace(
                "⚠️  [DATA EXTRACTOR] VALIDATION FAILED — missing x or series",
                f"chart_type='{chart_type}', x={x}, series_keys={list(series.keys()) if series else '(empty)'}",
            )
            return {"chart_type": "none"}
        n = len(x)
        clean_series: Dict[str, list] = {}
        for label, values in series.items():
            if not isinstance(values, list):
                _trace(
                    f"⚠️  [DATA EXTRACTOR] series['{label}'] is not a list — skipping",
                    f"type={type(values).__name__}, value={values}",
                )
                continue
            floats = _to_floats(values, n)
            if sum(v for v in floats if v > 0) > 0:
                clean_series[str(label)] = floats
            else:
                _trace(
                    f"⚠️  [DATA EXTRACTOR] series['{label}'] dropped — all-zero or negative",
                    f"floats={floats}",
                )
        if not clean_series:
            _trace(
                "⚠️  [DATA EXTRACTOR] VALIDATION FAILED — no valid series after cleaning",
                "Returning chart_type=none",
            )
            return {"chart_type": "none"}
        spec["series"] = clean_series
        spec["x"] = [str(c) for c in x]
        _trace(
            f"[DATA EXTRACTOR] VALIDATION OK — {chart_type}",
            f"x={spec['x']}\nseries_keys={list(clean_series.keys())}",
        )
        return spec

    if chart_type == "bar":
        x = spec.get("x", [])
        y = spec.get("y", [])
        if not x or not y:
            _trace(
                "⚠️  [DATA EXTRACTOR] VALIDATION FAILED — bar missing x or y",
                f"x={x}, y={y}",
            )
            return {"chart_type": "none"}
        spec["y"] = _to_floats(y, len(x))
        spec["x"] = [str(c) for c in x]
        _trace("[DATA EXTRACTOR] VALIDATION OK — bar", f"x={spec['x']}, y={spec['y']}")
        return spec

    if chart_type == "pie":
        labels = spec.get("labels", [])
        values = spec.get("values", [])
        if not labels or not values:
            _trace(
                "⚠️  [DATA EXTRACTOR] VALIDATION FAILED — pie missing labels or values",
                f"labels={labels}, values={values}",
            )
            return {"chart_type": "none"}
        spec["values"] = _to_floats(values, len(labels))
        spec["labels"] = [str(l) for l in labels]
        _trace("[DATA EXTRACTOR] VALIDATION OK — pie", f"labels={spec['labels']}, values={spec['values']}")
        return spec

    # Unknown chart type
    _trace(
        "⚠️  [DATA EXTRACTOR] UNRECOGNISED chart_type — returning none",
        f"chart_type='{chart_type}'",
    )
    logger.warning("Data extractor: unrecognised chart_type '%s'", chart_type)
    return {"chart_type": "none"}


def _to_floats(values: list, expected_len: int) -> list:
    """Convert list items to float; replace non-numeric with 0.0; pad/trim."""
    result = []
    for v in values:
        try:
            f = float(str(v).replace(",", ""))
            result.append(f if f == f else 0.0)   # NaN guard
        except (ValueError, TypeError):
            result.append(0.0)
    if len(result) < expected_len:
        result += [0.0] * (expected_len - len(result))
    return result[:expected_len]


def _spec_to_data_points(spec: Dict[str, Any]) -> list:
    """Convert a chart_spec to a flat list of data_points for state."""
    ct = spec.get("chart_type", "none")
    if ct in ("grouped_bar", "line"):
        return [{"label": c} for c in spec.get("x", [])]
    if ct == "bar":
        return [{"label": c} for c in spec.get("x", [])]
    if ct == "pie":
        return [{"label": l} for l in spec.get("labels", [])]
    return []
