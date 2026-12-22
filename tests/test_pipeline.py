from unittest.mock import patch

import pytest

from backend.pipeline import pipeline, AgentProcessingError
from backend.config import Settings, CLASS_CODES
from backend.agents.a5_safety import review_safety
from backend.agents.a6_coordinator import coordinate


@pytest.fixture
def agent_outputs():
    return {
        "A0": {
            "agent_id": "A0",
            "status": "VALID",
            "valid": True,
            "reason_code": "OK",
        },
        "A1": {
            "agent_id": "A1",
            "quality_status": "PASS",
            "quality_score": 1.0,
            "issues": [],
            "reasons": [],
        },
        "A2": {
            "agent_id": "A2",
            "predicted_class": "nv",
            "confidence": 0.94,
            "class_probabilities": {
                code: 0.94 if code == "nv" else 0.01
                for code in CLASS_CODES
            },
        },
        "A3": {
            "agent_id": "A3",
            "suspicion_score": 0.2,
            "feature_evidence": {"available": True},
            "reliability_flags": [],
            "conflict_flags": [],
        },
    }


def test_a0_rejection():
    invalid = {
        "agent_id": "A0",
        "status": "INVALID",
        "valid": False,
        "reason_code": "NOT_DERMOSCOPIC",
        "reason": "Invalid image",
    }

    with patch(
        "backend.pipeline._run_module_agent",
        return_value=invalid,
    ) as mock:
        result = pipeline.predict(b"mock", "test", {})

        assert result["decision"] == "INVALID_INPUT"
        assert result["prediction"] is None
        assert result["confidence"] is None
        assert set(result["agents"]) == {"A0"}
        assert mock.call_count == 1


def test_a0_processing_error():
    with patch(
        "backend.pipeline._run_module_agent",
        return_value={"status": "ERROR"},
    ) as mock:
        with pytest.raises(AgentProcessingError):
            pipeline.predict(b"mock", "test", {})

        assert mock.call_count == 1


def test_a1_early_exit(agent_outputs):
    agent_outputs["A1"]["quality_status"] = "FAIL"
    agent_outputs["A1"]["issues"] = ["blurry"]
    agent_outputs["A1"]["reasons"] = ["Image is blurry"]

    with patch(
        "backend.pipeline._run_module_agent",
        side_effect=[
            agent_outputs["A0"],
            agent_outputs["A1"],
        ],
    ) as mock:
        result = pipeline.predict(b"mock", "test", {})

        assert result["decision"] == "RE_IMAGE"
        assert result["prediction"] is None
        assert set(result["agents"]) == {"A0", "A1"}
        assert mock.call_count == 2


def test_a1_processing_error(agent_outputs):
    agent_outputs["A1"]["quality_status"] = "FAIL"
    agent_outputs["A1"]["issues"] = ["processing_error"]

    with patch(
        "backend.pipeline._run_module_agent",
        side_effect=[
            agent_outputs["A0"],
            agent_outputs["A1"],
        ],
    ):
        with pytest.raises(AgentProcessingError):
            pipeline.predict(b"mock", "test", {})


@pytest.mark.parametrize("evidence_available", [True, False])
def test_complete_pipeline(agent_outputs, evidence_available):
    agent_outputs["A3"]["feature_evidence"]["available"] = (
        evidence_available
    )

    config = Settings(None, None, 10000000)

    with patch(
        "backend.pipeline._run_module_agent",
        side_effect=list(agent_outputs.values()),
    ) as mock, patch(
        "backend.pipeline.review_safety",
        side_effect=lambda *args: review_safety(
            *args, config=config
        ),
    ), patch(
        "backend.pipeline.coordinate",
        side_effect=lambda *args: coordinate(
            *args, config=config
        ),
    ):
        result = pipeline.predict(
            b"mock",
            "test",
            {
                "age": 45,
                "sex": "male",
                "lesion_location": "back",
            },
        )

        assert mock.call_count == 4
        assert set(result["agents"]) == {
            "A0", "A1", "A2", "A3", "A4", "A5", "A6"
        }
        assert result["prediction"] == "nv"
        assert result["confidence"] == 0.94
        assert result["decision"] == "REFER"
        assert result["agents"]["A5"]["veto_auto_triage"] is True

        if not evidence_available:
            assert "LESION_EVIDENCE_UNAVAILABLE" in (
                result["agents"]["A5"]["triggers"]
            )
