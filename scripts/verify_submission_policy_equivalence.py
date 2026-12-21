"""Recompute the development-only offline policy and compare its saved candidate."""

import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiment_outputs" / "validation_policy_comparison"
DATA = ROOT.parent / "datasets" / "health-eval" / "Health" / "eval"
sys.path.insert(0, str(ROOT))

from backend.agents.a1_quality import run_agent as run_a1
from backend.agents.a3_lesion import run_agent as run_a3
from backend.agents.a4_context import analyze_context
from backend.agents.a5_safety import review_safety
from backend.config import Settings
from backend.submission import _metadata, apply_offline_competition_safety, decide_competition
from backend.submission_config import SubmissionConfig


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    predictions = read_rows(EXPERIMENT / "a2_val_predictions.csv")
    saved = {row["image_id"]: row for row in read_rows(EXPERIMENT / "validation_policy_comparison.csv")}
    metadata = {row["image_id"]: row for row in read_rows(DATA / "metadata.csv")}
    if len(predictions) != 1942 or set(metadata) != {row["image_id"] for row in predictions}:
        raise RuntimeError("Development validation inputs do not align with the saved 1,942 predictions.")
    if set(saved) != set(metadata):
        raise RuntimeError("Saved candidate IDs do not align with development validation inputs.")

    config = SubmissionConfig(0.95, a0_mode="log-only")
    a5_config = Settings(0.95, None, 10_000_000)
    audited = []
    processing_errors = 0
    saved_candidate_fallbacks = sum(
        str(row.get("fallback", "False")).lower() == "true" for row in saved.values()
    )
    for prediction in predictions:
        image_id = prediction["image_id"]
        meta = metadata[image_id]
        image = (DATA / "images" / f"{image_id}.jpg").read_bytes()
        quality = run_a1(image, {"image_id": image_id})
        lesion = run_a3(image, {"quality_status": quality.get("quality_status")})
        normalized_metadata = _metadata(image_id, meta)
        context = analyze_context(
            age=normalized_metadata["age"],
            sex=normalized_metadata["sex"],
            lesion_location=normalized_metadata["lesion_location"],
        )
        diagnosis = {
            "predicted_class": prediction["pred"],
            "confidence": float(prediction["conf"]),
            "margin": float(prediction["margin"]),
            "class_probabilities": {
                key[2:]: float(value)
                for key, value in prediction.items()
                if key.startswith("p_")
            },
        }
        original_safety = review_safety(quality, diagnosis, lesion, context, config=a5_config)
        offline_safety = apply_offline_competition_safety(original_safety)
        decision = decide_competition(quality, diagnosis, offline_safety, config)
        expected = saved[image_id]
        class_match = diagnosis["predicted_class"] == expected["predicted_label"]
        decision_match = decision == expected["candidate_decision"]
        true_label = meta["dx"]
        audited.append({
            "image_id": image_id,
            "true_label": true_label,
            "predicted_class": diagnosis["predicted_class"],
            "saved_predicted_class": expected["predicted_label"],
            "decision": decision,
            "saved_candidate_decision": expected["candidate_decision"],
            "class_match": class_match,
            "decision_match": decision_match,
        })
        processing_errors += (
            "processing_error" in quality.get("issues", [])
            or "processing_error" in lesion.get("reliability_flags", [])
        )

    decisions = Counter(row["decision"] for row in audited)
    auto_rows = [row for row in audited if row["decision"] == "AUTO_TRIAGE"]
    wrong_auto = [row for row in auto_rows if row["true_label"] != row["predicted_class"]]
    malignant = {"mel", "bcc", "akiec"}
    malignant_wrong_auto = [
        row for row in wrong_auto if row["true_label"] in malignant
    ]
    saved_malignant_errors = read_rows(EXPERIMENT / "incorrect_malignant_auto_triage.csv")
    saved_error_ids = {row["image_id"] for row in saved_malignant_errors}
    actual_error_ids = {row["image_id"] for row in malignant_wrong_auto}
    id_mismatches = sum(not row["class_match"] for row in audited)
    decision_mismatches = sum(not row["decision_match"] for row in audited)
    report = {
        "verification_kind": "policy-level equivalence using saved calibrated A2 predictions; not end-to-end inference",
        "inputs": {
            "images": str(DATA / "images"),
            "metadata": str(DATA / "metadata.csv"),
            "calibrated_a2_predictions": str(EXPERIMENT / "a2_val_predictions.csv"),
            "saved_candidate": str(EXPERIMENT / "validation_policy_comparison.csv"),
        },
        "policy": config.as_dict(),
        "total": len(audited),
        "decision_distribution": dict(sorted(decisions.items())),
        "predicted_class_mismatches": id_mismatches,
        "decision_mismatches": decision_mismatches,
        "per_image_matches": sum(row["class_match"] and row["decision_match"] for row in audited),
        "correct_auto_triage": len(auto_rows) - len(wrong_auto),
        "incorrect_auto_triage": len(wrong_auto),
        "incorrect_malignant_auto_triage": len(malignant_wrong_auto),
        "incorrect_melanoma_auto_triage": sum(row["true_label"] == "mel" for row in malignant_wrong_auto),
        "incorrect_malignant_case_mismatches": len(saved_error_ids.symmetric_difference(actual_error_ids)),
        "auto_triage_accuracy": (len(auto_rows) - len(wrong_auto)) / len(auto_rows) if auto_rows else None,
        "processing_errors": processing_errors,
        "saved_candidate_fallbacks": saved_candidate_fallbacks,
        "incorrect_malignant_cases": malignant_wrong_auto,
    }
    with (EXPERIMENT / "policy_equivalence_per_image.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(audited[0]))
        writer.writeheader()
        writer.writerows(audited)
    (EXPERIMENT / "policy_equivalence_report.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    markdown = [
        "# Offline competition policy equivalence",
        "",
        "Fresh A1/A3/A4/A5 evidence was evaluated with the implemented offline safety adapter and decision function, then compared per image with the saved validation candidate.",
        "",
        f"- Total: {report['total']}",
        f"- Decisions: {report['decision_distribution']}",
        f"- Predicted class mismatches: {id_mismatches}",
        f"- Decision mismatches: {decision_mismatches}",
        f"- Exact per-image matches: {report['per_image_matches']}",
        f"- Correct / incorrect AUTO_TRIAGE: {report['correct_auto_triage']} / {report['incorrect_auto_triage']}",
        f"- Incorrect malignant / melanoma AUTO_TRIAGE: {report['incorrect_malignant_auto_triage']} / {report['incorrect_melanoma_auto_triage']}",
        f"- AUTO_TRIAGE accuracy: {report['auto_triage_accuracy']:.8%}",
        f"- A1/A3 processing errors during this policy check: {processing_errors}",
        f"- Saved-candidate fallback rows (historical reference field; not end-to-end remeasured): {saved_candidate_fallbacks}",
        "- End-to-end A0/A2 inference: not performed by this policy-level check.",
        f"- Incorrect malignant case ID mismatches vs saved error list: {report['incorrect_malignant_case_mismatches']}",
        "",
        "## Policy",
        "",
        "CONF_TAU=0.95; MARGIN_TAU=0.15; mandatory referrals=mel,bcc,akiec; A0=log-only; A3 numerical threshold=unset; reliability and conflict vetoes enabled; only LESION_THRESHOLD_UNSET is bypassed offline. Live AUTO_TRIAGE remains disabled.",
        "",
        "## Incorrect malignant AUTO_TRIAGE cases",
        "",
    ]
    for row in malignant_wrong_auto:
        markdown.append(f"- {row['image_id']}: true={row['true_label']}, predicted={row['predicted_class']}")
    (EXPERIMENT / "policy_equivalence_report.md").write_text("\n".join(markdown) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    if id_mismatches or decision_mismatches or report["incorrect_malignant_case_mismatches"]:
        raise SystemExit("Offline policy equivalence mismatch; see generated report.")


if __name__ == "__main__":
    main()
