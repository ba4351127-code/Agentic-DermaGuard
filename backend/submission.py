"""Independent batch pipeline for competition CSV submissions.

This module does not call the live API or its AUTO_TRIAGE policy. A2 returns
calibrated probabilities; this layer consumes them as-is and never applies
temperature scaling a second time.
"""

import csv
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
from math import isfinite, isnan
from numbers import Real
from pathlib import Path
from uuid import uuid4
from typing import Any, Callable, Iterable, Mapping

from backend.agents.a2_contract import normalize_a2_output
from backend.agents.a1_quality import run_agent as run_a1
from backend.agents.a3_lesion import run_agent as run_a3
from backend.agents.a4_context import analyze_context
from backend.agents.a5_safety import review_safety
from backend.agents.a0_validation import run_agent as run_a0
from backend.agents.a2_diagnosis import _get_agent as get_a2_agent
from backend.config import CLASS_CODES, Settings, settings
from backend.submission_config import SubmissionConfig

logger = logging.getLogger(__name__)
CSV_HEADER = ("image_id", "predicted_label", "decision")
ALLOWED_DECISIONS = frozenset({"AUTO_TRIAGE", "REFER", "RE_IMAGE"})
OFFICIAL_ROW_COUNT = 200
NON_VETO_A5_TRIGGERS = frozenset({"CONTEXT_FIELDS_MISSING"})


class SubmissionBlockedError(RuntimeError):
    """Raised when validation or fallback conditions prevent submission."""

    def __init__(self, message: str, summary: dict[str, Any] | None = None):
        super().__init__(message)
        self.summary = summary


class ModelInitializationError(RuntimeError):
    """A2 could not be initialized; this is not an image inference fallback."""


@dataclass(frozen=True)
class SubmissionRow:
    image_id: str
    predicted_label: str
    decision: str
    fallback_kind: str | None = None
    a1_status: str | None = None
    a5_veto: bool = False
    a5_triggers: tuple[str, ...] = ()
    missing_context_fields: tuple[str, ...] = ()
    a0_status: str | None = None
    a0_error: bool = False
    a0_reason_code: str | None = None
    a3_processing_error: bool = False
    safety_execution_error: bool = False
    confidence: float | None = None
    margin: float | None = None

    def csv_values(self) -> dict[str, str]:
        return {
            "image_id": self.image_id,
            "predicted_label": self.predicted_label,
            "decision": self.decision,
        }


def read_official_ids(records_csv: str | Path) -> list[str]:
    return [image_id for image_id, _ in read_submission_records(records_csv, official=True)]


def read_submission_records(
    records_csv: str | Path, *, official: bool
) -> list[tuple[str, dict[str, str]]]:
    with Path(records_csv).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or "image_id" not in reader.fieldnames:
            raise ValueError("records.csv must contain an image_id column.")
        records = [dict(row) for row in reader]
    ids = [(row.get("image_id") or "") for row in records]
    if any(not image_id.strip() for image_id in ids):
        raise ValueError("records.csv contains a blank image_id.")
    if len(ids) != len(set(ids)):
        raise ValueError("records.csv contains duplicate image_id values.")
    if official and len(ids) != OFFICIAL_ROW_COUNT:
        raise ValueError(
            f"An official run requires exactly {OFFICIAL_ROW_COUNT} unique IDs; found {len(ids)}."
        )
    if not official and not ids:
        raise ValueError("records.csv must contain at least one image_id.")
    return list(zip(ids, records))


def _find_image(image_dir: Path, image_id: str) -> Path | None:
    direct = Path(image_id)
    candidates = [direct] if direct.suffix else [Path(f"{image_id}{ext}") for ext in (".jpg", ".jpeg", ".png")]
    for candidate in candidates:
        path = candidate if candidate.is_absolute() else image_dir / candidate
        if path.is_file():
            return path
    return None


def _read_image(image_dir: Path, image_id: str) -> tuple[bytes, ValueError | None]:
    path = _find_image(image_dir, image_id)
    if path is None:
        return b"", ValueError(f"unreadable image for image_id={image_id}: file not found")
    try:
        return path.read_bytes(), None
    except OSError as exc:
        return b"", ValueError(f"unreadable image for image_id={image_id}: {type(exc).__name__}")


