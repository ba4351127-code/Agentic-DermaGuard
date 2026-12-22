import csv
import json
import logging
from pathlib import Path

import pytest

from backend.agents.a2_contract import normalize_a2_output
from backend.agents import a2_diagnosis
from backend.config import Settings
from backend.submission import (
    ModelInitializationError,
    SubmissionBlockedError,
    decide_competition,
    apply_offline_competition_safety,
    read_official_ids,
    run_submission,
    validate_submission_csv,
    _metadata,
)
from backend.submission_config import SubmissionConfig


NATIVE = {
    "pred": "nv",
    "conf": 0.95,
    "margin": 0.15,
    "top3": [{"label": "nv", "prob": 0.95}],
    "probs": {"nv": 0.95},
    "model_version": "a2-ensemble-v1",
}
A1_PASS = {"quality_status": "PASS", "issues": [], "reasons": []}
A3_OK = {
    "suspicion_score": 0.1,
    "reliability_flags": [],
    "conflict_flags": [],
    "feature_evidence": {"available": True},
}
A4_OK = {"status": "READY", "missing_field_flags": [], "invalid_field_flags": [], "conflict_flags": []}
A5_CLEAR = {"safety_flag": "CLEAR", "veto_auto_triage": False}


class FakeModel:
    def __init__(self, result=NATIVE, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def predict(self, image_bytes):
        self.calls.append(image_bytes)
        if self.error:
            raise self.error
        return self.result


def _inputs(tmp_path, ids=("img1",)):
    records = tmp_path / "records.csv"
    with records.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image_id"])
        writer.writeheader()
        writer.writerows({"image_id": image_id} for image_id in ids)
    images = tmp_path / "images"
    images.mkdir(exist_ok=True)
    for image_id in ids:
        (images / f"{image_id}.jpg").write_bytes(b"synthetic-image")
    return records, images, tmp_path / "health_submission.csv"


def _run(tmp_path, *, ids=("img1",), config=None, model=None, a1=A1_PASS, a0=None, safety=A5_CLEAR):
    records, images, output = _inputs(tmp_path, ids)
    model = model or FakeModel()
    summary = tmp_path / "summary.json"
    result = run_submission(
        records,
        images,
        output,
        config or SubmissionConfig(0.95),
        summary_json=summary,
        official=False,
        a0_runner=a0 or (lambda *_: {"status": "VALID"}),
        a1_runner=lambda *_: a1,
        a2_factory=lambda: model,
        a3_runner=lambda *_: A3_OK,
        context_runner=lambda **_: A4_OK,
        safety_runner=lambda *_: safety,
    )
    return output, summary, result, model


def test_normalize_native_a2_contract_preserves_native_fields():
    normalized = normalize_a2_output(NATIVE)
    assert {key: normalized[key] for key in NATIVE} == NATIVE
    assert normalized["predicted_class"] == "nv"
    assert normalized["confidence"] == 0.95
    assert normalized["class_probabilities"] is NATIVE["probs"]


def test_a2_run_agent_keeps_member1_native_interface(monkeypatch):
    class NativeAgent:
        def predict(self, image_bytes):
            assert image_bytes == b"image"
            return NATIVE

    monkeypatch.setattr(a2_diagnosis, "_agent", NativeAgent())
    assert a2_diagnosis.run_agent(b"image", {}) is NATIVE


def test_pipeline_normalizes_native_a2_at_integration_boundary(monkeypatch):
    from types import SimpleNamespace
    import backend.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "import_module", lambda _: SimpleNamespace(run_agent=lambda *_: NATIVE))
    integrated = pipeline_module._run_module_agent("A2", "fake.a2", b"image", {})
    assert integrated["predicted_class"] == "nv"
    assert integrated["confidence"] == 0.95
    assert integrated["class_probabilities"] is NATIVE["probs"]
    assert integrated["margin"] == NATIVE["margin"]
    assert integrated["top3"] is NATIVE["top3"]
    assert integrated["model_version"] == NATIVE["model_version"]


