# Phase 2 explainability handoff

Branch `feature/explainable-ai` starts at `72f52550048a216401df02121cff29fa026984b5`. The feature is a set of importable services. Router registration, authenticated storage and rendering belong to integration.

## Grad-CAM

`backend/visuals/gradcam.py` exports `generate_gradcam(source, prediction=None, *, agent=None) -> Attribution`. Supply accepted image bytes and the completed screening's native `result["agents"]["A2"]` for **the same bytes**. The integrated A2 mapping preserves the native keys. The prediction argument is trusted internal data and must never come from a client. Omitting it calls the resident A2 predictor. An injected agent is optional. Skip the call when the pipeline ended before A2.

```python
from backend.visuals.gradcam import generate_gradcam

visual = generate_gradcam(image_bytes, result["agents"]["A2"])
if visual.metadata["available"]:
    url = f"/api/v2/screenings/{screening_id}/visuals/gradcam_heatmap"
    listing = {"screening_id": screening_id, "assets": [dict(visual.metadata, url=url)]}
    # Persist visual.overlay_png privately; serve these bytes at the authorized URL.
else:
    listing = {"screening_id": screening_id, "assets": [], "gradcam_status": visual.metadata}
```

The binary outputs are a metadata-stripped RGB reference PNG, an 8-bit single-channel intensity PNG (0–255), and the 45% viridis overlay PNG. Each has the decoded source raster dimensions. Frozen A2 converts to RGB, stretches the full rectangle to 224 × 224, tensors it and applies the configured channel normalization. It does not rotate for EXIF or crop. The adapter calls A2's actual loader and transform, then interpolates each positive component map back over the whole decoded rectangle. Display the supplied reference and overlay together. If the UI rotates an original upload according to EXIF, apply the identical display transform to all three raster products.

The target is the highest-scoring class of the calibrated ensemble. A2 averages component softmax probabilities, then applies temperature scaling. For that class, each map weights the final spatial channels by their global-average gradients of the component softmax probability. The adapter sums the positive maps before a single min–max normalization. This visualizes component support for the ensemble winner before calibration. The method does not decompose the calibrated probability. A component can contribute even when its own winning class differs.

| Frozen component | Spatial layer |
| --- | --- |
| ResNet-18 and ResNet-50 | Output of layer4 |
| EfficientNet-B0 and MobileNet-V3-Large | Output of features |
| DenseNet-121 | Final dense block before norm5 |

The metadata names each contributor and any component omitted for unsupported architecture or a spatially constant map. A processing failure or absence of usable maps yields an unavailable capability. The per-network lock covers the hook, forward pass, activation gradient, cleanup and optional sequential checkpoint mapping. Ordinary prediction takes that same lock. A detached activation bounds the gradient graph to the classifier tail. The adapter uses autograd.grad, releases the hook in finally and leaves model parameters untouched.

