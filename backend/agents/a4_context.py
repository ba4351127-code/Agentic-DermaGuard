
from typing import Any


def analyze_context(
    age: int | None = None,
    sex: str | None = None,
    lesion_location: str | None = None,
) -> dict[str, Any]:
    """Validate supplied context and report missing fields.

    This agent records available metadata. It does not infer a
    diagnosis or calculate clinical risk from missing information.
    """
    values = {
        "age": age,
        "sex": sex,
        "lesion_location": lesion_location,
    }

    missing_fields = [
        name
        for name, value in values.items()
        if value is None
        or (isinstance(value, str) and not value.strip())
    ]

    invalid_fields = []

    if age is not None and (
        isinstance(age, bool)
        or not isinstance(age, int)
        or not 0 <= age <= 120
    ):
        invalid_fields.append("age")

    if sex is not None and (
        not isinstance(sex, str) or not sex.strip()
    ):
        if "sex" not in invalid_fields:
            invalid_fields.append("sex")

    if lesion_location is not None and (
        not isinstance(lesion_location, str)
        or not lesion_location.strip()
    ):
        if "lesion_location" not in invalid_fields:
            invalid_fields.append("lesion_location")

    return {
        "agent_id": "A4",
        "status": "READY",
        "context_evidence": [
            {"field": name, "value": value}
            for name, value in values.items()
            if value is not None
            and not (
                isinstance(value, str)
                and not value.strip()
            )
            and name not in invalid_fields
        ],
        "risk_indicator": "UNKNOWN",
        "missing_field_flags": missing_fields,
        "invalid_field_flags": invalid_fields,
        "conflict_flags": [],
    }
