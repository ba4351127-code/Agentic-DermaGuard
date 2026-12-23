"""Only procedural fixtures are exported. External development images stay private."""
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

from frontend.static.visual_assets.evidence import (
    build_visual_evidence, quality_overlay, segmentation_mask,
)


def phantom():
    rng = np.random.default_rng(13)
    image = np.full((160, 240, 3), (154, 173, 200), np.uint8)
    cv2.ellipse(image, (120, 80), (40, 30), 14, 0, 360, (63, 73, 85), -1)
    noise = rng.integers(-15, 16, image.shape, dtype=np.int16)
    image = (image.astype(np.int16) + noise).clip(0, 255).astype(np.uint8)
    image[:40, :60] = 250
    return cv2.imencode(".png", image)[1].tobytes()


def decode(data):
    return cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)


def test_geometry_measurements_and_artifacts():
    raw = phantom()
    result = build_visual_evidence(raw)
    q, m = result["quality_overlay"], result["segmentation_mask"]
    overlay = decode(q["png"])
    mask = decode(m["png"])
    assert mask.shape == (160, 240) and set(np.unique(mask)) == {0, 1}
    assert mask[80, 120] == 1 and mask[60, 5] == 0
    assert overlay.shape == (160, 240, 4)
    assert tuple(overlay[15, 15]) == (50, 207, 233, 180)
    assert len(q["quality"]["regional_sharpness"]) == 16
    assert q["quality"]["measurements"]["blur"]["pixel_fraction"] > 0
    assert not q["quality"]["obstruction"]["available"]
    for name in ("asymmetry", "border_irregularity", "color_variation"):
        assert 0 <= m["features"][name] <= 1
    assert quality_overlay(None, raw, {})[0] == q["png"]
    assert segmentation_mask(None, raw, {})[1]["mask_reliable"] is False
    out = os.getenv("VISUAL_UI_ARTIFACTS")
    if out:
        dest = Path(out)
        dest.mkdir(parents=True, exist_ok=True)
        for name, data in (("synthetic-source", raw), ("quality-overlay", q["png"]),
                           ("segmentation-mask", m["png"]), ("lesion-boundary", m["boundary_png"])):
            (dest / (name + ".png")).write_bytes(data)


def test_failure_and_global_blur():
    assert all(not v["available"] for v in build_visual_evidence(b"bad").values())
    uniform = cv2.imencode(".png", np.full((128, 128, 3), 130, np.uint8))[1].tobytes()
    evidence = build_visual_evidence(uniform)
    assert evidence["quality_overlay"]["quality"]["whole_image_blur"]
    assert not evidence["segmentation_mask"]["available"]


@pytest.mark.skipif(not os.getenv("DERMAGUARD_TEST_IMAGE"), reason="development image not supplied")
def test_development_image():
    from backend.agents.a3_lesion import run_agent
    raw = Path(os.environ["DERMAGUARD_TEST_IMAGE"]).read_bytes()
    evidence = build_visual_evidence(raw)
    mask = evidence["segmentation_mask"]
    assert mask["available"] and evidence["quality_overlay"]["available"]
    original = run_agent(raw, {})["feature_evidence"]["features"]
    for key, value in original.items():
        if key in mask["features"]:
            assert mask["features"][key] == pytest.approx(value, abs=0.0001)

