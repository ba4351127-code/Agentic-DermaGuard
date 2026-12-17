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
