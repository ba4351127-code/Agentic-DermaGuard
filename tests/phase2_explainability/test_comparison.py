import json

import cv2
import numpy as np
import pytest
from PIL import Image

from backend.explainability.comparison import compare_lesions
from backend.explainability.predictions import explain_prediction
from .fixtures import fixture

GOOD = {"image_reliable": True, "mask_reliable": True}


def compare(a, b, m, n, quality=GOOD):
    return compare_lesions(a, b, m, n, baseline_quality=GOOD, current_quality=quality)


def test_identical_and_registered_geometry():
    a, m = fixture()
    same = compare(a, a, m, m)
    assert same["overlap_iou"] == 1 and same["area_delta_fraction"] == 0
    assert same["colour_spread_delta_lab"] == same["border_irregularity_delta"] == 0
    transform = cv2.getRotationMatrix2D((180, 120), 7, 1.04)
    b = cv2.warpAffine(a, transform, (360, 240), borderMode=cv2.BORDER_REFLECT)
    n = cv2.warpAffine(m, transform, (360, 240), flags=cv2.INTER_NEAREST)
    registered = compare(a, b, m, n)
    assert registered["available"], registered
    assert registered["overlap_iou"] > 0.96
    assert abs(registered["area_delta_fraction"]) < 0.025
    assert json.loads(json.dumps(registered, allow_nan=False)) == registered


def test_larger_outline_and_exif():
    a, m = fixture()
    n = cv2.dilate(m, np.ones((7, 7), np.uint8))
    current = Image.fromarray(np.rot90(a))
    current.getexif()[274] = 6
    result = compare(a, current, m, np.rot90(n))
    assert result["area_delta_fraction"] == pytest.approx(n.sum() / m.sum() - 1)
    assert result["overlap_iou"] < 0.9


@pytest.mark.parametrize("fault", ["missing", "shape", "lighting", "invalid", "labels", "unreliable", "flat", "unrelated", "disconnected", "scale", "viewpoint"])
def test_unavailable(fault):
    a, m = fixture()
    b, n, quality = a.copy(), m.copy(), GOOD
    if fault == "missing": n = None
    if fault == "shape": n = n[:-1]
    if fault == "lighting": b = cv2.subtract(b, (40, 40, 40, 0))
    if fault == "invalid": b = b"private/sample/path"
    if fault == "labels": n *= 255
    if fault == "unreliable": quality = {"mask_reliable": 1}
    if fault == "flat": b[:] = 110
    if fault == "unrelated": b = np.flip(b, axis=1)
    if fault == "disconnected": n[30:40, 20:30] = 1
    if fault in ("scale", "viewpoint"):
        mat = np.float32([[0.63, 0, 40], [0, 0.63, 25]] if fault == "scale" else [[1, 0.25, -20], [0, 1, 0]])
        b = cv2.warpAffine(b, mat, (360, 240), borderMode=cv2.BORDER_REFLECT)
        n = cv2.warpAffine(n, mat, (360, 240), flags=cv2.INTER_NEAREST)
    result = compare(a, b, m, n, quality)
    assert result["available"] is False and result["reasons"]
    assert "area_delta_fraction" not in result and "private/sample" not in json.dumps(result)


@pytest.mark.parametrize("label", ["akiec", "bcc", "bkl", "df", "mel", "nv", "vasc"])
def test_prediction_text(label):
    result = explain_prediction(label, 0.641)
    assert result["confidence"] == 0.641
    assert result["confidence_category"] == "Moderate confidence"
    assert all(result[key] for key in ("description", "meaning", "limitations", "next_steps", "full_name", "confidence_category"))
    assert explain_prediction(label, 0.85)["confidence_category"] == "High confidence"
    assert explain_prediction(label, 0.35)["confidence_category"] == "Low confidence"
    with pytest.raises(ValueError):
        explain_prediction(label, float("nan"))
