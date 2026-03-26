"""Chart Generator Node — full multi-type Plotly chart renderer.

Reads ``state["chart_spec"]`` (produced by data_extractor_node) and
generates a Plotly figure serialised to JSON in ``state["chart_object"]``.

Supported chart types (matching data_extractor_node output):
  • grouped_bar — multi-year / multi-series grouped bars (most common)
  • bar         — single-series bar chart
  • line        — multi-series trend line
  • pie         — donut/pie composition chart
  • none        — no chart; set chart_object = None and continue
"""

from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)

# ─── Colour palette ──────────────────────────────────────────────────────────

# One distinct colour per series/year — first two match the user's spec
SERIES_COLORS = [
    "#2E86AB",  # blue  — 2023
    "#E84855",  # red   — 2024
    "#3BB273",  # green — 2025
    "#F18F01",  # orange
    "#7B2D8B",  # purple
    "#F4A261",  # sandy orange
    "#264653",  # dark teal
]

# ─── Shared layout defaults ──────────────────────────────────────────────────

_LAYOUT_BASE = dict(
    plot_bgcolor="rgba(0,0,0,0)",
    paper_bgcolor="rgba(0,0,0,0)",
    font=dict(family="Cairo, Arial, sans-serif", size=12),
)


# ─── Main node ───────────────────────────────────────────────────────────────


def chart_generator_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """LangGraph node: generate a Plotly chart from ``state["chart_spec"]``.

    Sets ``state["chart_object"]`` to a Plotly JSON string, or ``None`` if
    no chart can be produced.

    Args:
        state: The shared AgentState dictionary.

    Returns:
        Updated state with ``chart_object`` set.
    """
    spec = state.get("chart_spec") or {}
    chart_type: str = spec.get("chart_type", "none").lower()

    if chart_type == "none" or not spec:
        logger.info("Chart generator: chart_type='none' — skipping.")
        state["chart_object"] = None
        return state

    try:
        import plotly.graph_objects as go  # noqa: PLC0415
    except ImportError:
        logger.error("Plotly is not installed — run: pip install plotly>=5.0.0")
        state["chart_object"] = None
        return state

    try:
        if chart_type == "grouped_bar":
            fig = _make_grouped_bar(spec, go)
        elif chart_type == "bar":
            fig = _make_bar(spec, go)
        elif chart_type == "line":
            fig = _make_line(spec, go)
        elif chart_type == "pie":
            fig = _make_pie(spec, go)
        else:
            logger.warning(
                "Chart generator: unknown chart_type '%s' — defaulting to grouped_bar.",
                chart_type,
            )
            fig = _make_grouped_bar(spec, go)

        state["chart_object"] = fig.to_json()
        logger.info(
            "Chart generator: produced '%s' chart (%d series).",
            chart_type,
            len(spec.get("series", spec.get("y", []))) if isinstance(
                spec.get("series", spec.get("y", [])), (dict, list)
            ) else 1,
        )

    except Exception as exc:  # noqa: BLE001
        logger.error("Chart generator failed: %s", exc, exc_info=True)
        state["chart_object"] = None

    return state


# ─── Chart builders ─────────────────────────────────────────────────────────


def _make_grouped_bar(spec: dict, go) -> "go.Figure":
    """Grouped bar chart — one bar group per category, coloured by year/series."""
    x_categories = spec.get("x", [])
    series: Dict[str, list] = spec.get("series", {})
    title = spec.get("title", "مخطط مقارنة")
    x_label = spec.get("x_label", "الفئة")
    y_label = spec.get("y_label", "القيمة")

    traces = []
    for idx, (series_name, values) in enumerate(series.items()):
        vals = [v if isinstance(v, (int, float)) and v == v else 0.0
                for v in (values or [])][:len(x_categories)]
        vals += [0.0] * (len(x_categories) - len(vals))  # pad if short
        colour = SERIES_COLORS[idx % len(SERIES_COLORS)]
        traces.append(go.Bar(
            name=str(series_name),
            x=x_categories,
            y=vals,
            marker_color=colour,
            text=[_fmt(v) for v in vals],
            textposition="outside",
        ))

    fig = go.Figure(data=traces)
    fig.update_layout(
        barmode="group",
        title=dict(text=title, font=dict(size=16)),
        xaxis=dict(
            title=x_label,
            tickangle=-20,
            automargin=True,
        ),
        yaxis=dict(
            title=y_label,
            tickformat=",",
            automargin=True,
        ),
        legend=dict(
            title="السنة",
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1,
        ),
        margin=dict(t=90, b=80, l=70, r=40),
        **_LAYOUT_BASE,
    )
    return fig


