# Agentic DermaGuard backend

## Prerequisites

- Windows PowerShell and Python 3.12
- Model artifacts supplied separately. Verified local layout: `models\a0` contains `a0_config.json`, `a0_model.joblib`, and `a0_backbone.pth`; `models\a2` contains `a2_config.json` plus the five configured checkpoints (`densenet121.pth`, `efficientnet_b0.pth`, `mobilenet_v3_large.pth`, `resnet18.pth`, and `resnet50.pth`).
- Do not add model weights, datasets, `.venv*`, or bytecode to Git.

## Install and run

From the repository root:

```powershell
py -3.12 -m venv .venv312
.\.venv312\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv312\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
$env:A0_MODEL_DIR = (Resolve-Path 'models\a0').Path
$env:A2_MODEL_DIR = (Resolve-Path 'models\a2').Path
$env:DERMAGUARD_MAX_IMAGE_BYTES = '10000000'
.\.venv312\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8001
```

The verified model paths are absolute paths resolved from the repository root. Set `A0_MODEL_DIR` and `A2_MODEL_DIR` to those paths before startup. `DERMAGUARD_MAX_IMAGE_BYTES` defaults to `10000000`. Keep `DERMAGUARD_AUTO_TRIAGE_MIN_CONFIDENCE` and `DERMAGUARD_LESION_REFER_THRESHOLD` unset: automatic triage remains disabled until validation thresholds are approved. Frontend origins `http://localhost:5500` and `http://127.0.0.1:5500` are allowed by CORS.

For a read-only setup check from the repository root, run `python scripts/diagnose_backend.py` (or use the interpreter in your virtual environment). It checks dependency versions, configured artifact presence, imports, and A0/A2 initialization. Runtime failures are logged server-side with the agent name and exception traceback; public error bodies remain generic and do not expose local paths or exception details.

## Tests

```powershell
$env:A0_MODEL_DIR = (Resolve-Path 'models\a0').Path
$env:A2_MODEL_DIR = (Resolve-Path 'models\a2').Path
$env:A0_SAMPLE_DIR = (Resolve-Path '..\datasets\health-eval\Health\eval\images').Path
$env:DERMAGUARD_TEST_IMAGE = Join-Path $env:A0_SAMPLE_DIR 'ISIC_0024354.jpg'
.\.venv312\Scripts\python.exe -m pytest -q tests
```

The complete suite passed **84 tests in 151.69 seconds**, including A0’s 1,942-image acceptance test, with the provided local artifacts. `A0_SAMPLE_DIR` selects the full genuine-image set; `DERMAGUARD_TEST_IMAGE` selects the image used by A3 valid-image tests. For Windows environments where pytest’s default temp/cache paths are restricted, create a fresh writable project-local temp folder and pass it via `TEMP`, `TMP`, `--basetemp`, and pytest `cache_dir`. A0 loads the provided local backbone; A2 loads the configured local checkpoints. No model download is required with this artifact layout.

## API

`GET /health` returns HTTP 200 with `{"status":"ok","service":"Agentic DermaGuard API"}`. `POST /predict` accepts multipart `image` (JPG/JPEG/PNG), plus optional form fields `image_id` (1–128 letters, digits, dot, underscore, or hyphen), `age` (0–120), `sex`, and `lesion_location`. Successful screening outcomes return HTTP 200 and a JSON object with `image_id`, nullable `prediction`, `decision`, nullable `confidence`, `class_probabilities`, per-agent outputs, and `rationale`. Decisions include `INVALID_INPUT`, `RE_IMAGE`, and `REFER`; `AUTO_TRIAGE` remains disabled with thresholds unset. Missing image returns 422, unsupported extension/content type 415, empty image 400, oversized image 413, unavailable agent/model 503, invalid agent contract 502, and internal processing failure 500. Verified real responses for the requested 10×10 PNG, `ISIC_0024354.jpg`, and `ISIC_0025661.jpg` are in [`examples/responses.json`](examples/responses.json). In the verified REFER response, A2’s native fields including `margin`, `top3`, and `model_version` are preserved under `agents.A2`.

The outputs are research prototype screening information, not a diagnosis or substitute for professional medical assessment.

## Competition submission pipeline

`scripts/generate_submission.py` runs a standalone batch workflow. It does not call `/predict` and its competition-only `AUTO_TRIAGE` decision does not enable automatic triage in the live API. A2 keeps Member 1's native output contract (`pred`, `conf`, `margin`, `top3`, `probs`, `model_version`); the integrated API and batch pipeline add normalized aliases at their boundaries. The calibrated `probs` from A2 are used as returned; the batch pipeline does not apply temperature scaling again.

The official run reads `image_id` values from `records.csv`, requires exactly 200 nonblank unique IDs, locates each corresponding JPG/JPEG/PNG image, and writes `health_submission.csv` with exactly `image_id,predicted_label,decision`. It validates the CSV header/order, row count, unique and matching IDs, non-null fields, class labels, and decisions. A separate `health_submission_summary.json` records class and decision distributions, fallback counts, and selected thresholds. The official CSV is blocked if any inference fallback occurs.

