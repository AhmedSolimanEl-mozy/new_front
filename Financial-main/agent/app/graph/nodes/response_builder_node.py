"""Response Builder Node — assembles the final response dict from state."""

from __future__ import annotations

import logging
from typing import Any, Dict

logger = logging.getLogger(__name__)


def response_builder_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """LangGraph node: build the final structured response from state.

    Always includes the text ``answer``.  Only includes ``chart_data``
    when a serialized Plotly chart is present in ``state["chart_object"]``.

    Args:
        state: The shared AgentState dictionary.

    Returns:
        Updated state with ``final_response`` set.
    """
    answer: str = state.get("answer", "")
    chart_object = state.get("chart_object")  # Plotly JSON string or None

    final_response: Dict[str, Any] = {"answer": answer}

    if chart_object:
        final_response["chart_data"] = chart_object
        logger.info("Response builder: chart included in final response.")
    else:
        logger.info("Response builder: text-only response (no chart).")

    state["final_response"] = final_response
    return state
