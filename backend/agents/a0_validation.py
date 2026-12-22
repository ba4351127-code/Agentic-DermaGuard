"""A0 validation adapter for the DermaGuard pipeline."""

import os
from pathlib import Path
from threading import Lock

from backend.agents.skin_validation_agent import SkinValidationAgent

ROOT = Path(__file__).resolve().parents[2]

_agent = None
_agent_lock = Lock()


def _get_agent():
    global _agent

    with _agent_lock:
        if _agent is None:
            model_dir = Path(
                os.environ.get(
                    "A0_MODEL_DIR",
                    str(ROOT / "models" / "a0")
                )
            ).expanduser()
            if not model_dir.is_absolute():
                model_dir = ROOT / model_dir

            _agent = SkinValidationAgent(str(model_dir))

    return _agent


def run_agent(image_bytes, metadata=None):
    result = _get_agent().validate(image_bytes)

    return {
        **result,
        "agent_id": "A0",
    }