The offline policy is fixed to `CONF_TAU=0.95`, `MARGIN_TAU=0.15`, mandatory referrals `{mel, bcc, akiec}`, and A0 `log-only`. A3's numerical lesion threshold remains unset; reliability and conflict vetoes remain enabled. The offline submission adapter removes only the `LESION_THRESHOLD_UNSET` trigger from A5 and retains every other A5 veto. It does not alter A5 itself. A0 runs for each readable image, and its per-image status, aggregate distribution, and error count are written to `health_submission_summary.json`; A0 rejection, ERROR, and raised exceptions do not affect the diagnosis or block CSV generation. A1 quality failures produce `RE_IMAGE` while preserving the A2 predicted class. A1 processing errors are system failures and block CSV generation. A2 runs for every image, including ordinary A1 quality failures.

The offline policy is separate from `/predict`: the live pipeline does not call the bypass adapter. With the live lesion threshold unset, the existing A5/A6 live path continues to block `AUTO_TRIAGE`. No production A5 threshold, A6 logic, model, calibration, or inference path was changed. Member 1 approved this offline option; Member 2 agrees with the configuration subject to formal team approval.

CSV metadata is keyed by `image_id` and kept in record order. A4 receives normalized age (`42.0` becomes integer `42`), sex, and `localization` mapped to `lesion_location`. Blank and NaN-like values become missing; invalid nonmissing ages remain present for A4 to mark invalid. Only these fields and `image_id` are passed to agents; `dx` is used only by development evaluation.

Reproduce the policy-level check from the repository root with `python scripts\verify_submission_policy_equivalence.py`. It uses saved calibrated A2 predictions and decisions as the reference, recomputes A1/A3/A4 evidence, and evaluates the implemented offline adapter. It does not run A0 or A2 inference. Any fallback field in that original candidate is reported as a saved reference field, not as a newly measured fallback count. This check writes per-image and summary reports under `experiment_outputs/validation_policy_comparison/`.

The policy-level check matched all 1,942 image IDs, predicted classes, and decisions (0 class mismatches; 0 decision mismatches): 811 `AUTO_TRIAGE`, 1,014 `REFER`, and 117 `RE_IMAGE`; 807 correct and 4 incorrect auto-triage results (99.5068% accuracy); 4 incorrect malignant cases, including 3 melanomas. These are development-validation estimates and do not establish clinical safety. No numerical A3 threshold has been validated.

For actual frozen-model inference, run `python scripts\verify_submission_end_to_end.py` using the repository `.venv312` environment. This uses the same `run_submission` execution path with the 1,942 participant development images, local A0/A2 checkpoints, current A1/A3/A4/A5 code, and log-only A0. It writes `end_to_end_inference_report.json`, `end_to_end_inference_report.md`, and `end_to_end_per_image_comparison.csv` under `experiment_outputs/validation_policy_comparison/`; generated submission and summary CSV/JSON files there are verification outputs only.

The actual run processed 1,942 images in 670.58 seconds: 810 `AUTO_TRIAGE`, 1,015 `REFER`, 117 `RE_IMAGE`; 806 correct and 4 incorrect auto-triage cases, including 4 malignant and 3 melanoma cases. A0 returned 1,930 `VALID` and 12 `INVALID` (1 `NOT_DERMOSCOPIC`, 11 `OUT_OF_DISTRIBUTION`), with 0 A0 errors. There were 0 A1/A3/safety processing errors and 0 inference fallbacks. Compared with the policy-level reference, one class differed (`ISIC_0025956`) and one decision differed (`ISIC_0026592`). The former is a near tie: saved batched validation output ranked `mel` at 0.40540138, while live image-only inference ranked `nv` at 0.4053305984; both margins were below 0.15 and both decisions were `REFER`. For `ISIC_0026592`, the class remained `nv`, but actual confidence 0.9499795437 fell just below 0.95 while the saved value 0.95000935 was just above it, yielding actual `REFER` versus saved `AUTO_TRIAGE`. The A1/A3/A4 evidence had no other veto. The original notebook's 20-image check recorded up to 0.0011 confidence difference between cached batch validation output and image-only inference, consistent with these small per-image numerical differences. No policy or model was changed to remove them.

The run used A0 `a0-v1`, A2 `a2-ensemble-v1`, Python 3.12.10, scikit-learn 1.6.1, and torch 2.14.1+cpu. The earlier scikit-learn 1.6.1-versus-1.8.0 warnings came from Python 3.14; the provided A0 artifacts declare scikit-learn 1.6.1, which matches `.venv312`. No scikit-learn version warning occurred in this run. Two `ResourceWarning`s reported unclosed A0/A2 config JSON handles in their existing agent implementations; those frozen files were not changed.

If A2 raises `ValueError("unreadable image")`, the diagnostic row uses `nv` with `RE_IMAGE`. Other per-image inference errors use placeholder `nv` with `REFER`. A2 model initialization errors abort before image processing. Every fallback is logged with its `image_id` and exception, summarized, and blocks CSV generation. A previous `health_submission.csv` is archived to a uniquely named `health_submission.stale-*.csv` at run start, so a failed rerun cannot leave it under the success filename. `nv` in a fallback summary is a placeholder, not a successful model prediction. Never submit a CSV with fallbacks.

From the repository root, after placing the official `records.csv` and images in the specified locations, configure the A2 artifacts and run the approved 0.95 offline policy:

```powershell
$env:A2_MODEL_DIR = (Resolve-Path 'models\a2').Path
python scripts\generate_submission.py `
  --records 'C:\path\to\records.csv' `
  --images 'C:\path\to\official-images' `
  --confidence-tau 0.95
```

The `--confidence-tau` option is required and only `0.95` is supported. A0 runs in `log-only` mode for every readable image. Do not tune these settings on hidden data. The 1,942-row development validation set and derived batch-policy counts are not official 200-image competition results.
