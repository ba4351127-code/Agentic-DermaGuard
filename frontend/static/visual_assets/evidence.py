"""Optional private visual-asset producer. Outputs stay in caller memory."""
from io import BytesIO

import cv2
import numpy as np
from PIL import Image

from backend.agents.a1_quality import QUALITY_THRESHOLDS


def _decode(image_bytes):
    # Use encoded raster coordinates, including for JPEGs with orientation tags.
    with Image.open(BytesIO(image_bytes)) as header:
        if header.format not in {"JPEG", "PNG"} or header.width * header.height > 2_100_000:
            raise ValueError("Unsupported raster")
    image = cv2.imdecode(np.frombuffer(image_bytes, np.uint8),
                         cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    if image is None or min(image.shape[:2]) < 8:
        raise ValueError("Unusable raster")
    return image


def _png(image):
    ok, data = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Encoding failed")
    return data.tobytes()


def _quality(image):
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    work = cv2.resize(image, (224, 224))
    luminance = cv2.cvtColor(work, cv2.COLOR_BGR2GRAY)
    lap = cv2.Laplacian(luminance, cv2.CV_64F)
    blur_limit = QUALITY_THRESHOLDS["blur_low"]
    blur = np.zeros_like(gray, dtype=bool)
    tiles = []
    for y in range(4):
        for x in range(4):
            variance = float(lap[y*56+2:(y+1)*56-2, x*56+2:(x+1)*56-2].var())
            bounds = dict(x=x/4, y=y/4, width=0.25, height=0.25)
            tiles.append(dict(bounds=bounds, laplacian_variance=variance))
            if variance < blur_limit:
                blur[y*h//4:(y+1)*h//4, x*w//4:(x+1)*w//4] = True
    whole = float(lap.var())
    overlay = np.zeros((h, w, 4), np.uint8)
    flags, legend, measurements = [], [], {}
    # Later masks take precedence where colour layers coincide.
    masks = [
        ("blur", "Low sharpness", "#4285E8", blur),
        ("low_light", "Low light", "#8058BA", gray < QUALITY_THRESHOLDS["bright_low"]),
        ("overexposure", "High brightness", "#ED883B", gray > QUALITY_THRESHOLDS["bright_high"]),
        ("glare", "Possible glare", "#E9CF32", (hsv[:, :, 2] > 240) & (hsv[:, :, 1] < 40)),
    ]
    for code, label, color, mask in masks:
        fraction = float(mask.mean())
        measurements[code] = {"pixel_fraction": fraction}
        if not mask.any():
            continue
        rgb = bytes.fromhex(color[1:])
        overlay[mask] = [rgb[2], rgb[1], rgb[0], 180]
        x, y, width, height = cv2.boundingRect(mask.astype(np.uint8))
        flags.append(dict(code=code, severity="ungraded", bounds=dict(
            x=x/w, y=y/h, width=width/w, height=height/h)))
        legend.append(dict(code=code, label=label, color=color, reliability="heuristic"))
    return dict(kind="quality_overlay", width=w, height=h, media_type="image/png",
                encoding="png", png=_png(overlay), legend=legend,
                quality=dict(status="measured", flags=flags, measurements=measurements,
                             regional_sharpness=tiles, laplacian_variance=whole,
                             global_low_sharpness=whole < blur_limit,
                             whole_image_blur=whole < blur_limit and bool(blur.all()),
                             obstruction=dict(available=False, reason="Dark texture alone cannot identify an obstruction.")))


def _segment(image):
    h, w = image.shape[:2]
    small = cv2.resize(image, (224, 224))
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    edges = np.concatenate((gray[0], gray[-1], gray[:, 0], gray[:, -1]))
    threshold = max(0, float(np.median(edges)) - 10)
    binary = (gray < threshold).astype(np.uint8)
    kernel = np.ones((5, 5), np.uint8)
    for mode in (cv2.MORPH_OPEN, cv2.MORPH_CLOSE):
        binary = cv2.morphologyEx(binary, mode, kernel)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return dict(available=False, reason="No lesion candidate identified.")
    contour = max(contours, key=cv2.contourArea)
    mask = np.zeros_like(binary)
    cv2.drawContours(mask, [contour], -1, 1, cv2.FILLED)
    fraction = float(mask.mean())
    flags = []
    if not 0.02 <= fraction <= 0.85:
        flags.append("uncertain_lesion_segmentation")
    if any(side.any() for side in (mask[0], mask[-1], mask[:, 0], mask[:, -1])):
        flags.append("candidate_touches_frame")
    perimeter = cv2.arcLength(contour, True)
    if not perimeter:
        return dict(available=False, reason="No measurable boundary.")
    irregularity = 1 - min(1.0, 4*np.pi*cv2.contourArea(contour)/perimeter**2)
    asymmetry = ((mask != mask[:, ::-1]).mean() + (mask != mask[::-1]).mean()) / 2
    color_std = small[mask > 0].astype(np.float32).std(axis=0).mean()
    source = cv2.resize(mask, (w, h), interpolation=cv2.INTER_NEAREST)
    boundary = cv2.subtract(source, cv2.erode(source, np.ones((3, 3), np.uint8),
                                              borderType=cv2.BORDER_CONSTANT, borderValue=0))
    return dict(kind="segmentation_mask", available=True, media_type="image/png", encoding="png",
                width=w, height=h, png=_png(source), boundary_png=_png(boundary*255),
                method="A3 border brightness, 224 x 224, largest external contour",
                reliability="uncertain" if flags else "heuristic", reliability_flags=flags,
                legend=dict(labels=[dict(id=0, name="Background", color="#000000"),
                                    dict(id=1, name="Estimated lesion", color="#14DCB4")]),
                features=dict(lesion_area_fraction=fraction, asymmetry=float(asymmetry),
                              border_irregularity=float(irregularity), color_std=float(color_std),
                              color_variation=min(1.0, float(color_std)/80)))


def build_visual_evidence(image_bytes: bytes) -> dict:
    """Return independent quality and mask results; never invoke screening."""
    helpers = {"quality_overlay": _quality, "segmentation_mask": _segment}
    try:
        image = _decode(image_bytes)
    except (ValueError, TypeError, OSError, cv2.error, Image.DecompressionBombError):
        return {kind: dict(available=False, reason="Unsupported or unreadable image.") for kind in helpers}
    output = {}
    for kind, helper in helpers.items():
        try:
            output[kind] = {"available": True, **helper(image)}
        except (ValueError, cv2.error, ArithmeticError):
            output[kind] = dict(available=False, reason="Visual measurement unavailable.")
    return output


def quality_overlay(screening_id, image_bytes, result):
    """History worker callback returning (PNG bytes, listing metadata) or None."""
    try:
        evidence = _quality(_decode(image_bytes))
    except (ValueError, TypeError, OSError, cv2.error, Image.DecompressionBombError):
        return None
    return evidence.pop("png"), evidence


def segmentation_mask(screening_id, image_bytes, result):
    """Label PNG for comparison consumers. Registration is checked separately."""
    try:
        evidence = _segment(_decode(image_bytes))
    except (ValueError, TypeError, OSError, cv2.error, Image.DecompressionBombError):
        return None
    if not evidence["available"]:
        return None
    evidence.pop("boundary_png")
    evidence["labels"] = evidence["legend"]["labels"]
    # A shape heuristic alone cannot certify a mask for longitudinal comparison.
    evidence["mask_reliable"] = False
    return evidence.pop("png"), evidence
