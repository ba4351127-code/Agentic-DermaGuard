import pytest

from backend.agents.a5_safety import review_safety
from backend.config import CLASS_CODES, Settings


@pytest.fixture
def valid_inputs():
    probabilities = {code: 0.01 for code in CLASS_CODES}
    probabilities["nv"] = 0.94

    return {
        "quality": {"quality_status": "PASS"},
        "diagnosis": {
            "predicted_class": "nv",
            "confidence": 0.94,
            "class_probabilities": probabilities,
        },
        "lesion": {
            "suspicion_score": 0.2,
            "reliability_flags": [],
            "conflict_flags": [],
        },
        "context": {
            "status": "READY",
            "missing_field_flags": [],
            "conflict_flags": [],
        },
        "config": Settings(
            auto_triage_min_confidence=None,
            lesion_refer_threshold=0.8,
            max_image_bytes=10_000_000,
        ),
    }


def test_valid_inputs_return_clear(valid_inputs):
    result = review_safety(**valid_inputs)

    assert result["agent_id"] == "A5"
    assert result["safety_flag"] == "CLEAR"
    assert result["veto_auto_triage"] is False
    assert result["triggers"] == []


def test_failed_image_quality_vetoes_triage(valid_inputs):
    valid_inputs["quality"]["quality_status"] = "FAIL"

    result = review_safety(**valid_inputs)

    assert result["veto_auto_triage"] is True
    assert "IMAGE_QUALITY_FAIL" in result["triggers"]


def test_invalid_diagnosis_confidence_vetoes_triage(valid_inputs):
    valid_inputs["diagnosis"]["confidence"] = 1.5

    result = review_safety(**valid_inputs)

    assert result["veto_auto_triage"] is True
    assert "INVALID_DIAGNOSIS_CONFIDENCE" in result["triggers"]


def test_missing_context_is_recorded_without_veto(valid_inputs):
    valid_inputs["context"]["missing_field_flags"] = ["age", "sex"]

    result = review_safety(**valid_inputs)

    assert result["safety_flag"] == "CLEAR"
    assert result["veto_auto_triage"] is False
    assert "CONTEXT_FIELDS_MISSING" in result["triggers"]


def test_missing_agent_output_vetoes_triage(valid_inputs):
    valid_inputs["lesion"] = None

    result = review_safety(**valid_inputs)

    assert result["veto_auto_triage"] is True
    assert "A3_OUTPUT_MISSING" in result["triggers"]


def test_high_lesion_score_vetoes_triage(valid_inputs):
    valid_inputs["lesion"]["suspicion_score"] = 0.9

    result = review_safety(**valid_inputs)

    assert result["veto_auto_triage"] is True
    assert "LESION_REVIEW_THRESHOLD" in result["triggers"]
