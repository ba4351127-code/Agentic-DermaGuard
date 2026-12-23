import json
import math
from importlib.util import find_spec
from datetime import datetime

from backend.history.errors import Problem


def recommendation(result):
    if not result:
        return "Processing failed. Retry screening or seek a clinician's assessment."
    decision = result["decision"]
    if decision == "INVALID_INPUT":
        return "Upload a suitable skin image for screening."
    if decision == "RE_IMAGE":
        return "Retake the image and address the reported image quality issues."
    if decision == "REFER":
        if result["agents"].get("A5", {}).get("veto_auto_triage"):
            return "The safety review requires clinician assessment. The model result is uncertain."
        return "Arrange clinician assessment of this lesion."
    return "Review the screening result with a clinician."


def summary(row):
    result = json.loads(row["result"] or "null") or {}
    return dict(
        screening_id=row["id"],
        lesion_id=row["lesion_id"],
        created_at=row["created"],
        status=row["status"],
        model_version=row["version"],
        report_available=row["status"] == "completed"
        and find_spec("reportlab") is not None,
        **{
            k: result.get(k)
            for k in ("prediction", "confidence", "decision", "rationale")
        }
    )


def compare(store, db, owner, sid, baseline_id, provider):
    current, baseline = [
        summary(store.owned(db, owner, key)) for key in (sid, baseline_id)
    ]
    if (
        sid == baseline_id
        or current["lesion_id"] != baseline["lesion_id"]
        or baseline["created_at"] >= current["created_at"]
        or any(s["status"] != "completed" for s in (current, baseline))
    ):
        raise Problem(
            409,
            "INVALID_PAIR",
            "Select an earlier completed screening of the same lesion.",
        )
    keys = ("created_at", "prediction", "confidence", "decision")
    interval = datetime.fromisoformat(current["created_at"]) - datetime.fromisoformat(
        baseline["created_at"]
    )
    lesion = {
        "available": False,
        "reliability": "unavailable",
        "note": "Registered images and quality-checked masks are required.",
    }
    if provider:
        try:
            images = [
                store.read_asset(db, owner, key, "image")["content"]
                for key in (baseline_id, sid)
            ]
            masks = [
                store.read_asset(db, owner, key, "segmentation_mask")
                for key in (baseline_id, sid)
            ]
            quality = []
            for key, mask in zip((baseline_id, sid), masks):
                result = json.loads(store.owned(db, owner, key)["result"])
                flags = json.loads(mask["metadata"])
                quality.append(
                    dict(
                        image_reliable=result["agents"]
                        .get("A1", {})
                        .get("quality_status")
                        == "PASS",
                        mask_reliable=flags.get("mask_reliable") is True,
                    )
                )
            inputs = [*images, *(mask["content"] for mask in masks)]
        except Problem:
            inputs = []
        if inputs and all(q["image_reliable"] and q["mask_reliable"] for q in quality):
            try:
                measured = provider(
                    *inputs, baseline_quality=quality[0], current_quality=quality[1]
                )
                if (
                    measured["available"] is True
                    and measured["reliability"] == "passed_checks"
                ):
                    iou, delta = (
                        measured["overlap_iou"],
                        measured["area_delta_fraction"],
                    )
                    if (
                        0 <= iou <= 1
                        and math.isfinite(delta)
                        and delta >= -1
                        and measured["method"]
                    ):
                        lesion = dict(
                            available=True,
                            reliability="passed_checks",
                            method=measured["method"],
                            overlap_iou=iou,
                            area_delta_fraction=delta,
                        )
            except Exception:
                lesion["note"] = "Reliable measurements are unavailable."
    delta = None
    if all(s["confidence"] is not None for s in (current, baseline)):
        delta = current["confidence"] - baseline["confidence"]
    return dict(
        screening_id=sid,
        baseline_screening_id=baseline_id,
        comparison=dict(
            same_owner=True,
            interval_days=interval.days,
            baseline={k: baseline[k] for k in keys},
            current={k: current[k] for k in keys},
            prediction_changed=(
                current["prediction"] != baseline["prediction"]
                if all(s["prediction"] for s in (current, baseline))
                else None
            ),
            confidence_delta=delta,
            lesion=lesion,
            limitation="Image acquisition differences limit longitudinal interpretation.",
        ),
    )
