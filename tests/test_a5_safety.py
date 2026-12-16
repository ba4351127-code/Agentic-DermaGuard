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
            "feature_evidence": {"available": True},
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


@pytest.mark.parametrize(
    "agent,field,value,expected",
    [
        (
            "diagnosis", "confidence", 0.99,
            "CONFIDENCE_PROBABILITY_MISMATCH"
        ),
        (
            "diagnosis", "confidence", True,
            "INVALID_DIAGNOSIS_CONFIDENCE"
        ),
        (
            "lesion", "suspicion_score", False,
            "INVALID_LESION_SCORE"
        ),
        (
            "lesion", "reliability_flags", None,
            "INVALID_RELIABILITY_FLAGS"
        ),
        (
            "lesion", "conflict_flags", {},
            "INVALID_LESION_CONFLICT_FLAGS"
        ),
        (
            "context", "invalid_field_flags", ["age"],
            "CONTEXT_FIELDS_INVALID"
        ),
        (
            "context", "conflict_flags", {},
            "INVALID_CONTEXT_CONFLICT_FLAGS"
        ),
        (
            "lesion", "feature_evidence", {"available": False},
            "LESION_EVIDENCE_UNAVAILABLE"
        ),
        (
            "lesion", "feature_evidence", None,
            "LESION_EVIDENCE_UNAVAILABLE"
        ),
    ],
)
def test_additional_safety_conditions(
    valid_inputs, agent, field, value, expected
):
    valid_inputs[agent][field] = value

    result = review_safety(**valid_inputs)

    assert result["veto_auto_triage"] is True
    assert result["safety_flag"] == "SAFETY_FLAG"
    assert expected in result["triggers"]