The UI legend uses purple (#440154), green (#21918c) and yellow (#fde725) for low, middle and high relative attribution within one image. Show the returned note with the overlay. The low-resolution feature grid limits localization. Colours cannot measure disease severity, establish a boundary or compare severity across screenings.

## Prediction explanations

`backend/explainability/predictions.py` exports `explain_prediction(label, confidence) -> dict`. Pass the native A2 pred and conf. The return includes the full label, description, meaning, exact numerical confidence, plain-language `confidence_category` (`High confidence` >= 0.80, `Moderate confidence` >= 0.50, `Low confidence` < 0.50 — informational display only, retaining all existing decision thresholds), confidence note, limitations and general next steps. Unknown labels and invalid scores raise ValueError. Existing aggregate validation scores and saved predictions do not define evaluated patient-facing confidence bands, and the adapter applies no decision cutoffs.

Descriptions were checked against the dataset taxonomy and public dermatology references. Independent clinician sign-off is outstanding. [ISIC class definitions](https://challenge.isic-archive.com/landing/2018/47/), [DermNet on pigmented lesions](https://dermnetnz.org/topics/pigmented-skin-lesions), [DermNet on dermatofibroma](https://dermnetnz.org/topics/dermatofibroma), [AAD on diagnostic assessment](https://www.aad.org/public/diseases/skin-cancer/types/common/melanoma/diagnose-treat).

## Historical comparison

`backend/explainability/comparison.py` exports `compare_lesions(baseline_image, current_image, baseline_mask, current_mask, *, baseline_quality, current_quality) -> dict`. The result goes in the draft contract's `comparison.lesion` field. Accepts encoded bytes, PIL images or uint8 arrays (RGB for colour images). Each mask uses stored source-raster coordinates with 0 for background and 1 for lesion. Both quality dictionaries must contain literal true for image_reliable and mask_reliable, supplied by trusted quality and segmentation adapters. Missing evidence, masks or failed checks yield a reason, limitations and no measurements.

The service applies each source's EXIF orientation to both image and mask. At up to 640 pixels on the long side, it rejects unsuitable exposure or blur, clipped or fragmented masks and implausible mask sizes. Background ORB features outside a dilated mask anchor a RANSAC similarity transform from current to baseline. The service checks match count, inlier fraction, spatial coverage, scale, perspective disagreement, common field of view and registered background colour consistency. Images use linear warping and masks use nearest-neighbour warping. These engineering checks have synthetic test coverage. They cannot establish lesion identity, validate a segmentation algorithm, or rule out local lighting changes and skin deformation.

| Field | Meaning |
| --- | --- |
| overlap_iou | Intersection over union of registered outlines |
| area_delta_fraction | Current registered mask pixels / baseline mask pixels minus one |
| elongation_delta | Difference in major/minor axis ratios from filled-mask second moments |
| border_irregularity_delta | Difference in perimeter divided by the circumference of an equal-area circle |
| colour_spread_delta_lab | Difference in the Euclidean norm of within-mask CIELAB channel standard deviations |

Signed differences are current minus baseline. Resampling can alter border and colour values even when synthetic geometry is preserved. No physical measurement or clinical interpretation is available.

For a generated 360 × 240 image rotated 7 degrees and scaled 1.04, the API-compatible lesion metrics included the following values (rounded here).
```json
{"available":true,"method":"background ORB and RANSAC similarity registration","overlap_iou":0.99945,"area_delta_fraction":0.0,"elongation_delta":-0.00087,"border_irregularity_delta":0.00659,"colour_spread_delta_lab":1.98203,"reliability":"passed_checks","reasons":[],"summary":"The current outline covers 1.00 times the earlier outlined area. The outlines overlap across 99.9% of their combined area.","note":"Lighting, camera angle, distance and mask errors can affect these measurements. They cannot establish clinical change.","limitations":["Lighting, camera angle, distance and mask errors can affect these measurements. They cannot establish clinical change."]}
```

## Workstream integration

- **Visual analysis / UI** supplies a source-size single-channel segmentation PNG with a labels legend such as `[{"id":0,"name":"background","color":"#000000"},{"id":1,"name":"lesion","color":"#ffffff"}]`. Values in the PNG are label IDs. Supply a mask reliability flag for each view. Frozen A2 has classification heads only. Omit segmentation when the producer cannot supply a reliable mask.
- **Quality overlay producer** supplies a source-size binary PNG asset with kind quality_overlay and a quality object containing status and flags. Each verified localized flag carries code, severity and bounds. Divide the original raster rectangle's left and width by source width, and its top and height by source height. Bounds must fit inside the unit square. Display a severity/colour legend. Phase 1 whole-image flags alone do not locate a defect. Omit the overlay and report capability unavailable if localized evidence is missing.
- **History / API** verifies the two completed screenings belong to the caller and refer to the intended lesion before invoking the service. Populate interval_days, both screening summaries, prediction_changed and confidence_delta at that layer. Place the returned metrics under lesion. Serve the overlay privately with no-store caching and keep image bytes out of JSON and events. Isolate optional visual failures from the completed screening. The Phase 1 response shape and triage logic require no edits.
- **UI / reports** display the confidence explanation, the attribution legend, and comparison limitations. For unavailable results, display the safe reason and omit the measurements. Include a comparison in a report only when selected.

## Development evidence

The real-image example uses one public image ID from the repository's A2 validation CSV, ISIC_0026769. Source credit: MILK study team, CC-BY-NC. The downloaded input's SHA-256 was 0991feedd56bf2cd8bbe7a4566bcdd1078abac9ec9361d38804debb569dd4ed7. [ISIC archive record](https://api.isic-archive.com/api/v2/images/ISIC_0026769/).

The current frozen runtime returned bcc at 0.5879658461 on these bytes. The CSV row records truth bkl and an earlier prediction akiec. Equivalence here means the **current runtime** returned the exact same prediction mapping before and after attribution. The discrepancy with the saved CSV was observed, and its cause has not been established. All five components contributed to the 600 × 450 overlay. One real image tests the adapter path only. No approved longitudinal pair with verified masks was supplied. On the real image, missing masks correctly yielded comparison unavailable.

Local examples are outside Git under `%LOCALAPPDATA%/DermaGuard/phase2-dev-examples/`: validation-original.png, validation-heatmap.png, validation-overlay.png, their synthetic counterparts, and synthetic-comparison.json. Synthetic examples use the deterministic geometric fixture in tests/phase2_explainability/fixtures.py. Both sets of heatmaps use gradients from the actual trained ensemble.

On the shared Windows CPU runtime with OMP_NUM_THREADS=2 and a resident ensemble, the measured post-prediction attribution took 0.98 s for the validation image and 0.64 s for the synthetic image, including PNG generation. Process peak working set increased from 519.0 to 529.4 MiB on the first call and stayed at that peak on the second. The synthetic registration example took 0.39 s on its first measured call. These are single-process observations, excluding initial model loading. Concurrent throughput and production memory limits require deployment measurements.

## Verification

Use the shared .venv312 interpreter with A0_MODEL_DIR and A2_MODEL_DIR set to the frozen directories. Set DERMAGUARD_TEST_IMAGE to the public validation JPEG above. Run `python -m pytest -q -rs tests`. To exercise sequential mapping in a fresh process, set SEQUENTIAL_MODELS=1 and run `python -m pytest -q tests/phase2_explainability/test_gradcam.py`. Only the new visual service uses activation gradients. No dependencies were added.

Recorded results on this worktree:

| Run | Result |
| --- | --- |
| Full suite, resident models, one approved validation image | 156 passed, 1 skipped in 12.58 s |
| Focused suite, sequential checkpoint mapping, same development image | 23 passed in 12.36 s |

The single skip is the existing A0 genuine-dermoscopy acceptance test, which requires a separate folder with at least ten samples. The focused tests cover registered shape and area, EXIF, invalid or missing masks, incompatible views, model and layer selection, source dimensions, spatial targeting, cleanup on failure, concurrent prediction/attribution, numeric confidence and JSON/binary contract boundaries. The full local feature commit is available with `git log -1 --format=%H -- docs/phase2/explainability.md`.
