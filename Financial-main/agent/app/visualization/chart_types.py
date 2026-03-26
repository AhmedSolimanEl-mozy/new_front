"""Chart type selection logic based on data shape and characteristics."""

from __future__ import annotations

import re


def choose_chart_type(data_points: list) -> str:
    """Choose the most appropriate chart type based on the data points.

    Rules (evaluated in priority order):
    1. Labels that look like 4-digit years → "line"  (time series)
    2. 2–10 categories                    → "bar"
    3. Values summing near 100             → "pie"   (percentage breakdown)
    4. Default                             → "bar"

    Args:
        data_points: List of dicts with "label" and "value" keys.

    Returns:
        One of "bar", "line", or "pie".
    """
    if not data_points:
        return "bar"

    labels = [str(dp.get("label", "")) for dp in data_points]
    values = [float(dp.get("value", 0)) for dp in data_points]
    n = len(data_points)

    # Rule 1: Year labels → line chart (temporal trend)
    year_pattern = re.compile(r"^\d{4}$")
    if all(year_pattern.match(lbl) for lbl in labels):
        return "line"

    # Rule 2: Exactly 2 values that precisely represent a 100% split → pie
    # (e.g., market share 60%/40%).  Require values strictly in [0, 100] and
    # sum within 0.1 of 100 to avoid false positives on financial figures.
    if n == 2:
        total = sum(values)
        if abs(total - 100.0) <= 0.1 and all(0.0 <= v <= 100.0 for v in values):
            return "pie"

    # Default: bar works universally for 2–10 categories
    return "bar"