def test_a2_runs_when_a1_fails_and_top1_is_preserved_for_reimage(tmp_path):
    model = FakeModel({**NATIVE, "pred": "mel"})
    output, _, _, model = _run(tmp_path, model=model, a1={"quality_status": "FAIL"})
    rows = validate_submission_csv(output, ["img1"], official=False)
    assert len(model.calls) == 1
    assert rows[0] == {"image_id": "img1", "predicted_label": "mel", "decision": "RE_IMAGE"}


@pytest.mark.parametrize("predicted", ["mel", "bcc", "akiec"])
def test_mandatory_classes_refer(predicted):
    a2 = {"predicted_class": predicted, "confidence": 0.99, "margin": 0.9}
    assert decide_competition(A1_PASS, a2, A5_CLEAR, SubmissionConfig(0.95)) == "REFER"


@pytest.mark.parametrize(
    "a2,expected",
    [
        ({"predicted_class": "nv", "confidence": 0.949999, "margin": 0.8}, "REFER"),
        ({"predicted_class": "nv", "confidence": 0.95, "margin": 0.149999}, "REFER"),
        ({"predicted_class": "nv", "confidence": 0.95, "margin": 0.15}, "AUTO_TRIAGE"),
    ],
)
def test_confidence_and_margin_boundaries(a2, expected):
    assert decide_competition(A1_PASS, a2, A5_CLEAR, SubmissionConfig(0.95)) == expected


def test_a1_failure_has_highest_normal_decision_priority():
    a2 = {"predicted_class": "mel", "confidence": 0.01, "margin": 0.01}
    assert decide_competition({"quality_status": "FAIL"}, a2, {"veto_auto_triage": True}, SubmissionConfig(0.95)) == "RE_IMAGE"


@pytest.mark.parametrize("failure_kind", ["returned", "raised"])
def test_a1_system_failure_blocks_submission_and_is_logged(tmp_path, caplog, failure_kind):
    secret = "private backend detail"
    if failure_kind == "returned":
        a1_runner = lambda *_: {
            "quality_status": "FAIL",
            "issues": ["processing_error"],
            "reasons": ["Image processing failed due to an internal error."],
        }
    else:
        def a1_runner(*_):
            raise RuntimeError(secret)

    with caplog.at_level(logging.ERROR, logger="backend.submission"):
        records, images, output = _inputs(tmp_path)
        with pytest.raises(SubmissionBlockedError) as caught:
            run_submission(
                records, images, output, SubmissionConfig(0.95), official=False,
                a1_runner=a1_runner, a2_factory=lambda: FakeModel(),
            )
    assert caught.value.summary["fallback_kinds"] == {"a1_processing_error": 1}
    if failure_kind == "raised":
        assert "A1 system failure" in caplog.text
        assert secret in caplog.text
    assert secret not in str(caught.value)
    assert not (tmp_path / "health_submission.csv").exists()


def test_a1_internal_exception_is_logged_without_exposing_exception_text(monkeypatch, caplog):
    import backend.agents.a1_quality as a1_quality

    secret = "private backend detail"
    monkeypatch.setattr(a1_quality.cv2, "imdecode", lambda *_: (_ for _ in ()).throw(RuntimeError(secret)))
    with caplog.at_level(logging.ERROR, logger="backend.agents.a1_quality"):
        result = a1_quality.run_agent(b"image", {"image_id": "test-a1"})
    assert result["quality_status"] == "FAIL"
    assert result["issues"] == ["processing_error"]
    assert secret not in " ".join(result["reasons"])
    assert secret in caplog.text
    assert "Traceback" in caplog.text
    assert "image_id=test-a1" in caplog.text


def test_a3_and_a4_safety_flags_are_reviewed_by_a5():
    from backend.agents.a5_safety import review_safety

    config = Settings(0.95, 0.8, 10_000)
    a2 = normalize_a2_output(NATIVE)
    bad_a3 = {**A3_OK, "feature_evidence": {"available": False}}
    a5_a3 = review_safety(A1_PASS, a2, bad_a3, A4_OK, config=config)
    assert a5_a3["veto_auto_triage"] is True
    assert decide_competition(A1_PASS, a2, a5_a3, SubmissionConfig(0.95)) == "REFER"

    bad_a4 = {**A4_OK, "invalid_field_flags": ["age"]}
    a5_a4 = review_safety(A1_PASS, a2, A3_OK, bad_a4, config=config)
    assert a5_a4["veto_auto_triage"] is True
    assert decide_competition(A1_PASS, a2, a5_a4, SubmissionConfig(0.95)) == "REFER"


