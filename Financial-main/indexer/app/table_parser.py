"""Semantic table parser — converts Markdown financial tables into
self-contained Arabic sentence chunks for high-precision vector search.

Each row is transformed into a rich, descriptive sentence so that
`nomic-embed-text` can match queries like "ما هو إجمالي الالتزامات؟"
directly to the row containing that value.
"""

from __future__ import annotations

import logging
import re
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ─── Page → Statement Type Mapping ──────────────────────────────────
# Based on NBE financial statements structure.  Extend as needed.

_PAGE_STATEMENT_MAP: Dict[int, Tuple[str, str]] = {
    3: ("balance_sheet", "قائمة المركز المالي"),
    4: ("income_statement", "قائمة الدخل"),
    5: ("comprehensive_income", "قائمة الدخل الشامل"),
    6: ("cash_flow", "قائمة التدفقات النقدية"),
    7: ("equity_changes", "قائمة التغيرات في حقوق الملكية"),
    8: ("profit_distribution", "مقترح توزيع الأرباح"),
}

# Known row labels for pages where VLM extraction missed them.
# These are in the exact row order as they appear in the PDF.
_PAGE_ROW_LABELS: Dict[int, List[str]] = {
    4: [
        "عائد القروض والإيرادات المشابهة",
        "تكلفة الودائع والتكاليف المشابهة",
        "صافي الدخل من العائد",
        "إيرادات الأتعاب والعمولات",
        "مصروفات الأتعاب والعمولات",
        "صافي الدخل من الأتعاب والعمولات",
        "توزيعات أرباح",
        "صافي دخل المتاجرة",
        "أرباح استثمارات مالية",
        "عبء الخسائر الائتمانية المتوقعة",
        "مصروفات عمومية وإدارية",
        "إيرادات تشغيل أخرى",
        "أرباح العام قبل ضرائب الدخل",
        "مصروفات ضرائب الدخل",
        "صافي أرباح العام",
        "نصيب السهم الأساسي / المخفض",
        "جنيه مصري",
    ],
}


def get_statement_info(page_number: int) -> Tuple[str, str]:
    """Return (statement_type_key, arabic_statement_name) for a page.

    Falls back to a generic label for unmapped pages.
    """
    return _PAGE_STATEMENT_MAP.get(
        page_number, ("financial_note", "الإيضاحات المتممة")
    )


def get_row_labels(page_number: int) -> Optional[List[str]]:
    """Return known row labels for a page, or None."""
    return _PAGE_ROW_LABELS.get(page_number)


# ─── Markdown Table Parser ──────────────────────────────────────────


