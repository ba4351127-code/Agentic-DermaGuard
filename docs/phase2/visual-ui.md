# Phase 2 Visual Analysis & Frontend Handoff

Branch `feature/visual-analysis-ui` starts at `72f52550048a216401df02121cff29fa026984b5`.

## Navigation & UI Architecture

- **Primary Navigation (`frontend/index.html`, `frontend/static/js/workspace.js`):** Simplified to 4 links: `Home`, `New Screening`, `History`, and `Profile`. Informational sections (`How It Works`, `About`, `Architecture`) are moved out of the main navigation menu.
- **Screening & Progress (`frontend/static/js/screening.js`, `frontend/static/js/events.js`):** Connects to `/api/v2/screenings` and `/api/v2/screenings/{id}/events` (SSE) to display real backend stage transitions, completion, warnings, and failures as they occur, with fallback to `/predict` for synchronous screening.
- **Results & Explainability (`frontend/static/js/viewer.js`, `frontend/static/js/records.js`):**
  - Leads with image quality status, main finding, reason for decision, and recommended next step.
  - Raw scores, probability bars, margins, model versions, and agent outputs are placed inside a collapsible **Advanced Details** section.
  - Interactive viewer supports original, quality overlay, segmentation mask, and Grad-CAM heatmap views, opacity controls, zoom, and a before-and-after comparison slider.
  - Responsive History, Comparison, and Profile views include dated thumbnails, scan selection, PDF report downloads (`/api/v2/screenings/{id}/report.pdf`), and deletion controls (`DELETE /api/v2/screenings/{id}`).

## Visual Evidence Producer (`frontend/static/visual_assets/evidence.py`)

Exports `quality_overlay(screening_id, image_bytes, result)` and `segmentation_mask(screening_id, image_bytes, result)` for integration with `backend.history.api.configured_router`:

- **Quality Overlay (`quality_overlay`):**
  - Detects local blur in 4x4 grid tiles and marks blurred regions in blue (`#4285E8`), plus whole-image blur reporting (`whole_image_blur`).
  - Distinct color-coded overlays for low light (`#8058BA`), overexposure (`#ED883B`), and glare (`#E9CF32`), with normalized `0..1` bounding boxes, text labels, and a color legend.
  - Explicitly reports `obstruction.available = false` when dark texture alone cannot identify an obstruction.
- **Segmentation Mask (`segmentation_mask`):**
  - Produces a single-channel label PNG (`0 = Background`, `1 = Estimated lesion`) at source dimensions, boundary highlight, reliability flags (`uncertain_lesion_segmentation`, `candidate_touches_frame`), and measured lesion features (`asymmetry`, `border_irregularity`, `color_variation`).
  - Sets `mask_reliable = False` so heuristic masks are never used for unverified longitudinal comparison.

## Verification

- `python -m pytest frontend/tests/test_visual_evidence.py -q`: verifies mask geometry, quality overlay colors/flags, global blur handling, and failure degradation (`2 passed, 1 skipped` without external `DERMAGUARD_TEST_IMAGE`).
- `frontend/tests/browser_review.py`: Playwright end-to-end UI acceptance review against mocked `/predict` and `/api/v2` routes, generating synthetic verification screenshots (`desktop-home.png`, `synthetic-source.png`, `quality-overlay.png`, `segmentation-mask.png`, `lesion-boundary.png`).