def test_a5_safety_veto_blocks_auto_triage():
    a2 = {"predicted_class": "nv", "confidence": 0.99, "margin": 0.9}
    a5_veto = {"safety_flag": "SAFETY_FLAG", "veto_auto_triage": True}
    assert decide_competition(A1_PASS, a2, a5_veto, SubmissionConfig(0.95)) == "REFER"


def test_offline_policy_bypasses_only_unset_lesion_threshold():
    baseline = {
        "safety_flag": "SAFETY_FLAG",
        "veto_auto_triage": True,
        "triggers": ["LESION_THRESHOLD_UNSET"],
    }
    offline = apply_offline_competition_safety(baseline)
    assert offline["veto_auto_triage"] is False
    assert offline["triggers"] == []
    assert baseline["veto_auto_triage"] is True

    for trigger in ("LESION_EVIDENCE_UNRELIABLE", "LESION_CONFLICT", "CONTEXT_FIELDS_INVALID"):
        result = apply_offline_competition_safety({
            "safety_flag": "SAFETY_FLAG", "veto_auto_triage": True,
            "triggers": ["LESION_THRESHOLD_UNSET", trigger],
        })
        assert result["veto_auto_triage"] is True
        assert result["safety_flag"] == "SAFETY_FLAG"
        assert trigger in result["triggers"]


def test_offline_policy_preserves_non_veto_context_missing():
    result = apply_offline_competition_safety({
        "safety_flag": "SAFETY_FLAG", "veto_auto_triage": True,
        "triggers": ["LESION_THRESHOLD_UNSET", "CONTEXT_FIELDS_MISSING"],
    })
    assert result["veto_auto_triage"] is False
    assert result["triggers"] == ["CONTEXT_FIELDS_MISSING"]


def test_offline_policy_preserves_a5_veto_without_trigger_list():
    result = apply_offline_competition_safety({
        "safety_flag": "SAFETY_FLAG", "veto_auto_triage": True,
    })
    assert result["veto_auto_triage"] is True
    assert result["safety_flag"] == "SAFETY_FLAG"


def test_log_only_a0_errors_are_counted_without_blocking(tmp_path, caplog):
    records, images, output = _inputs(tmp_path, ids=("a0-raises", "a0-error"))

    def a0_runner(image, metadata):
        if metadata["image_id"] == "a0-raises":
            raise RuntimeError("A0 internal detail")
        return {"status": "ERROR", "reason_code": "PROCESSING_ERROR"}

    with caplog.at_level(logging.ERROR, logger="backend.submission"):
        result = run_submission(
            records, images, output, SubmissionConfig(0.95), official=False,
            a0_runner=a0_runner, a2_factory=lambda: FakeModel(),
        )
    assert result["a0_mode"] == "log-only"
    assert result["a0_result_distribution"] == {"ERROR": 2}
    assert result["a0_error_count"] == 2
    assert result["fallback_count"] == 0
    assert "image_id=a0-raises" in caplog.text
    assert "A0 internal detail" in caplog.text
    assert output.exists()


def test_submission_config_records_exact_offline_policy():
    config = SubmissionConfig(0.95)
    assert config.a0_mode == "log-only"
    assert config.as_dict() == {
        "CONF_TAU": 0.95,
        "MARGIN_TAU": 0.15,
        "MANDATORY_REFER": ["akiec", "bcc", "mel"],
        "DERMAGUARD_LESION_REFER_THRESHOLD": None,
        "a0_mode": "log-only",
        "a3_reliability_veto": True,
        "a3_conflict_veto": True,
        "offline_bypassed_a5_trigger": "LESION_THRESHOLD_UNSET",
        "live_auto_triage_enabled": False,
    }