def parse_markdown_table(
    markdown: str,
    page_number: int = 0,
) -> Tuple[List[str], List[Dict[str, Optional[str]]]]:
    """Parse a Markdown table into a list of row dictionaries.

    Handles the common NBE extraction issue where rows have MORE cells
    than headers (an unlabelled first column containing the row label).
    In that case, a "البيان" header is prepended.

    For pages with known row labels (_PAGE_ROW_LABELS), injects labels
    into rows that have all-null first columns.
    """
    lines = [ln.strip() for ln in markdown.strip().splitlines() if ln.strip()]

    if len(lines) < 3:
        return [], []

    def _split_row(line: str) -> List[str]:
        cells = line.strip("|").split("|")
        return [c.strip() for c in cells]

    headers = _split_row(lines[0])

    # Find the separator row
    sep_idx = 1
    for i, ln in enumerate(lines[1:], start=1):
        if re.match(r"^[\s|:\-]+$", ln):
            sep_idx = i
            break

    # ── Parse raw rows ──────────────────────────────────────────────
    raw_rows: List[List[str]] = []
    for line in lines[sep_idx + 1 :]:
        if re.match(r"^[\s|:\-]+$", line):
            continue
        raw_rows.append(_split_row(line))

    if not raw_rows:
        return headers, []

    # ── Detect column count mismatch ────────────────────────────────
    # If most data rows have more columns than the header, the first
    # column is an unlabelled "label" column — prepend a header.
    max_row_cols = max(len(r) for r in raw_rows)
    if max_row_cols > len(headers):
        headers = ["البيان"] + headers

    # ── Get known row labels if available ────────────────────────────
    known_labels = get_row_labels(page_number) if page_number > 0 else None

    # Check if we need to inject a label column because no label header
    # exists (e.g. page 4 where headers = [إيضاح, 2024, 2023] and
    # the note column is all-null — we need a "البيان" column).
    _has_label_col = any(h in _LABEL_HEADERS for h in headers)
    _inject_label_col = (
        not _has_label_col
        and known_labels is not None
        and len(known_labels) > 0
    )
    if _inject_label_col:
        headers = ["البيان"] + headers
        # Pad each raw row with a placeholder at position 0
        raw_rows = [[""] + r for r in raw_rows]

    # ── Build row dicts ─────────────────────────────────────────────
    rows: List[Dict[str, Optional[str]]] = []
    for row_idx, cells in enumerate(raw_rows):
        row: Dict[str, Optional[str]] = {}
        for j, header in enumerate(headers):
            value = cells[j].strip() if j < len(cells) else ""
            if value.lower() == "null" or value in ("", "-"):
                row[header] = None
            else:
                row[header] = value

        # If label column is null and we have known labels, inject one
        label_col = "البيان"
        if (
            known_labels
            and row_idx < len(known_labels)
            and label_col in row
            and row[label_col] is None
        ):
            row[label_col] = known_labels[row_idx]

        rows.append(row)

    return headers, rows


# ─── Self-Contained Sentence Builder ────────────────────────────────

# Common header patterns that represent the *label* column
_LABEL_HEADERS = {"البيان", "البند", "الوصف", "Statement"}

# Common header patterns for the note/reference column
_NOTE_HEADERS = {"إيضاح", "ملاحظة", "Note", "Ref"}


def _find_column(headers: List[str], candidates: set) -> Optional[str]:
    """Return the first header that matches any of the candidate names."""
    for h in headers:
        if h in candidates:
            return h
    return None


def _extract_year(header: str) -> Optional[str]:
    """Extract a 4-digit year from a column header like '31 ديسمبر 2024'."""
    m = re.search(r"(20\d{2})", header)
    return m.group(1) if m else None


def build_row_sentence(
    row: Dict[str, Optional[str]],
    headers: List[str],
    page_number: int,
) -> Optional[str]:
    """Build a rich Arabic sentence embedding a single table row.

    Returns ``None`` if the row has no meaningful data (e.g. section
    headers with all-null values).

    Example output::

        في قائمة المركز المالي، بند إجمالي الالتزامات يبلغ 7603734
        مليون جنيه مصري في عام 2024، ويبلغ 4936746 مليون جنيه مصري
        في عام 2023.
    """
    _, ar_statement = get_statement_info(page_number)

    # ── Identify special columns ──────────────────────────────────
    label_col = _find_column(headers, _LABEL_HEADERS)
    note_col = _find_column(headers, _NOTE_HEADERS)

    label = row.get(label_col) if label_col else None
    if not label:
        # Fall back to the first column as the label
        label = row.get(headers[0]) if headers else None
    if not label:
        return None

    # ── Collect year→value pairs ──────────────────────────────────
    year_values: List[Tuple[str, str]] = []
    for h in headers:
        if h == label_col or h == note_col:
            continue
        year = _extract_year(h)
        value = row.get(h)
        if value is not None and year:
            year_values.append((year, value))

    if not year_values:
        # Row has only a label and no numeric data (section header)
        return None

    # ── Compose the sentence ──────────────────────────────────────
    note_val = row.get(note_col) if note_col else None
    note_part = f" (إيضاح رقم ({note_val}))" if note_val else ""

    parts: List[str] = [f"في {ar_statement}، بند {label}{note_part}"]

    for i, (year, value) in enumerate(year_values):
        connector = "يبلغ" if i == 0 else "ويبلغ"
        parts.append(f"{connector} {value} مليون جنيه مصري في عام {year}")

    sentence = " ".join(parts) + "."
    return sentence
