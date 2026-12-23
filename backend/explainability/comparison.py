"""Register two views using background landmarks; report image-space differences."""
import io

import cv2
import numpy as np
from PIL import Image

_LIMIT = "Lighting, camera angle, distance and mask errors can affect these measurements. They cannot establish clinical change."
_TRANSPOSE = dict(zip(range(2, 9), (
    Image.Transpose.FLIP_LEFT_RIGHT, Image.Transpose.ROTATE_180, Image.Transpose.FLIP_TOP_BOTTOM,
    Image.Transpose.TRANSPOSE, Image.Transpose.ROTATE_270, Image.Transpose.TRANSVERSE, Image.Transpose.ROTATE_90,
)))


class _Unavailable(ValueError):
    pass


def _read(value):
    if isinstance(value, bytes):
        return Image.open(io.BytesIO(value))
    if isinstance(value, Image.Image):
        return value
    if isinstance(value, np.ndarray) and value.dtype == np.uint8:
        return Image.fromarray(value)
    raise _Unavailable("Image or mask is missing or invalid.")


def _check_mask(mask):
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    if count != 2 or not 0.002 <= mask.mean() <= 0.65 or stats[1, cv2.CC_STAT_AREA] < 100:
        raise _Unavailable("A single usable lesion mask is required.")
    if mask[[0, -1]].any() or mask[:, [0, -1]].any():
        raise _Unavailable("The mask intersects the image edge.")


def _prepare(image, mask):
    image, mask = _read(image), _read(mask)
    if mask.size != image.size or mask.mode not in ("L", "1", "P"):
        raise _Unavailable("Mask and source image coordinates do not match.")
    if min(image.size) < 96 or image.width * image.height > 24_000_000:
        raise _Unavailable("Image resolution is unsuitable.")
    op = _TRANSPOSE.get(image.getexif().get(274))
    if op is not None:
        image, mask = image.transpose(op), mask.transpose(op)
    labels = np.asarray(mask)
    if not np.isin(labels, [0, 1]).all():
        raise _Unavailable("Expected background and lesion label IDs 0 and 1.")
    size = tuple(round(v * min(1, 640 / max(image.size))) for v in image.size)
    rgb = np.asarray(image.convert("RGB").resize(size, Image.Resampling.LANCZOS))
    binary = cv2.resize(labels.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    _check_mask(binary)
    return rgb, binary


def _background(mask):
    return 1 - cv2.dilate(mask, np.ones((17, 17), np.uint8))


def _register(base, current, bm, cm):
    # Ignore the outlined spot so real mask geometry cannot drive the fit.
    orb = cv2.ORB_create(nfeatures=2200, fastThreshold=10)
    keypoints = []
    descriptors = []
    for gray, mask in ((base, bm), (current, cm)):
        kp, desc = orb.detectAndCompute(gray, _background(mask))
        if desc is None or len(kp) < 14:
            raise _Unavailable("Too few background landmarks for registration.")
        keypoints.append(kp)
        descriptors.append(desc)
    pairs = cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(descriptors[1], descriptors[0], k=2)
    good = [a for a, b in pairs if a.distance < 0.75 * b.distance]
    if len({m.trainIdx for m in good}) < 14:
        raise _Unavailable("Background landmarks do not match reliably.")
    src = np.float32([keypoints[1][m.queryIdx].pt for m in good])
    dst = np.float32([keypoints[0][m.trainIdx].pt for m in good])
    affine, inliers = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.5)
    if affine is None or inliers.sum() < 12 or inliers.mean() < 0.65:
        raise _Unavailable("The views do not support a consistent rotation, scale and translation.")
    hull = cv2.convexHull(dst[inliers.ravel().astype(bool)])
    ys, xs = np.nonzero(bm)
    if cv2.contourArea(hull) < 0.10 * base.size or cv2.pointPolygonTest(hull, (xs.mean(), ys.mean()), False) < 0:
        raise _Unavailable("Matched landmarks do not span the lesion surroundings.")
    scale = np.linalg.norm(affine[0, :2])
    if not 0.7 <= scale <= 1.45:
        raise _Unavailable("The relative image scales differ too much.")
    # Reject perspective/shear that would move frame corners away from the similarity fit.
    h, w = current.shape
    corners = np.float32([[[0, 0], [w, 0], [0, h], [w, h]]])
    projective, _ = cv2.findHomography(src, dst, cv2.RANSAC, 3)
    if projective is None:
        raise _Unavailable("Viewpoint could not be checked.")
    error = cv2.norm(cv2.perspectiveTransform(corners, projective), cv2.transform(corners, affine), cv2.NORM_INF)
    if not np.isfinite(error) or error > 0.04 * min(base.shape):
        raise _Unavailable("Camera viewpoints differ or registration is uncertain.")
    return affine


