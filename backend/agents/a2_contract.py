"""Normalization for A2's native output at integrated pipeline boundaries."""

from collections.abc import Mapping
from typing import Any


def normalize_a2_output(output: Mapping[str, Any]) -> dict[str, Any]:
    """Add pipeline aliases while preserving every native A2 field/value."""
    if not isinstance(output, Mapping):
        raise TypeError("A2 output must be a mapping.")
    required = {"pred", "conf", "margin", "top3", "probs", "model_version"}
    missing = required - output.keys()
    if missing:
        raise ValueError(f"A2 native output is missing fields: {', '.join(sorted(missing))}.")

    normalized = dict(output)
    normalized.update(
        {
            "agent_id": "A2",
            "predicted_class": output["pred"],
            "confidence": output["conf"],
            "class_probabilities": output["probs"],
        }
    )
    return normalized