def _make_bar(spec: dict, go) -> "go.Figure":
    """Simple single-series bar chart."""
    x = spec.get("x", [])
    raw_y = spec.get("y", [])
    y = [v if isinstance(v, (int, float)) and v == v else 0.0
         for v in (raw_y or [])][:len(x)]
    y += [0.0] * (len(x) - len(y))
    title = spec.get("title", "مخطط")
    x_label = spec.get("x_label", "")
    y_label = spec.get("y_label", "")

    fig = go.Figure(go.Bar(
        x=x,
        y=y,
        marker_color=SERIES_COLORS[0],
        text=[_fmt(v) for v in y],
        textposition="outside",
    ))
    fig.update_layout(
        title=dict(text=title, font=dict(size=16)),
        xaxis_title=x_label,
        yaxis=dict(title=y_label, tickformat=","),
        margin=dict(t=80, b=60, l=60, r=40),
        **_LAYOUT_BASE,
    )
    return fig


def _make_line(spec: dict, go) -> "go.Figure":
    """Multi-series line chart for trends."""
    x = spec.get("x", [])
    series: Dict[str, list] = spec.get("series", {})
    title = spec.get("title", "اتجاه")
    x_label = spec.get("x_label", "السنة")
    y_label = spec.get("y_label", "القيمة")

    traces = []
    for idx, (series_name, values) in enumerate(series.items()):
        vals = [v if isinstance(v, (int, float)) and v == v else 0.0
                for v in (values or [])][:len(x)]
        vals += [0.0] * (len(x) - len(vals))  # pad if short
        colour = SERIES_COLORS[idx % len(SERIES_COLORS)]
        traces.append(go.Scatter(
            name=str(series_name),
            x=x,
            y=vals,
            mode="lines+markers+text",
            text=[_fmt(v) for v in vals],
            textposition="top center",
            line=dict(color=colour, width=2.5),
            marker=dict(size=8, color=colour),
        ))

    fig = go.Figure(data=traces)
    fig.update_layout(
        title=dict(text=title, font=dict(size=16)),
        xaxis_title=x_label,
        yaxis=dict(title=y_label, tickformat=","),
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
        margin=dict(t=90, b=60, l=70, r=40),
        **_LAYOUT_BASE,
    )
    return fig


def _make_pie(spec: dict, go) -> "go.Figure":
    """Donut/pie chart for composition questions."""
    labels = spec.get("labels", [])
    raw_vals = spec.get("values", [])
    values = [v if isinstance(v, (int, float)) and v == v else 0.0
              for v in (raw_vals or [])][:len(labels)]
    values += [0.0] * (len(labels) - len(values))
    title = spec.get("title", "توزيع")

    fig = go.Figure(go.Pie(
        labels=labels,
        values=values,
        hole=0.35,           # donut style
        marker=dict(colors=SERIES_COLORS[: len(labels)]),
        textinfo="label+percent+value",
        hovertemplate="%{label}: %{value:,.0f}<extra></extra>",
    ))
    fig.update_layout(
        title=dict(text=title, font=dict(size=16)),
        showlegend=True,
        margin=dict(t=80, b=40, l=40, r=40),
        **_LAYOUT_BASE,
    )
    return fig


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _fmt(v: float) -> str:
    """Format a number with thousands separator for bar/line labels."""
    if v >= 1_000:
        return f"{v:,.0f}"
    return f"{v:g}"
