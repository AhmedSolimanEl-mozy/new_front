"""Intent Detector Node — determines whether the query needs a chart."""

from __future__ import annotations

import logging
from typing import Any, Dict

from ...visualization import detect_visualization_intent

logger = logging.getLogger(__name__)


def intent_detector_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """LangGraph node: detect visualization intent from the user query.

    Reads ``state["query"]``, calls ``detect_visualization_intent``, and
    stores the boolean result in ``state["needs_visualization"]``.

    Args:
        state: The shared AgentState dictionary.

    Returns:
        Updated state with ``needs_visualization`` set.
    """
    query = state.get("query", "")
    needs_viz = detect_visualization_intent(query)
    state["needs_visualization"] = needs_viz
    logger.info("Visualization intent detected: %s (query: %.60s…)", needs_viz, query)
    return state
