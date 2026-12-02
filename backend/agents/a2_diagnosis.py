"""A2 entry point expected by the pipeline: backend.agents.a2_diagnosis.run_agent"""
import os

from backend.agents.diagnosis_agent import DiagnosisAgent

_agent = None


def _get_agent():
    global _agent
    if _agent is None:
        _agent = DiagnosisAgent(os.environ.get("A2_MODEL_DIR", "models/a2"))
    return _agent


def run_agent(image_bytes, metadata=None):
    # metadata is accepted for interface compatibility; A2 is image-only
    return _get_agent().predict(image_bytes)
