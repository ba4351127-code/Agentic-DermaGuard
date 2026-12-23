"""Generated geometric fixtures; no patient or assessment data."""
import cv2
import numpy as np


def fixture():
    rng = np.random.default_rng(4)
    background = cv2.GaussianBlur(rng.normal(155, 32, (240, 360)).astype(np.float32), (3, 3), 0)
    image = np.repeat(background.astype(np.uint8)[:, :, None], 3, axis=2)
    mask = np.zeros(image.shape[:2], np.uint8)
    cv2.ellipse(mask, (155, 118), (42, 27), 13, 0, 360, 1, -1)
    image[mask == 1] = (100, 63, 52)
    return image, mask