@pytest.mark.parametrize(
    "raw,expected",
    [("42.0", 42), ("", None), ("NaN", None), (float("nan"), None),
     ("not-a-number", "not-a-number"), ("150", 150)],
)
def test_submission_metadata_age_normalization_preserves_invalid_values(raw, expected):
    metadata = _metadata("img", {"age": raw, "sex": " female ", "localization": " arm "})
    assert metadata["age"] == expected
    assert metadata["sex"] == "female"
    assert metadata["lesion_location"] == "arm"


def test_submission_metadata_defaults_missing_fields_to_none():
    assert _metadata("img", {"age": "NaN", "sex": "", "localization": "n/a"}) == {
        "image_id": "img", "age": None, "sex": None, "lesion_location": None,
    }


def test_submission_propagates_associated_metadata_to_a4_without_ground_truth(tmp_path):
    from backend.agents.a4_context import analyze_context

    records = tmp_path / "records.csv"
    images = tmp_path / "images"
    images.mkdir()
    rows = [
        {"image_id": "second", "age": "150", "sex": "female", "localization": "leg", "dx": "mel"},
        {"image_id": "first", "age": "42.0", "sex": "male", "localization": "scalp", "dx": "nv"},
        {"image_id": "missing", "age": "NaN", "sex": "", "localization": "n/a", "dx": "bcc"},
    ]
    with records.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    image_bytes = {"second": b"image-second", "first": b"image-first", "missing": b"image-missing"}
    for image_id, content in image_bytes.items():
        (images / f"{image_id}.jpg").write_bytes(content)

    full_probs = {label: (0.95 if label == "nv" else 0.05 / 6) for label in (
        "akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"
    )}
    native = {**NATIVE, "probs": full_probs}
    seen_agents = []
    seen_context = []
    model = FakeModel(native)
    output = tmp_path / "health_submission.csv"
    result = run_submission(
        records, images, output, SubmissionConfig(0.95), official=False,
        a0_runner=lambda image, metadata: seen_agents.append(("A0", image, metadata)) or {"status": "VALID"},
        a1_runner=lambda image, metadata: seen_agents.append(("A1", image, metadata)) or A1_PASS,
        a2_factory=lambda: model,
        a3_runner=lambda image, metadata: seen_agents.append(("A3", image, metadata)) or A3_OK,
        context_runner=lambda **metadata: seen_context.append(metadata) or analyze_context(**metadata),
    )

    assert model.calls == [image_bytes["second"], image_bytes["first"], image_bytes["missing"]]
    assert seen_context == [
        {"age": 150, "sex": "female", "lesion_location": "leg"},
        {"age": 42, "sex": "male", "lesion_location": "scalp"},
        {"age": None, "sex": None, "lesion_location": None},
    ]
    for _agent, image, metadata in seen_agents:
        assert metadata["image_id"] in image.decode()
        assert "dx" not in metadata
    output_rows = validate_submission_csv(output, ["second", "first", "missing"], official=False)
    assert [row["image_id"] for row in output_rows] == ["second", "first", "missing"]
    assert [row["decision"] for row in output_rows] == ["REFER", "AUTO_TRIAGE", "AUTO_TRIAGE"]
    assert result["rows_with_missing_patient_context"] == 1


def test_offline_run_keeps_a3_threshold_unset_even_if_live_env_setting_exists(tmp_path, monkeypatch):
    import backend.submission as submission_module

    records, images, output = _inputs(tmp_path)
    full_probs = {label: (0.95 if label == "nv" else 0.05 / 6) for label in (
        "akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"
    )}
    native = {**NATIVE, "probs": full_probs}
    monkeypatch.setattr(submission_module, "settings", Settings(0.8, 0.2, 10_000))
    result = run_submission(
        records, images, output, SubmissionConfig(0.95), official=False,
        a0_runner=lambda *_: {"status": "VALID"}, a1_runner=lambda *_: A1_PASS,
        a2_factory=lambda: FakeModel(native), a3_runner=lambda *_: A3_OK,
        context_runner=lambda **_: A4_OK,
    )
    rows = validate_submission_csv(output, ["img1"], official=False)
    assert rows[0]["decision"] == "AUTO_TRIAGE"
    assert result["thresholds"]["DERMAGUARD_LESION_REFER_THRESHOLD"] is None


