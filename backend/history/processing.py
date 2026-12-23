"""One bounded inference worker per laptop process. No queue of waiting images."""

import io
import json
import threading
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from types import FunctionType

from PIL import Image
from pydantic import BaseModel, Field
from backend import pipeline as original
from backend.history.errors import Problem

AGENTS = tuple(f"A{i}" for i in range(7))
VISUALS = ("gradcam_heatmap", "quality_overlay", "segmentation_mask")


def observed_predict(image, metadata, transition):
    # Bind only this invocation's dispatchers. Legacy callers and module globals
    # keep their original functions, including under concurrent /predict requests.
    predict = original.DermaGuardPipeline.predict
    bindings = predict.__globals__.copy()
    previous = None
    visited = set()

    def observe(dispatch):
        def call(stage, *args, **kwargs):
            nonlocal previous
            if previous:
                transition(previous, "completed")
            previous = stage
            visited.add(stage)
            transition(stage, "running")
            return dispatch(stage, *args, **kwargs)

        return call

    for name in ("_run_module_agent", "_run_step"):
        bindings[name] = observe(bindings[name])
    run = FunctionType(predict.__code__, bindings)
    try:
        result = run(original.pipeline, image, metadata["image_id"], metadata)
    except Exception as exc:
        failed = getattr(exc, "agent_id", None) or previous
        if previous and previous != failed:
            transition(previous, "completed")
        if failed in AGENTS:
            visited.add(failed)
            transition(failed, "failed")
        for stage in AGENTS:
            if stage not in visited:
                transition(stage, "skipped")
        raise
    transition(previous, "completed")
    for stage in AGENTS:
        if stage not in visited:
            transition(stage, "skipped")
    return result


class Bounds(BaseModel):
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)


class QualityFlag(BaseModel):
    code: str
    severity: str
    bounds: Bounds


class Quality(BaseModel):
    status: str
    flags: list[QualityFlag]


class Label(BaseModel):
    id: int = Field(ge=0, le=255)
    name: str
    color: str


def checked_visual(kind, output, dimensions):
    content, metadata = output
    if len(content) > 16_000_000:
        raise ValueError("Oversized asset")
    with Image.open(io.BytesIO(content)) as im:
        if im.format != "PNG" or im.size != dimensions:
            raise ValueError("Invalid visual geometry")
        if kind == "segmentation_mask" and im.mode not in ("1", "L", "P"):
            raise ValueError("Invalid mask")
        im.verify()
    fields = {
        "gradcam_heatmap": ("target_class", "method", "model_version"),
        "quality_overlay": ("quality",),
        "segmentation_mask": ("labels",),
    }[kind]
    public = {key: metadata[key] for key in fields}
    if kind == "quality_overlay":
        public["quality"] = Quality.model_validate(metadata["quality"]).model_dump()
    if kind == "gradcam_heatmap" and not all(
        isinstance(v, str) and v for v in public.values()
    ):
        raise ValueError("Incomplete attribution metadata")
    if kind == "segmentation_mask":
        labels = [Label.model_validate(label) for label in metadata["labels"]]
        if not any(label.id == 0 for label in labels):
            raise ValueError("Missing background label")
        public["labels"] = [label.model_dump() for label in labels]
        public["mask_reliable"] = metadata.get("mask_reliable") is True
    public.update(width=dimensions[0], height=dimensions[1], encoding="binary")
    return "image/png", public, content


class Processor:
    def __init__(self, store, model_version, visuals=None):
        self.store = store
        self.version = model_version
        self.visuals = visuals or {}
        self.slot = threading.BoundedSemaphore(1)
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="screening")

    def submit(self, owner, lesion, metadata, retain, image, media, dimensions):
        if not self.slot.acquire(blocking=False):
            raise Problem(
                429, "BUSY", "Another screening is processing. Try again shortly."
            )
        try:
            source = (media, {}, image) if media else None
            sid, created = self.store.create(
                owner, lesion, metadata, self.version, retain, source
            )
            try:
                self.pool.submit(self.run, sid, image, metadata, retain, dimensions)
            except RuntimeError:
                with self.store.transaction() as db:
                    self.store.finish(db, sid, None)
                raise
            return sid, created
        except BaseException:
            self.slot.release()
            raise

    def run(self, sid, image, metadata, retain, dimensions):
        def transition(stage, status):
            with self.store.transaction() as db:
                self.store.event(db, sid, stage, status)

        persistence_started = False
        try:
            with self.store.transaction() as db:
                db.execute(
                    "update screenings set status='processing' where id=?", (sid,)
                )
            result = observed_predict(image, metadata, transition)
            capabilities = dict.fromkeys(VISUALS, "unavailable")
            outputs = {}
            if retain and dimensions and self.visuals:
                transition("visuals", "running")
                for kind in VISUALS:
                    if kind not in self.visuals:
                        continue
                    try:
                        output = self.visuals[kind](sid, image, deepcopy(result))
                        if output is not None:
                            outputs[kind] = checked_visual(kind, output, dimensions)
                            capabilities[kind] = "available"
                    except Exception:
                        capabilities[kind] = "failed"
                transition(
                    "visuals",
                    "warning" if "failed" in capabilities.values() else "completed",
                )
            else:
                transition("visuals", "skipped")
            transition("persistence", "running")
            persistence_started = True
            with self.store.transaction() as db:
                for kind, asset in outputs.items():
                    self.store.put(db, sid, kind, *asset)
                db.execute(
                    "update screenings set capabilities=?,version=? where id=?",
                    (
                        json.dumps(capabilities),
                        result["agents"].get("A2", {}).get("model_version")
                        or self.version,
                        sid,
                    ),
                )
                self.store.event(db, sid, "persistence", "completed")
                self.store.finish(db, sid, result)
        except Exception:
            with self.store.transaction() as db:
                if not persistence_started:
                    self.store.event(db, sid, "visuals", "skipped")
                self.store.event(
                    db,
                    sid,
                    "persistence",
                    "failed" if persistence_started else "skipped",
                )
                self.store.finish(db, sid, None)
        finally:
            self.slot.release()
