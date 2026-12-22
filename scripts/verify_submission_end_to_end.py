"""Run the real offline submission path on participant development data only."""

import csv
import json
import os
import sys
import time
import warnings
from collections import Counter
from pathlib import Path

import sklearn
import torch

ROOT = Path(__file__).resolve().parents[1]
EXPERIMENT = ROOT / "experiment_outputs" / "validation_policy_comparison"
DATA = ROOT.parent / "datasets" / "health-eval" / "Health" / "eval"
os.environ["A0_MODEL_DIR"] = str(ROOT / "models" / "a0")
os.environ["A2_MODEL_DIR"] = str(ROOT / "models" / "a2")
sys.path.insert(0, str(ROOT))
torch.set_num_threads(1)
torch.set_num_interop_threads(1)

from backend.agents.diagnosis_agent import MODEL_VERSION as A2_MODEL_VERSION
from backend.submission import (
    SubmissionBlockedError,
    SubmissionRow,
    run_submission,
)
from backend.submission_config import SubmissionConfig


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def main() -> None:
    reference_rows = {
        row["image_id"]: row
        for row in read_rows(EXPERIMENT / "validation_policy_comparison.csv")
    }
    labels = {
        row["image_id"]: row["dx"]
        for row in read_rows(DATA / "metadata.csv")
    }
    if len(labels) != 1942 or set(reference_rows) != set(labels):
        raise RuntimeError("Expected aligned 1,942-row development inputs and policy reference.")

    observed: list[SubmissionRow] = []
    output_path = EXPERIMENT / "health_submission_dev.csv"
    summary_path = EXPERIMENT / "health_submission_dev_summary.json"
    start = time.perf_counter()
    captured_warnings: list[dict[str, str]] = []
    blocked_summary = None
    with warnings.catch_warnings(record=True) as warning_records:
        warnings.simplefilter("always")
        try:
            summary = run_submission(
                DATA / "metadata.csv",
                DATA / "images",
                output_path,
                SubmissionConfig(0.95, a0_mode="log-only"),
                summary_json=summary_path,
                official=False,
                row_observer=lambda rows: observed.extend(rows),
            )
        except SubmissionBlockedError as exc:
            summary = exc.summary or {}
            blocked_summary = str(exc)
        captured_warnings = [
            {"category": warning.category.__name__, "message": str(warning.message)}
            for warning in warning_records
        ]
    runtime_seconds = time.perf_counter() - start
    if len(observed) != len(labels):
        raise RuntimeError(
            f"Submission path observed {len(observed)} rows; expected {len(labels)}. "
            f"Block reason: {blocked_summary}"
        )

    by_id = {row.image_id: row for row in observed}
    actual_labels = Counter(row.predicted_label for row in observed)
    decisions = Counter(row.decision for row in observed)
    auto = [row for row in observed if row.decision == "AUTO_TRIAGE"]
    incorrect_auto = [row for row in auto if labels[row.image_id] != row.predicted_label]
    malignant = {"mel", "bcc", "akiec"}
    incorrect_malignant = [row for row in incorrect_auto if labels[row.image_id] in malignant]
    incorrect_melanoma = [row for row in incorrect_auto if labels[row.image_id] == "mel"]
    class_mismatches = [
        image_id for image_id, row in by_id.items()
        if row.predicted_label != reference_rows[image_id]["predicted_label"]
    ]
    decision_mismatches = [
        image_id for image_id, row in by_id.items()
        if row.decision != reference_rows[image_id]["candidate_decision"]
    ]
    mismatch_details = []
    for image_id in sorted(set(class_mismatches + decision_mismatches)):
        actual = by_id[image_id]
        reference = reference_rows[image_id]
        mismatch_details.append({
            "image_id": image_id,
            "true_label": labels[image_id],
            "actual_predicted_class": actual.predicted_label,
            "reference_predicted_class": reference["predicted_label"],
            "actual_confidence": actual.confidence,
            "reference_confidence": float(reference["confidence"]),
            "actual_margin": actual.margin,
            "reference_margin": float(reference["margin"]),
            "actual_decision": actual.decision,
            "reference_decision": reference["candidate_decision"],
        })
    per_image_path = EXPERIMENT / "end_to_end_per_image_comparison.csv"
    fields = [
        "image_id", "true_label", "actual_predicted_class", "reference_predicted_class",
        "actual_confidence", "reference_confidence", "actual_margin", "reference_margin",
        "actual_decision", "reference_decision", "a0_status", "a0_reason_code", "a0_error",
        "fallback_kind", "class_match", "decision_match",
    ]
    with per_image_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for image_id, row in by_id.items():
            reference = reference_rows[image_id]
            writer.writerow({
                "image_id": image_id,
                "true_label": labels[image_id],
                "actual_predicted_class": row.predicted_label,
                "reference_predicted_class": reference["predicted_label"],
                "actual_confidence": row.confidence,
                "reference_confidence": reference["confidence"],
                "actual_margin": row.margin,
                "reference_margin": reference["margin"],
                "actual_decision": row.decision,
                "reference_decision": reference["candidate_decision"],
                "a0_status": row.a0_status,
                "a0_reason_code": row.a0_reason_code,
                "a0_error": row.a0_error,
                "fallback_kind": row.fallback_kind,
                "class_match": row.predicted_label == reference["predicted_label"],
                "decision_match": row.decision == reference["candidate_decision"],
            })

    a0_statuses = Counter(row.a0_status for row in observed if row.a0_status)
    a0_reasons = Counter(row.a0_reason_code for row in observed if row.a0_reason_code)
    a0_errors = sum(row.a0_error for row in observed)
    report = {
        "verification_kind": "actual end-to-end offline submission inference",
        "dataset": str(DATA),
        "total_processed": len(observed),
        "actual_predicted_class_distribution": dict(sorted(actual_labels.items())),
        "decision_distribution": dict(sorted(decisions.items())),
        "correct_auto_triage": len(auto) - len(incorrect_auto),
        "incorrect_auto_triage": len(incorrect_auto),
        "incorrect_malignant_auto_triage": len(incorrect_malignant),
        "incorrect_melanoma_auto_triage": len(incorrect_melanoma),
        "incorrect_malignant_cases": [
            {"image_id": row.image_id, "true_label": labels[row.image_id],
             "predicted_class": row.predicted_label}
            for row in incorrect_malignant
        ],
        "a0_result_distribution": dict(sorted(a0_statuses.items())),
        "a0_reason_code_distribution": dict(sorted(a0_reasons.items())),
        "a0_error_count": a0_errors,
        "a1_system_error_count": summary.get("a1_system_error_count", 0),
        "a3_processing_error_count": summary.get("a3_processing_error_count", 0),
        "safety_execution_error_count": summary.get("safety_execution_error_count", 0),
        "current_processing_error_count": summary.get("current_processing_error_count", 0),
        "current_fallback_count": summary.get("fallback_count", 0),
        "fallback_kinds": summary.get("fallback_kinds", {}),
        "class_mismatch_count_vs_policy_reference": len(class_mismatches),
        "class_mismatch_image_ids": class_mismatches,
        "decision_mismatch_count_vs_policy_reference": len(decision_mismatches),
        "decision_mismatch_image_ids": decision_mismatches,
        "mismatch_details": mismatch_details,
        "mismatch_analysis": (
            "Actual A2 is single-image inference; the reference is cached batched validation output. "
            "The original notebook's 20-image consistency check recorded up to 0.0011 absolute confidence difference."
        ),
        "runtime_seconds": runtime_seconds,
        "torch_intraop_threads": torch.get_num_threads(),
        "runtime_environment": {
            "python": sys.version.split()[0],
            "scikit_learn": sklearn.__version__,
            "torch": torch.__version__,
        },
        "model_versions": {
            "A0": json.loads(
                (ROOT / "models" / "a0" / "a0_config.json").read_text(encoding="utf-8")
            )["model_version"],
            "A2": A2_MODEL_VERSION,
        },
        "runtime_warnings": captured_warnings,
        "submission_blocked": blocked_summary,
        "policy": summary.get("thresholds", SubmissionConfig(0.95).as_dict()),
        "per_image_comparison_csv": str(per_image_path),
    }
    report_path = EXPERIMENT / "end_to_end_inference_report.json"
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    markdown = [
        "# Actual end-to-end development inference",
        "",
        "This report runs the actual offline submission execution path with frozen local A0/A2 models and current A1/A3/A4/A5 agents. A2 predictions were generated during this run; saved A2 predictions are used only as a comparison reference.",
        "",
        f"- Images processed: {len(observed)}",
        f"- Decisions: {dict(sorted(decisions.items()))}",
        f"- Correct / incorrect AUTO_TRIAGE: {len(auto) - len(incorrect_auto)} / {len(incorrect_auto)}",
        f"- Incorrect malignant / melanoma AUTO_TRIAGE: {len(incorrect_malignant)} / {len(incorrect_melanoma)}",
        f"- A0 distribution / errors: {dict(sorted(a0_statuses.items()))} / {a0_errors}",
        f"- Processing errors / fallbacks: {report['current_processing_error_count']} / {report['current_fallback_count']}",
        f"- Per-image class / decision mismatches vs policy reference: {len(class_mismatches)} / {len(decision_mismatches)}",
        f"- Mismatch details: {mismatch_details}",
        f"- Runtime: {runtime_seconds:.2f} seconds",
        f"- Model versions: A0={report['model_versions']['A0']}; A2={report['model_versions']['A2']}",
        f"- Runtime environment: Python {report['runtime_environment']['python']}, sklearn {report['runtime_environment']['scikit_learn']}, torch {report['runtime_environment']['torch']}",
        f"- Runtime warnings: {len(captured_warnings)}",
        "",
        "## Incorrect malignant auto-triage cases",
        "",
    ]
    for row in incorrect_malignant:
        markdown.append(f"- {row.image_id}: true={labels[row.image_id]}, predicted={row.predicted_label}")
    markdown.extend(["", "## Runtime warnings", ""])
    markdown.extend(
        f"- {warning['category']}: {warning['message']}" for warning in captured_warnings
    )
    (EXPERIMENT / "end_to_end_inference_report.md").write_text(
        "\n".join(markdown) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
