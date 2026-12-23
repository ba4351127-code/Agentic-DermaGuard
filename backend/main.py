import os
import re
import io
from PIL import Image
import logging
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from backend.config import settings
from backend.pipeline import (
    AgentContractError,
    AgentProcessingError,
    AgentsNotReady,
    pipeline,
)

app = FastAPI(
    title="Agentic DermaGuard API",
    version="0.3.0",
    description="Multi-agent skin-lesion screening prototype.",
)
logger = logging.getLogger(__name__)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5500",
        "http://127.0.0.1:5500",
        "https://dermaguard-phase2.vercel.app",
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Last-Event-ID"],
)


class PredictionResponse(BaseModel):
    image_id: str
    prediction: str | None
    decision: Literal["AUTO_TRIAGE", "REFER", "RE_IMAGE", "INVALID_INPUT"]
    confidence: float | None
    class_probabilities: dict[str, float]
    agents: dict[str, dict[str, Any]]
    rationale: list[str]


@app.get("/health", tags=["operations"])
def health() -> dict[str, str]:
    return {"status": "ok", "service": "Agentic DermaGuard API"}


@app.post("/predict", response_model=PredictionResponse, tags=["prediction"])
async def predict(
    image: UploadFile = File(...),
    image_id: str | None = Form(default=None),
    age: int | None = Form(default=None, ge=0, le=120),
    sex: str | None = Form(default=None),
    lesion_location: str | None = Form(default=None),
) -> dict[str, Any]:
    suffix = Path(image.filename or "").suffix.lower()
    if suffix not in {".jpg", ".jpeg", ".png"}:
        raise HTTPException(415, "Upload a JPG, JPEG, or PNG image.")

    if image.content_type not in {"image/jpeg", "image/png", "application/octet-stream"}:
        raise HTTPException(415, "Unsupported image content type.")

    image_bytes = await image.read(settings.max_image_bytes + 1)
    if not image_bytes:
        raise HTTPException(400, "The uploaded image is empty.")
    if len(image_bytes) > settings.max_image_bytes:
        raise HTTPException(413, "The uploaded image exceeds the configured size limit.")
    # Guard decoded memory before A0. Never resize or otherwise alter a model input.
    try:
        with Image.open(io.BytesIO(image_bytes)) as header:
            if header.width * header.height > 2_100_000:
                raise HTTPException(413, "This demo accepts images up to 2.1 megapixels.")
    except Image.DecompressionBombError:
        raise HTTPException(413, "Image exceeds the safe pixel limit.") from None
    except (OSError, ValueError, SyntaxError):
        pass  # Leave unreadable image decisions to A0.

    resolved_id = image_id or Path(image.filename or "image").stem
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,128}", resolved_id):
        raise HTTPException(422, "image_id may contain letters, numbers, dot, underscore, or hyphen.")

    metadata = {
        "image_id": resolved_id,
        "age": age,
        "sex": sex,
        "lesion_location": lesion_location,
    }

    try:
        return await run_in_threadpool(
            pipeline.predict,
            image_bytes,
            resolved_id,
            metadata,
        )
    except AgentsNotReady as exc:
        logger.exception("Prediction unavailable in %s", exc.agent_id or "unknown agent")
        raise HTTPException(
            status_code=503,
            detail={
                "code": "PROCESSING_ERROR",
                "message": "Required agent or model is unavailable.",
            },
        ) from exc
    except (AgentContractError, ValueError) as exc:
        logger.exception("Prediction contract failure in %s", getattr(exc, "agent_id", None) or "unknown agent")
        raise HTTPException(
            status_code=502,
            detail={
                "code": "PROCESSING_ERROR",
                "message": "Agent output validation failed.",
            },
        ) from exc
    except AgentProcessingError as exc:
        logger.exception("Prediction processing failure in %s", exc.agent_id or "unknown agent")
        raise HTTPException(
            status_code=500,
            detail={
                "code": "PROCESSING_ERROR",
                "message": "Image analysis failed internally.",
            },
        ) from exc


_V2_AUTH_CONFIGURED = bool(
    (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_PUBLISHABLE_KEY"))
    or os.getenv("DATABASE_URL")
)
if _V2_AUTH_CONFIGURED and os.getenv("DERMAGUARD_HISTORY_DB") and os.getenv("DERMAGUARD_MODEL_VERSION"):
    from backend.history.api import configured_router
    from frontend.static.visual_assets.evidence import quality_overlay, segmentation_mask

    app.include_router(
        configured_router(
            visuals={
                "quality_overlay": quality_overlay,
                "segmentation_mask": segmentation_mask,
            }
        )
    )
