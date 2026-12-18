import pytest

from backend.agents.a6_coordinator import coordinate
from backend.config import Settings


@pytest.fixture
def valid_inputs():
    return {
        "quality": {"quality_status": "PASS"},
        "diagnosis": {
            "predicted_class": "nv",
            "confidence": 0.94,
        },
        "lesion": {
            "suspicion_score": 0.2,
            "feature_evidence": {"available": True},
        },
        "context": {
            "missing_field_flags": [],
        },
        "safety": {
            "safety_flag": "CLEAR",
            "veto_auto_triage": False,
        },
        "config": Settings(0.9, 0.8, 10000000),
    }


def test_configured_policy(valid_inputs):
    result = coordinate(**valid_inputs)
    assert result["triage_decision"] == "AUTO_TRIAGE"


@pytest.mark.parametrize(
    "agent,field,value,expected",
    [
        ("quality", "quality_status", "FAIL", "RE_IMAGE"),
        ("quality", "quality_status", "UNKNOWN", "REFER"),
        ("safety", "veto_auto_triage", True, "REFER"),
        ("safety", "veto_auto_triage", None, "REFER"),
        ("safety", "veto_auto_triage", 0, "REFER"),
        ("safety", "safety_flag", "UNKNOWN", "REFER"),
        ("diagnosis", "confidence", True, "REFER"),
        ("diagnosis", "confidence", 0.5, "REFER"),
        ("diagnosis", "confidence", float("nan"), "REFER"),
        ("lesion", "suspicion_score", 0.9, "REFER"),
        ("lesion", "suspicion_score", False, "REFER"),
        ("lesion", "feature_evidence", {}, "REFER"),
        ("lesion", "feature_evidence", {"available": False}, "REFER"),
    ],
)
def test_safety_conditions(
    valid_inputs, agent, field, value, expected
):
    valid_inputs[agent][field] = value

    result = coordinate(**valid_inputs)

    assert result["triage_decision"] == expected


@pytest.mark.parametrize(
    "config",
    [
        Settings(None, 0.8, 10000000),
        Settings(0.9, None, 10000000),
        Settings(None, None, 10000000),
    ],
)
def test_unset_thresholds(valid_inputs, config):
    valid_inputs["config"] = config

    result = coordinate(**valid_inputs)

    assert result["triage_decision"] == "REFER"


def test_invalid_prediction(valid_inputs):
    valid_inputs["diagnosis"]["predicted_class"] = "unknown"

    with pytest.raises(ValueError):
        coordinate(**valid_inputs)
