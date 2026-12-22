from collections.abc import Mapping
from math import isfinite
from typing import Any

from backend.config import CLASS_CODES, Settings, settings


def _valid_probability(value):
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(float(value))
        and 0.0 <= float(value) <= 1.0
    )


def coordinate(
    quality: Mapping[str, Any],
    diagnosis: Mapping[str, Any],
    lesion: Mapping[str, Any],
    context: Mapping[str, Any],
    safety: Mapping[str, Any],
    config: Settings = settings,
) -> dict[str, Any]:

    """Apply conservative and traceable triage rules."""

    prediction = diagnosis.get("predicted_class")

    if prediction not in CLASS_CODES:
        raise ValueError(
            "A2 must return a valid predicted_class."
        )

    confidence = diagnosis.get("confidence")
    confidence_is_valid = _valid_probability(confidence)

    quality_status = str(
        quality.get("quality_status", "")
    ).upper()

    safety_clear = (
        isinstance(safety, Mapping)
        and safety.get("safety_flag") == "CLEAR"
        and safety.get("veto_auto_triage") is False
    )

    lesion_score = lesion.get("suspicion_score")
    lesion_score_valid = _valid_probability(lesion_score)

    evidence = lesion.get("feature_evidence")

    evidence_available = (
        isinstance(evidence, Mapping)
        and evidence.get("available") is True
    )

    rationale = [
        f"A1 image quality: {quality_status or 'UNKNOWN'}.",
        f"A2 prediction: {prediction}.",
        f"A5 safety cleared: {safety_clear}.",
    ]

    if confidence_is_valid:
        rationale.append(
            f"A2 confidence: {float(confidence):.3f}."
        )
    else:
        rationale.append("A2 confidence is invalid.")

    missing_context = context.get("missing_field_flags", [])

    if isinstance(missing_context, list) and missing_context:
        rationale.append(
            "A4 context fields missing: "
            + ", ".join(map(str, missing_context))
        )

    if lesion_score_valid:
        rationale.append(
            f"A3 suspicion score: {float(lesion_score):.3f}."
        )

    if quality_status == "FAIL":
        decision = "RE_IMAGE"
        reason = "A1 image quality failed."

    elif quality_status != "PASS":
        decision = "REFER"
        reason = "Image quality is unknown."

    elif not safety_clear:
        decision = "REFER"
        reason = "A5 safety clearance is missing or vetoed."

    elif not evidence_available:
        decision = "REFER"
        reason = "A3 lesion evidence is unavailable."

    elif not lesion_score_valid:
        decision = "REFER"
        reason = "A3 lesion score is invalid."

    elif not confidence_is_valid:
        decision = "REFER"
        reason = "A2 confidence is invalid."

    elif not _valid_probability(
        config.auto_triage_min_confidence
    ):
        decision = "REFER"
        reason = "Confidence threshold is unset or invalid."

    elif not _valid_probability(
        config.lesion_refer_threshold
    ):
        decision = "REFER"
        reason = "Lesion threshold is unset or invalid."

    elif float(lesion_score) >= config.lesion_refer_threshold:
        decision = "REFER"
        reason = "Lesion review threshold reached."

    elif float(confidence) < config.auto_triage_min_confidence:
        decision = "REFER"
        reason = "Confidence is below the configured threshold."

    else:
        decision = "AUTO_TRIAGE"
        reason = "Configured prototype safety checks passed."

    rationale.append(f"Policy: {reason}")

    return {
        "agent_id": "A6",
        "predicted_label": prediction,
        "triage_decision": decision,
        "rationale": rationale,
    }