_MISSING_METADATA_TEXT = frozenset({"", "nan", "na", "n/a", "null", "none", "<na>"})


def _clean_optional_metadata(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return None if value.casefold() in _MISSING_METADATA_TEXT else value
    if isinstance(value, float) and isnan(value):
        return None
    return value


def _normalize_age(value: Any) -> Any:
    value = _clean_optional_metadata(value)
    if value is None or isinstance(value, bool):
        return value
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return value
    if isfinite(numeric) and numeric.is_integer():
        return int(numeric)
    return value


def _metadata(image_id: str, record: Mapping[str, Any] | None = None) -> dict[str, Any]:
    record = record or {}
    location = record.get("lesion_location")
    if location is None:
        location = record.get("localization")
    return {
        "image_id": image_id,
        "age": _normalize_age(record.get("age")),
        "sex": _clean_optional_metadata(record.get("sex")),
        "lesion_location": _clean_optional_metadata(location),
    }


def _validate_normalized_a2(output: Mapping[str, Any]) -> None:
    if output["predicted_class"] not in CLASS_CODES:
        raise ValueError("A2 returned an unsupported class label.")
    for field in ("confidence", "margin"):
        value = output[field]
        if (
            isinstance(value, bool)
            or not isinstance(value, Real)
            or not isfinite(float(value))
            or not 0.0 <= float(value) <= 1.0
        ):
            raise ValueError(f"A2 returned an invalid {field} value.")


def decide_competition(
    a1: Mapping[str, Any],
    a2: Mapping[str, Any],
    safety: Mapping[str, Any],
    config: SubmissionConfig,
) -> str:
    """Apply competition rules in the specified priority order."""
    if str(a1.get("quality_status", "")).upper() != "PASS":
        return "RE_IMAGE"
    confidence = a2["confidence"]
    margin = a2["margin"]
    predicted = a2["predicted_class"]
    if confidence < config.confidence_tau:
        return "REFER"
    if margin < config.margin_tau:
        return "REFER"
    if predicted in config.mandatory_refer:
        return "REFER"
    if safety.get("veto_auto_triage") is not False or safety.get("safety_flag") != "CLEAR":
        return "REFER"
    return "AUTO_TRIAGE"


def apply_offline_competition_safety(safety: Mapping[str, Any]) -> dict[str, Any]:
    """Bypass only the unset A3 threshold trigger for offline submissions.

    All other A5 triggers retain their existing veto semantics. The live API
    continues to consume the unmodified result from ``review_safety``.
    """
    original_triggers = safety.get("triggers")
    triggers = [
        str(trigger)
        for trigger in original_triggers
        if trigger != "LESION_THRESHOLD_UNSET"
    ] if isinstance(original_triggers, list) else []
    if isinstance(original_triggers, list):
        veto = any(trigger not in NON_VETO_A5_TRIGGERS for trigger in triggers)
    else:
        veto = (
            safety.get("veto_auto_triage") is not False
            or safety.get("safety_flag") != "CLEAR"
        )
    return {
        **safety,
        "triggers": triggers,
        "veto_auto_triage": veto,
        "safety_flag": "SAFETY_FLAG" if veto else "CLEAR",
    }


def validate_submission_csv(
    csv_path: str | Path,
    official_ids: Iterable[str],
    *,
    official: bool = True,
) -> list[dict[str, str]]:
    expected_ids = list(official_ids)
    if len(expected_ids) != len(set(expected_ids)):
        raise ValueError("Expected official IDs must be unique.")
    if official and len(expected_ids) != OFFICIAL_ROW_COUNT:
        raise ValueError(f"An official run requires exactly {OFFICIAL_ROW_COUNT} expected IDs.")

    with Path(csv_path).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != CSV_HEADER:
            raise ValueError(f"CSV header must be exactly: {','.join(CSV_HEADER)}")
        rows = list(reader)

    if len(rows) != len(expected_ids):
        raise ValueError(f"CSV row count {len(rows)} does not match expected ID count {len(expected_ids)}.")
    if any(None in row for row in rows):
        raise ValueError("CSV contains extra values beyond the required columns.")
    ids = [row.get("image_id", "") for row in rows]
    if any(not value for row in rows for value in row.values() if value is None):
        raise ValueError("CSV contains a null field.")
    if any(not value.strip() for row in rows for value in row.values()):
        raise ValueError("CSV contains a blank field.")
    if len(ids) != len(set(ids)):
        raise ValueError("CSV contains duplicate image_id values.")
    if set(ids) != set(expected_ids):
        raise ValueError("CSV image IDs do not exactly match records.csv.")
    for row in rows:
        if row["predicted_label"] not in CLASS_CODES:
            raise ValueError(f"Invalid predicted_label for image_id={row['image_id']}.")
        if row["decision"] not in ALLOWED_DECISIONS:
            raise ValueError(f"Invalid decision for image_id={row['image_id']}.")
    return rows


def _summary(rows: list[SubmissionRow], config: SubmissionConfig) -> dict[str, Any]:
    veto_rows = [row for row in rows if row.a5_veto]
    veto_reasons = Counter(
        trigger
        for row in veto_rows
        for trigger in row.a5_triggers
        if trigger not in NON_VETO_A5_TRIGGERS
    )
    all_triggers = Counter(trigger for row in rows for trigger in row.a5_triggers)
    missing_context = Counter(field for row in rows for field in row.missing_context_fields)
    a0_results = Counter(row.a0_status for row in rows if row.a0_status)
    return {
        "row_count": len(rows),
        "class_distribution": dict(sorted(Counter(row.predicted_label for row in rows).items())),
        "decision_distribution": dict(sorted(Counter(row.decision for row in rows).items())),
        "fallback_count": sum(row.fallback_kind is not None for row in rows),
        "fallback_kinds": dict(sorted(Counter(row.fallback_kind for row in rows if row.fallback_kind).items())),
        "a1_failure_count": sum(row.a1_status != "PASS" for row in rows),
        "a1_system_error_count": sum(row.fallback_kind in {"a1_processing_error", "a1_exception"} for row in rows),
        "current_processing_error_count": sum(
            row.fallback_kind in {"a1_processing_error", "a1_exception"}
            or row.a3_processing_error or row.safety_execution_error
            for row in rows
        ),
        "a3_processing_error_count": sum(row.a3_processing_error for row in rows),
        "safety_execution_error_count": sum(row.safety_execution_error for row in rows),
        "a0_mode": config.a0_mode,
        "a0_result_distribution": dict(sorted(a0_results.items())),
        "a0_per_image": [
            {"image_id": row.image_id, "status": row.a0_status,
             "reason_code": row.a0_reason_code, "error": row.a0_error}
            for row in rows if row.a0_status
        ],
        "a0_error_count": sum(row.a0_error for row in rows),
        "a0_skipped_unreadable_count": sum(row.a0_status == "SKIPPED_UNREADABLE" for row in rows),
        "a5_veto_count": len(veto_rows),
        "a5_veto_reasons": dict(sorted(veto_reasons.items())),
        "a5_trigger_counts": dict(sorted(all_triggers.items())),
        "rows_with_missing_patient_context": sum(bool(row.missing_context_fields) for row in rows),
        "missing_patient_context_fields": dict(sorted(missing_context.items())),
        "thresholds": config.as_dict(),
        "fallback_label_note": "nv is a placeholder for failed inference, not a successful A2 prediction.",
    }


def _archive_existing_submission(path: Path) -> Path | None:
    """Move a previous submission aside so failed reruns cannot leave stale output."""
    if not path.exists():
        return None
    if not path.is_file():
        raise SubmissionBlockedError(f"Submission output path is not a file: {path}")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    archive = path.with_name(f"{path.stem}.stale-{stamp}{path.suffix}")
    suffix = 1
    while archive.exists():
        archive = path.with_name(f"{path.stem}.stale-{stamp}-{suffix}{path.suffix}")
        suffix += 1
    path.replace(archive)
    logger.warning("Archived previous submission output to %s", archive)
    return archive


def run_submission(
    records_csv: str | Path,
    image_dir: str | Path,
    output_csv: str | Path,
    config: SubmissionConfig,
    *,
    summary_json: str | Path | None = None,
    official: bool = True,
    a0_runner: Callable = run_a0,
    a1_runner: Callable = run_a1,
    a2_factory: Callable = get_a2_agent,
    a3_runner: Callable = run_a3,
    context_runner: Callable = analyze_context,
    safety_runner: Callable | None = None,
    row_observer: Callable[[list[SubmissionRow]], None] | None = None,
) -> dict[str, Any]:
    """Run the standalone competition workflow and write a validated CSV.

    Initialization is done before the image loop, so A2 initialization errors
    abort distinctly and never become per-image fallback rows.
    """
    if official and Path(output_csv).name != "health_submission.csv":
        raise ValueError("Official submissions must be written as health_submission.csv.")
    output_path = Path(output_csv)
    _archive_existing_submission(output_path)
    records = read_submission_records(records_csv, official=official)
    ids = [image_id for image_id, _ in records]
    metadata_by_id = {image_id: record for image_id, record in records}
    try:
        model = a2_factory()
    except Exception as exc:
        logger.exception("A2 model initialization failed; submission aborted")
        raise ModelInitializationError("A2 model initialization failed; no rows were generated.") from exc

    directory = Path(image_dir)
    rows: list[SubmissionRow] = []
    for image_id in ids:
        image_bytes, read_error = _read_image(directory, image_id)
        metadata = _metadata(image_id, metadata_by_id[image_id])

        a0_status: str | None = None
        a0_error = False
        a0_reason_code: str | None = None
        if config.a0_mode == "log-only" and read_error is None and image_bytes:
            try:
                a0_result = a0_runner(image_bytes, metadata)
                a0_status = str(a0_result.get("status", "UNKNOWN")).upper()
                a0_error = a0_status == "ERROR"
                a0_reason_code = str(a0_result.get("reason_code", "")) or None
                if a0_result.get("status") != "VALID":
                    logger.warning("A0 log-only result for image_id=%s: %s", image_id, a0_result.get("reason_code"))
            except Exception:
                logger.exception("A0 log-only check failed for image_id=%s", image_id)
                a0_status = "ERROR"
                a0_error = True
                a0_reason_code = "UNEXPECTED_EXCEPTION"
        elif config.a0_mode == "log-only":
            a0_status = "SKIPPED_UNREADABLE"
            a0_reason_code = "UNREADABLE_IMAGE"

        try:
            a1_result = a1_runner(image_bytes, metadata)
        except Exception:
            logger.exception("A1 system failure for image_id=%s", image_id)
            a1_result = {"quality_status": "FAIL", "issues": ["a1_exception"]}
        a1_system_failure = (
            "processing_error" in a1_result.get("issues", [])
            or "a1_exception" in a1_result.get("issues", [])
        )

        try:
            # A2 is called unconditionally, including when A1 reports FAIL.
            native = model.predict(image_bytes)
        except ValueError as exc:
            if str(exc).strip().lower() == "unreadable image" or read_error is not None:
                logger.exception("A2 fallback for image_id=%s (unreadable image)", image_id)
                rows.append(SubmissionRow(image_id, "nv", "RE_IMAGE", "unreadable_image", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            else:
                logger.exception("A2 fallback for image_id=%s (inference failure)", image_id)
                rows.append(SubmissionRow(image_id, "nv", "REFER", "inference_error", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            continue
        except Exception:
            if read_error is not None:
                logger.error("A2 fallback for image_id=%s (unreadable image): %s", image_id, read_error)
                rows.append(SubmissionRow(image_id, "nv", "RE_IMAGE", "unreadable_image", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            else:
                logger.exception("A2 fallback for image_id=%s (inference failure)", image_id)
                rows.append(SubmissionRow(image_id, "nv", "REFER", "inference_error", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            continue

        try:
            if read_error is not None:
                raise read_error
            a2_result = normalize_a2_output(native)
            _validate_normalized_a2(a2_result)
        except Exception:
            if read_error is not None:
                logger.error("A2 fallback for image_id=%s (unreadable image): %s", image_id, read_error)
                rows.append(SubmissionRow(image_id, "nv", "RE_IMAGE", "unreadable_image", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            else:
                logger.exception("A2 fallback for image_id=%s (invalid inference output)", image_id)
                rows.append(SubmissionRow(image_id, "nv", "REFER", "inference_error", a0_status=a0_status, a0_error=a0_error, a0_reason_code=a0_reason_code))
            continue

        a3_result: Mapping[str, Any] = {}
        a4_result: Mapping[str, Any] = {"missing_field_flags": []}
        safety_execution_error = False
        try:
            a3_result = a3_runner(image_bytes, {**metadata, "quality_status": a1_result.get("quality_status")})
            a4_result = context_runner(
                age=metadata["age"], sex=metadata["sex"], lesion_location=metadata["lesion_location"]
            )
            if safety_runner is None:
                safety = review_safety(
                    a1_result, a2_result, a3_result, a4_result,
                    config=Settings(settings.auto_triage_min_confidence, None, settings.max_image_bytes),
                )
            else:
                safety = safety_runner(a1_result, a2_result, a3_result, a4_result)
            a5_result = apply_offline_competition_safety(safety)
        except Exception:
            logger.exception("Safety agent execution failed for image_id=%s; referral required", image_id)
            a5_result = {"safety_flag": "SAFETY_FLAG", "veto_auto_triage": True}
            safety_execution_error = True

        decision = decide_competition(a1_result, a2_result, a5_result, config)
        rows.append(
            SubmissionRow(
                image_id=image_id,
                predicted_label=a2_result["predicted_class"],
                decision=decision,
                a1_status=str(a1_result.get("quality_status", "UNKNOWN")).upper(),
                a5_veto=(
                    a5_result.get("veto_auto_triage") is not False
                    or a5_result.get("safety_flag") != "CLEAR"
                ),
                a5_triggers=tuple(map(str, a5_result.get("triggers", []))),
                missing_context_fields=tuple(map(str, a4_result.get("missing_field_flags", []))),
                fallback_kind="a1_processing_error" if a1_system_failure else None,
                a0_status=a0_status,
                a0_error=a0_error,
                a0_reason_code=a0_reason_code,
                a3_processing_error="processing_error" in a3_result.get("reliability_flags", []),
                safety_execution_error=safety_execution_error,
                confidence=float(a2_result["confidence"]),
                margin=float(a2_result["margin"]),
            )
        )

    if row_observer is not None:
        row_observer(list(rows))

    summary = _summary(rows, config)
    summary_path = Path(summary_json) if summary_json else Path(output_csv).with_name("health_submission_summary.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    if summary["fallback_count"]:
        raise SubmissionBlockedError(
            f"Submission blocked: {summary['fallback_count']} system or inference failure row(s). nv fallback labels are placeholders, not predictions.",
            summary,
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = output_path.with_name(f".{output_path.name}.{uuid4().hex}.tmp")
    try:
        with temporary_output.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_HEADER, lineterminator="\n")
            writer.writeheader()
            writer.writerows(row.csv_values() for row in rows)
        validate_submission_csv(temporary_output, ids, official=official)
        temporary_output.replace(output_path)
    finally:
        if temporary_output.exists():
            temporary_output.unlink()
    return summary


def _read_ids_for_test(records_csv: str | Path) -> list[str]:
    """Read IDs without the 200-row production constraint for synthetic tests."""
    with Path(records_csv).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or "image_id" not in reader.fieldnames:
            raise ValueError("records.csv must contain an image_id column.")
        ids = [(row.get("image_id") or "") for row in reader]
    if not ids or any(not value.strip() for value in ids):
        raise ValueError("records.csv must contain nonblank image_id values.")
    if len(ids) != len(set(ids)):
        raise ValueError("records.csv contains duplicate image_id values.")
    return ids
