# Render and Vercel release

## Backend: Render

Create the service from this repository and use the root `render.yaml` Blueprint. The Docker image starts one Uvicorn worker and initializes only the pinned A0/A2 artifacts listed in `manifest.json`. Set `MODEL_REPO` to the private model repository, `MODEL_REVISION` to its immutable 40 character commit SHA, and `MODEL_READ_TOKEN` to a read only token. The token is removed from the process environment immediately after startup retrieval. The service downloads no caller supplied paths or URLs and checks all nine files against their expected size and SHA-256.

Do not upload private artifacts until their owner has authorized it. The source repository contains the manifest and model code, not the private deployment bundle.

`SEQUENTIAL_MODELS=1` maps one A2 checkpoint into memory for each forward pass and immediately releases it. `SEQUENTIAL_A0=1` applies the same policy to A0. The model architectures, checkpoints, preprocessing, ensemble order, probability averaging, temperature scaling, thresholds, and safety rules remain unchanged. Keep the live automatic triage thresholds unset.

Render Free has a 512 MiB RAM limit. The prior measured peak was 729 MiB. With both sequential flags and three repeated real inferences, the local process peaked at 519.2 MiB, so the Free plan is not supported by the measured evidence. The Blueprint selects `1c-2g` to leave runtime memory headroom. Provisioning that paid plan requires explicit approval; do not deploy this Blueprint until approval is granted.

## Frontend: Vercel

Link the existing `dermaguard-atlas` Vercel project to this repository and set its Root Directory to `frontend`, Framework Preset to `Other`, and Build Command to none. The static app is served from `frontend/index.html`.

After Render creates the service, set `window.DERMAGUARD_API_BASE_URL` in `frontend/static/js/api-config.js` to the exact HTTPS origin from Render, with no trailing slash. Set Render `FRONTEND_ORIGIN` to `https://dermaguard-atlas.vercel.app`. Redeploy the backend after changing either origin. The browser sends image and optional patient context fields directly to Render; reports remain in the current browser tab.

## Verification and rollback

Verify the public Render `/health` response, the preflight CORS response from the Vercel origin, and `/predict` using only approved development images. Check the required `REFER`, `RE_IMAGE`, and `INVALID_INPUT` outcomes, seven agent evidence panels, patient metadata, final rationale, and disabled live `AUTO_TRIAGE`. Do not use official hidden-test data or regenerate the official submission CSV.

Rollback the Vercel deployment to the previous production deployment in the Vercel dashboard or with `vercel rollback`. In Render, redeploy the previous known good deployment from the service's Events page. Keep the last known good release branch and commit available; do not rewrite shared history.
