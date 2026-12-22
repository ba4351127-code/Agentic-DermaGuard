# Render and Vercel release

## Backend: Render

Create the service from this repository and use the root `render.yaml` Blueprint. The Docker image starts one Uvicorn worker and initializes only the pinned A0/A2 artifacts listed in `manifest.json`. The Blueprint pins `MODEL_REPO=bhavna-5/dermaguard-frozen-atlas` to revision `a6cc1c29d4cdcc3fefaa669ab975e31c7b0f0aac`; set `MODEL_READ_TOKEN` to a fine-grained, read-only token scoped to this repository. The token is removed from the process environment immediately after startup retrieval. The service downloads no caller supplied paths or URLs and checks all nine files against their expected size and SHA-256.

Do not upload private artifacts until their owner has authorized it. The source repository contains the manifest and model code, not the private deployment bundle.

`SEQUENTIAL_MODELS=1` maps one A2 checkpoint into memory for each forward pass and immediately releases it. `SEQUENTIAL_A0=1` applies the same policy to A0. The model architectures, checkpoints, preprocessing, ensemble order, probability averaging, temperature scaling, thresholds, and safety rules remain unchanged. Keep the live automatic triage thresholds unset.

Render Free has a 512 MiB RAM limit. In a Linux Docker cgroup capped at 512 MiB (with swap disabled), the optimized single-worker service used 305.3 MiB peak during startup and 341.5 MiB peak across ten consecutive real requests. That leaves 170.5 MiB below the container limit in this local measurement. Requests took 5.1–7.8 seconds with the test container capped at 0.1 CPU. The clean Linux baseline and optimized service returned byte-for-byte equivalent JSON for the representative `ISIC_0025661` inference. These measurements support attempting Render Free; confirm actual service memory after deployment and stop if it approaches the limit. CPU thread pools are capped at one thread in the image. The Blueprint uses Free only and creates one instance.

## Frontend: Vercel

Link the existing `dermaguard-atlas` Vercel project to this repository and set its Root Directory to `frontend`, Framework Preset to `Other`, and Build Command to none. The static app is served from `frontend/index.html`.

After Render creates the service, set `window.DERMAGUARD_API_BASE_URL` in `frontend/static/js/api-config.js` to the exact HTTPS origin from Render, with no trailing slash. Set Render `FRONTEND_ORIGIN` to `https://dermaguard-atlas.vercel.app`. Redeploy the backend after changing either origin. The browser sends image and optional patient context fields directly to Render; reports remain in the current browser tab.

## Verification and rollback

Verify the public Render `/health` response, the preflight CORS response from the Vercel origin, and `/predict` using only approved development images. Check the required `REFER`, `RE_IMAGE`, and `INVALID_INPUT` outcomes, seven agent evidence panels, patient metadata, final rationale, and disabled live `AUTO_TRIAGE`. Do not use official hidden-test data or regenerate the official submission CSV.

Rollback the Vercel deployment to the previous production deployment in the Vercel dashboard or with `vercel rollback`. In Render, redeploy the previous known good deployment from the service's Events page. Keep the last known good release branch and commit available; do not rewrite shared history.
