"""Visualization intent detection — keyword heuristic, no LLM call.

Covers both English and Arabic trigger words, including comparison phrases
that strongly imply a chart is wanted even if the word 'chart' is absent.
"""

from __future__ import annotations

# English visualization trigger keywords
_EN_TRIGGERS = {
    "chart",
    "plot",
    "graph",
    "visualize",
    "visualise",
    "visualization",
    "visualisation",
    "comparison",
    "compare",
    "trend",
    "distribution",
    "histogram",
    "scatter",
    "pie",
    "bar chart",
    "line chart",
    "draw",
    "show me",
}

# Arabic visualization trigger keywords (broad coverage)
_AR_TRIGGERS = {
    # Basic chart words
    "رسم",
    "مخطط",
    "بياني",
    "اتجاه",
    "توزيع",
    "رسم بياني",
    "ارسم",
    "ارسم لي",
    "رسم لي",
    "وضح بيانياً",
    "أظهر",
    "أظهر لي",
    # Comparison — very common in financial queries
    "مقارنة",
    "قارن",
    "قارن بين",
    "مقارنة بين",
    "مخطط مقارنة",
    # Chart style adjectives
    "بالأعمدة",
    "عمودي",
    "خطي",
    "دائري",
    # Distribution / trend
    "اتجاه",
    "تطور",
    "نمو",
    # Action phrases
    "وضح",
    "أظهر لي",
    "بيّن",
}

# Combined set for O(1) lookup — all stored in lowercase
_ALL_TRIGGERS: set[str] = {kw.lower() for kw in _EN_TRIGGERS | _AR_TRIGGERS}


def detect_visualization_intent(query: str) -> bool:
    """Detect whether a user query requests a chart or visualization.

    Uses a keyword heuristic approach (no LLM call) over both English and
    Arabic trigger words.

    Args:
        query: The raw user query string.

    Returns:
        True if a visualization is requested, False otherwise.
    """
    if not query:
        return False

    q_lower = query.lower()

    for trigger in _ALL_TRIGGERS:
        if trigger in q_lower:
            return True

    return False
