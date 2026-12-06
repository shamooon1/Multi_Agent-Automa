"""Gemini model fallback chain shared by the planner, worker and reviewer.

``GEMINI_FALLBACK_MODELS`` (comma-separated) lists models to try, in order,
when the primary model call fails (quota exhausted, model unavailable,
transient 5xx). Without the variable the primary model is used alone.
"""

import os
from typing import Any, Callable, List


def fallback_models(primary: str) -> List[str]:
    raw = os.getenv("GEMINI_FALLBACK_MODELS", "")
    models: List[str] = []
    for item in raw.split(","):
        name = item.strip()
        if name and name != primary and name not in models:
            models.append(name)
    return models


def with_model_fallbacks(primary: str, build: Callable[[str], Any]) -> Any:
    """Return ``build(primary)`` wrapped with fallbacks built from env.

    Fallback runnables are constructed before the primary so that the primary
    model is the most recent construction (tests inspect the last call).
    """

    fallbacks = [build(name) for name in fallback_models(primary)]
    runnable = build(primary)
    if not fallbacks:
        return runnable
    return runnable.with_fallbacks(fallbacks)