def _irregularity(mask):
    contours, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    perimeter = sum(cv2.arcLength(contour, True) for contour in contours)
    return perimeter / np.sqrt(4 * np.pi * mask.sum())


def _elongation(mask):
    """Ratio of the principal axis lengths of the filled outline."""
    coordinates = np.stack(np.nonzero(mask))
    minor, major = np.linalg.eigvalsh(np.cov(coordinates))
    if minor <= 0:
        raise _Unavailable("The outline has no measurable width.")
    return np.sqrt(major / minor)


def _measure(base, current, bm, cm):
    gray = [cv2.cvtColor(img, cv2.COLOR_RGB2GRAY) for img in (base, current)]
    for g in gray:
        if cv2.Laplacian(g, cv2.CV_32F).var() < 12 or np.mean((g < 5) | (g > 250)) > 0.18:
            raise _Unavailable("Blur or exposure limits comparison.")
    affine = _register(*gray, bm, cm)
    size = (base.shape[1], base.shape[0])
    def warp(array, mode):
        return cv2.warpAffine(array, affine, size, flags=mode)

    valid = warp(np.ones_like(cm), cv2.INTER_NEAREST)
    aligned = warp(cm, cv2.INTER_NEAREST)
    _check_mask(aligned)
    if valid.mean() < 0.70 or np.any(bm & (1 - valid)) or abs(aligned.sum() / (cm.sum() * np.linalg.det(affine[:, :2])) - 1) > 0.04:
        raise _Unavailable("Too little common field of view.")
    background = (valid & _background(bm) & _background(aligned)).astype(bool)
    if background.mean() < 0.20:
        raise _Unavailable("Insufficient shared background.")
    def lab(rgb):
        return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
    earlier = lab(base)
    later = warp(lab(current), cv2.INTER_LINEAR)
    difference = later[background] - earlier[background]
    if np.max(np.abs(np.median(difference, axis=0))) > 6 or np.percentile(np.linalg.norm(difference, axis=1), 85) > 18:
        raise _Unavailable("Background lighting, colour or alignment is inconsistent.")
    iou = (bm & aligned).sum() / (bm | aligned).sum()
    area = float(aligned.sum() / bm.sum() - 1)
    return {
        "available": True, "reliability": "passed_checks", "reasons": [],
        "method": "background ORB and RANSAC similarity registration",
        "overlap_iou": float(iou), "area_delta_fraction": area,
        "elongation_delta": float(_elongation(aligned) - _elongation(bm)),
        "border_irregularity_delta": float(_irregularity(aligned) - _irregularity(bm)),
        "colour_spread_delta_lab": float(np.linalg.norm(later[aligned > 0].std(0)) - np.linalg.norm(earlier[bm > 0].std(0))),
        "summary": f"The current outline covers {1 + area:.2f} times the earlier outlined area. The outlines overlap across {iou:.1%} of their combined area.",
        "note": _LIMIT, "limitations": [_LIMIT],
    }


def compare_lesions(baseline_image, current_image, baseline_mask, current_mask, *, baseline_quality, current_quality):
    """Return the lesion member of the v2 comparison. Quality flags must be explicit booleans."""
    try:
        for quality in (baseline_quality, current_quality):
            if not isinstance(quality, dict) or any(quality.get(k) is not True for k in ("image_reliable", "mask_reliable")):
                raise _Unavailable("Image and segmentation reliability must both be confirmed for each view.")
        base, bm = _prepare(baseline_image, baseline_mask)
        current, cm = _prepare(current_image, current_mask)
        return _measure(base, current, bm, cm)
    except (_Unavailable, ValueError, OSError, cv2.error, Image.DecompressionBombError) as exc:
        reason = str(exc) if isinstance(exc, _Unavailable) else "Invalid image or mask."
        return {"available": False, "reliability": "unavailable", "reasons": [reason],
                "summary": "Comparison unavailable.", "note": reason, "limitations": [_LIMIT]}
