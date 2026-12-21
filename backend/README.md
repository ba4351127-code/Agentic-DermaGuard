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

Select `--confidence-tau` explicitly as `0.90` or `0.95`; `0.95` is the proposal and remains pending team approval. `MARGIN_TAU=0.15` and mandatory referrals (`mel`, `bcc`, `akiec`) are centralized in `backend/submission_config.py`. The decision order is A1 failure → `RE_IMAGE`; confidence below threshold → `REFER`; margin below threshold → `REFER`; mandatory class → `REFER`; A5 safety veto → `REFER`; otherwise `AUTO_TRIAGE` in competition mode. A3/A4 findings flow through the existing A5 review. Existing A5 behavior also vetoes auto triage when its configured lesion referral threshold is unset. No validation report establishes a lesion suspicion threshold; the `0.70` value in `notebooks/notebook_a5_safety_check.py` is a unit-test fixture, not a validated policy. The competition summary records the active `DERMAGUARD_LESION_REFER_THRESHOLD`; when unset, A5 vetoes all automatic triage until the team selects and validates this threshold. A0 can be `disabled` or `log-only`; it never gates this competition path. A2 still runs for every image even when A1 fails, and its top class remains in rows decided `RE_IMAGE`.

If A2 raises `ValueError("unreadable image")`, the diagnostic row uses `nv` with `RE_IMAGE`. Other per-image inference errors use placeholder `nv` with `REFER`. A2 model initialization errors abort before image processing. Every fallback is logged with its `image_id` and exception, summarized, and blocks CSV generation. A previous `health_submission.csv` is archived to a uniquely named `health_submission.stale-*.csv` at run start, so a failed rerun cannot leave it under the success filename. `nv` in a fallback summary is a placeholder, not a successful model prediction. Never submit a CSV with fallbacks.

From the repository root, after placing the official `records.csv` and images in the specified locations, configure the A2 artifacts and run (the 0.95 choice below is illustrative pending approval):

```powershell
$env:A2_MODEL_DIR = (Resolve-Path 'models\a2').Path
python scripts\generate_submission.py `
  --records 'C:\path\to\records.csv' `
  --images 'C:\path\to\official-images' `
  --confidence-tau 0.95 `
  --a0-mode disabled
```

The `--confidence-tau` option is required; there is no implicit official threshold. Use `--a0-mode log-only` to run A0 and log its result without blocking A1/A2. Do not tune these settings on hidden data. Member 1's checked-in validation prediction file currently lives on `feature/ml-backend`; its 1,942-row results reproduce 87.3326% A2 accuracy and 0.774965 macro F1. That validation set and these derived batch-policy counts are not official 200-image competition results.

The 811 `AUTO_TRIAGE` candidate in `experiment_outputs/validation_policy_comparison/policy_comparison_report.md` came from a validation-only experiment that bypassed the `LESION_THRESHOLD_UNSET` veto. No numerical A3 threshold was approved. Current A5 safety policy still blocks `AUTO_TRIAGE` while that threshold is unset; production A5 thresholds and safety checks remain unchanged.
