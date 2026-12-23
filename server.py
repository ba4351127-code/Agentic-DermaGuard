import asyncio
import os
from model_init import initialize

from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.formparsers import MultiPartParser

initialize()

import torch
import cv2
torch.set_num_interop_threads(1)
cv2.setNumThreads(1)
from backend.main import app, settings
from backend.agents import a0_validation, a2_diagnosis

if any(x is not None for x in (settings.auto_triage_min_confidence, settings.lesion_refer_threshold)):
    raise RuntimeError("Live thresholds must remain unset")
a0_validation._get_agent()
if len(a2_diagnosis._get_agent().models) != 5:
    raise RuntimeError("Incomplete ensemble")
print("Verified nine artifacts. A0 and all five A2 models ready.", flush=True)
origin = os.environ.get("FRONTEND_ORIGIN", "https://dermaguard-phase2.vercel.app").strip()
gate = asyncio.Semaphore(1)
limit = settings.max_image_bytes + 65536
MultiPartParser.spool_max_size = limit

@app.middleware("http")
async def protect(request, call_next):
    path = request.url.path
    if path not in ("/health", "/predict") and not path.startswith("/api/v2/"):
        return Response(status_code=404)
    if request.headers.get("origin", origin) != origin:
        return Response(status_code=403)
    if path == "/predict":
        size = request.headers.get("content-length", "")
        if not size.isdecimal() or len(size) > 9 or int(size) > limit:
            return JSONResponse({"detail":"Upload a file under 10 MB."}, 413)
        if gate.locked():
            return JSONResponse({"detail":"Screening busy. Retry shortly."}, 429)
        async with gate:
            response = await call_next(request)
    else:
        response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
)
