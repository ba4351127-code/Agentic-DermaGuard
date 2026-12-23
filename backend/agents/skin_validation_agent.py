"""A0 - Skin Image Validation gate (dermoscopy only). Runs BEFORE A1 / A2 / A3.

validate(img_src) never raises. It returns a dict:
  status       "VALID" | "INVALID" | "ERROR"
  valid        bool (True only for VALID)
  score        P(dermoscopic image), 0..1, or None if the image was rejected before scoring
  ood_ratio    outlier ratio (> 1 = outlier), or None if not computed
  reason_code  OK | UNREADABLE | TOO_SMALL | DEGENERATE | NOT_DERMOSCOPIC | OUT_OF_DISTRIBUTION | PROCESSING_ERROR
  reason       human-readable message
  model_version
img_src: file path, raw bytes, PIL image, or RGB uint8 numpy array.
A0 only checks WHAT the image is. Blur / brightness / glare / hair are A1's job.
"""
import io
import json
import os

import joblib
import numpy as np
import torch
import torch.nn as nn
from PIL import Image, ImageOps
from torchvision import models, transforms
from backend.weights import MappedNetwork


class SkinValidationAgent:
    def __init__(self, model_dir, device=None):
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.cfg = json.load(open(os.path.join(model_dir, "a0_config.json")))
        art = joblib.load(os.path.join(model_dir, "a0_model.joblib"))
        self.scaler, self.clf, self.pca = art["scaler"], art["clf"], art["pca"]
        bb_path = os.path.join(model_dir, "a0_backbone.pth")
        def make_backbone():
            bb = models.resnet50(weights=None)
            bb.fc = nn.Identity()
            return bb
        # A0 can be sequentially mapped in memory constrained deployments. The
        # default stays resident for faster local batch validation.
        sequential_a0 = os.getenv("SEQUENTIAL_A0", "0") == "1"
        self.backbone = MappedNetwork(make_backbone, bb_path, serial=sequential_a0)
        self.tf = transforms.Compose([transforms.ToTensor(),
                                      transforms.Normalize(self.cfg["mean"], self.cfg["std"])])

    # ---------- helpers ----------
    @staticmethod
    def _load(src):
        if isinstance(src, Image.Image):
            img = src
        elif isinstance(src, (bytes, bytearray)):
            img = Image.open(io.BytesIO(src)); img.load()
        elif isinstance(src, np.ndarray):
            img = Image.fromarray(src)
        else:
            img = Image.open(src); img.load()
        return ImageOps.exif_transpose(img)

    def _prep(self, img):
        # identical to training: RGB -> 224x224 -> JPEG round trip
        s = self.cfg["img_size"]
        img = img.convert("RGB").resize((s, s), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=self.cfg["jpeg_quality"])
        buf.seek(0)
        return Image.open(buf).convert("RGB")

    @torch.inference_mode()
    def _embed(self, img):
        x = self.tf(self._prep(img)).unsqueeze(0).to(self.device)
        with torch.autocast("cuda", enabled=self.device.type == "cuda"):
            z = self.backbone(x)
        return z.float().cpu().numpy()

    def _out(self, status, code, reason, score=None, ratio=None):
        return {"status": status, "valid": status == "VALID",
                "score": None if score is None else float(score),
                "ood_ratio": None if ratio is None else float(ratio),
                "reason_code": code, "reason": reason,
                "model_version": self.cfg["model_version"]}

    # ---------- main entry ----------
    def validate(self, img_src):
        c = self.cfg
        try:
            try:
                img = self._load(img_src)
            except Exception:
                return self._out("INVALID", "UNREADABLE", "The file is not a readable image.")
            w, h = img.size
            if min(w, h) < c["min_side"]:
                return self._out("INVALID", "TOO_SMALL",
                                 f"The image is too small ({w}x{h}); the shorter side must be at least {c['min_side']} px.")
            flat = np.asarray(img.convert("L").resize((64, 64)), dtype=np.float32)
            if float(flat.std()) < c["min_std"]:
                return self._out("INVALID", "DEGENERATE", "The image is blank or a single flat colour.")
            z = self._embed(img)
            score = float(self.clf.predict_proba(self.scaler.transform(z))[0, 1])
            ratio = float(np.sum(self.pca.transform(z) ** 2) / c["t_ood"])
            if score < c["t_clf"]:
                return self._out("INVALID", "NOT_DERMOSCOPIC",
                                 f"The image does not look like a dermoscopic skin-lesion image (score {score:.2f}).",
                                 score, ratio)
            if ratio > 1.0:
                return self._out("INVALID", "OUT_OF_DISTRIBUTION",
                                 f"The image looks unusual compared with dermoscopic images (ratio {ratio:.2f}).",
                                 score, ratio)
            return self._out("VALID", "OK", "The image looks like a dermoscopic skin-lesion image.", score, ratio)
        except Exception as e:  # internal failure: a system error, not a bad upload
            return self._out("ERROR", "PROCESSING_ERROR", f"A0 failed internally: {type(e).__name__}")
