"""A2 adapter for the DermaGuard pipeline."""

import os
from threading import Lock

from backend.agents.diagnosis_agent import DiagnosisAgent

_agent = None
_agent_lock = Lock()


def _get_agent():
    global _agent

    with _agent_lock:
        if _agent is None:
            _agent = DiagnosisAgent(
                os.environ.get("A2_MODEL_DIR", "models/a2")
            )

    return _agent


def run_agent(image_bytes, metadata=None):
    result = _get_agent().predict(image_bytes)

    return {
        "agent_id": "A2",
        "predicted_class": result["pred"],
        "confidence": result["conf"],
        "class_probabilities": result["probs"],
        "margin": result["margin"],
        "top3": result["top3"],
        "model_version": result["model_version"],
    }