@pytest.mark.parametrize(
    "error,expected_decision",
    [(ValueError("unreadable image"), "RE_IMAGE"), (RuntimeError("device failure"), "REFER")],
)
def test_fallbacks_are_logged_and_block_csv(tmp_path, caplog, error, expected_decision):
    model = FakeModel(error=error)
    with caplog.at_level(logging.ERROR, logger="backend.submission"):
        with pytest.raises(SubmissionBlockedError) as caught:
            _run(tmp_path, model=model)
    assert caught.value.summary["fallback_count"] == 1
    assert caught.value.summary["decision_distribution"] == {expected_decision: 1}
    assert caught.value.summary["class_distribution"] == {"nv": 1}
    assert "image_id=img1" in caplog.text
    assert type(error).__name__ in caplog.text
    assert not (tmp_path / "health_submission.csv").exists()
    saved_summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert saved_summary["fallback_count"] == 1
    assert "placeholder" in saved_summary["fallback_label_note"]


def test_model_initialization_error_aborts_without_image_fallback(tmp_path):
    records, images, output = _inputs(tmp_path)
    with pytest.raises(ModelInitializationError):
        run_submission(records, images, output, SubmissionConfig(0.95), official=False, a2_factory=lambda: (_ for _ in ()).throw(FileNotFoundError("weights")))
    assert not output.exists()


def test_missing_image_still_calls_a2_and_blocks_submission(tmp_path):
    records, images, output = _inputs(tmp_path)
    (images / "img1.jpg").unlink()
    model = FakeModel()
    with pytest.raises(SubmissionBlockedError) as caught:
        run_submission(
            records, images, output, SubmissionConfig(0.95), official=False,
            a2_factory=lambda: model,
        )
    assert model.calls == [b""]
    assert caught.value.summary["fallback_kinds"] == {"unreadable_image": 1}


def test_invalid_a2_numeric_output_is_a_blocking_inference_fallback(tmp_path):
    model = FakeModel({**NATIVE, "conf": "not-a-number"})
    with pytest.raises(SubmissionBlockedError) as caught:
        _run(tmp_path, model=model)
    assert caught.value.summary["fallback_kinds"] == {"inference_error": 1}


@pytest.mark.parametrize("mode,expected_calls", [("disabled", 0), ("log-only", 1)])
def test_a0_modes_do_not_control_submission_decision(tmp_path, mode, expected_calls):
    calls = []
    a0_runner = lambda *_: calls.append("called") or {"status": "INVALID", "reason_code": "NOT_DERMOSCOPIC"}
    output, _, result, _ = _run(tmp_path, config=SubmissionConfig(0.95, a0_mode=mode), a0=a0_runner)
    assert len(calls) == expected_calls
    assert validate_submission_csv(output, ["img1"], official=False)[0]["decision"] == "AUTO_TRIAGE"
    if mode == "log-only":
        assert result["a0_result_distribution"] == {"INVALID": 1}
        assert result["a0_per_image"] == [{
            "image_id": "img1", "status": "INVALID",
            "reason_code": "NOT_DERMOSCOPIC", "error": False,
        }]


def test_csv_requires_exact_contract(tmp_path):
    output = tmp_path / "health_submission.csv"
    output.write_text("image_id,predicted_label,decision\na,nv,AUTO_TRIAGE\nb,bcc,REFER\n", encoding="utf-8")
    assert len(validate_submission_csv(output, ["a", "b"], official=False)) == 2
    output.write_text("predicted_label,image_id,decision\nnv,a,AUTO_TRIAGE\n", encoding="utf-8")
    with pytest.raises(ValueError, match="header"):
        validate_submission_csv(output, ["a"], official=False)


