"""A2 adapter for the DermaGuard pipeline."""

import os
from pathlib import Path
from threading import Lock

from backend.agents.diagnosis_agent import DiagnosisAgent

_agent = None
_agent_lock = Lock()
ROOT = Path(__file__).resolve().parents[2]


def _get_agent():
    global _agent

    with _agent_lock:
        if _agent is None:
            model_dir = Path(
                os.environ.get("A2_MODEL_DIR", str(ROOT / "models" / "a2"))
            ).expanduser()
            if not model_dir.is_absolute():
                model_dir = ROOT / model_dir
            _agent = DiagnosisAgent(
                str(model_dir)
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