def test_csv_validation_rejects_missing_duplicate_invalid_and_null(tmp_path):
    output = tmp_path / "bad.csv"
    cases = [
        ("image_id,predicted_label,decision\na,nv,AUTO_TRIAGE\n", ["a", "b"], "row count"),
        ("image_id,predicted_label,decision\na,nv,AUTO_TRIAGE\na,nv,REFER\n", ["a", "b"], "duplicate"),
        ("image_id,predicted_label,decision\na,nv,AUTO_TRIAGE\nc,nv,REFER\n", ["a", "b"], "match"),
        ("image_id,predicted_label,decision\na,unknown,AUTO_TRIAGE\n", ["a"], "predicted_label"),
        ("image_id,predicted_label,decision\na,nv,UNKNOWN\n", ["a"], "decision"),
        ("image_id,predicted_label,decision\na,nv,\n", ["a"], "blank"),
        ("image_id,predicted_label,decision\na,nv\n", ["a"], "null"),
        ("image_id,predicted_label,decision\na,nv,AUTO_TRIAGE,extra\n", ["a"], "extra"),
    ]
    for content, ids, message in cases:
        output.write_text(content, encoding="utf-8")
        with pytest.raises(ValueError, match=message):
            validate_submission_csv(output, ids, official=False)


def test_official_ids_must_be_exactly_200_unique(tmp_path):
    records = tmp_path / "records.csv"
    with records.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image_id"])
        writer.writerows([[f"id-{i}"] for i in range(200)])
    assert len(read_official_ids(records)) == 200
    with records.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image_id"])
        writer.writerows([[f"id-{i}"] for i in range(199)])
    with pytest.raises(ValueError, match="exactly 200"):
        read_official_ids(records)


def test_official_csv_requires_and_accepts_exactly_200_rows(tmp_path):
    ids = [f"official-{i}" for i in range(200)]
    output = tmp_path / "health_submission.csv"
    with output.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["image_id", "predicted_label", "decision"])
        writer.writeheader()
        writer.writerows({"image_id": image_id, "predicted_label": "nv", "decision": "REFER"} for image_id in ids)
    assert len(validate_submission_csv(output, ids)) == 200
    with pytest.raises(ValueError, match="exactly 200"):
        validate_submission_csv(output, ids[:199])


def test_confidence_threshold_must_be_explicit_and_supported():
    with pytest.raises(ValueError, match="explicitly selected"):
        SubmissionConfig(None)
    assert SubmissionConfig(0.95).confidence_tau == 0.95
    with pytest.raises(ValueError, match="0.95"):
        SubmissionConfig(0.90)


def test_records_id_whitespace_is_preserved_exactly(tmp_path):
    records = tmp_path / "records.csv"
    with records.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["image_id"])
        writer.writerows([[f" id-{i} "] for i in range(200)])
    ids = read_official_ids(records)
    assert ids[0] == " id-0 "
    assert ids[-1] == " id-199 "


def test_submission_csv_preserves_official_image_id_exactly(tmp_path):
    exact_id = " image-with-spaces "
    output, _, _, _ = _run(tmp_path, ids=(exact_id,))
    rows = validate_submission_csv(output, [exact_id], official=False)
    assert rows[0]["image_id"] == exact_id


def test_failed_rerun_archives_stale_csv_and_blocks_new_one(tmp_path):
    records, images, output = _inputs(tmp_path)
    output.write_text("old successful CSV", encoding="utf-8")
    model = FakeModel(error=RuntimeError("inference failed"))
    with pytest.raises(SubmissionBlockedError):
        _run(tmp_path, model=model)
    assert not output.exists()
    archived = list(tmp_path.glob("health_submission.stale-*.csv"))
    assert len(archived) == 1
    assert archived[0].read_text(encoding="utf-8") == "old successful CSV"


def test_unset_a5_lesion_threshold_vetoes_with_explicit_reason():
    from backend.agents.a5_safety import review_safety

    config = Settings(0.95, None, 10_000)
    safety = review_safety(A1_PASS, normalize_a2_output(NATIVE), A3_OK, A4_OK, config=config)
    assert safety["veto_auto_triage"] is True
    assert "LESION_THRESHOLD_UNSET" in safety["triggers"]
    assert SubmissionConfig(0.95).as_dict()["DERMAGUARD_LESION_REFER_THRESHOLD"] is None
