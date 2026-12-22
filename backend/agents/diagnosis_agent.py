"""A2 - Diagnosis agent: calibrated ensemble over the 7 HAM10000 classes."""
import io
import json
import os

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from PIL import Image
from torchvision import models, transforms
from backend.weights import MappedNetwork

MODEL_VERSION = "a2-ensemble-v1"


def _build(name, n_classes):
    # weights=None: trained weights are loaded from our own .pth files (no internet needed)
    if name == "resnet18":
        m = models.resnet18(weights=None); m.fc = nn.Linear(m.fc.in_features, n_classes)
    elif name == "resnet50":
        m = models.resnet50(weights=None); m.fc = nn.Linear(m.fc.in_features, n_classes)
    elif name == "efficientnet_b0":
        m = models.efficientnet_b0(weights=None); m.classifier[1] = nn.Linear(m.classifier[1].in_features, n_classes)
    elif name == "densenet121":
        m = models.densenet121(weights=None); m.classifier = nn.Linear(m.classifier.in_features, n_classes)
    elif name == "mobilenet_v3_large":
        m = models.mobilenet_v3_large(weights=None); m.classifier[3] = nn.Linear(m.classifier[3].in_features, n_classes)
    else:
        raise ValueError(f"unknown model: {name}")
    return m


class DiagnosisAgent:
    def __init__(self, model_dir, device=None):
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        cfg = json.load(open(os.path.join(model_dir, "a2_config.json")))
        if "temperature" not in cfg:
            raise ValueError("a2_config.json has no 'temperature'; refusing to run with uncalibrated probabilities.")
        self.classes = cfg["classes"]
        self.temperature = float(cfg["temperature"])
        self.tf = transforms.Compose([
            transforms.Resize((cfg["img_size"], cfg["img_size"])),
            transforms.ToTensor(),
            transforms.Normalize(cfg["mean"], cfg["std"]),
        ])
        self.models = []
        for name in cfg["final_models"]:
            self.models.append(MappedNetwork(
                lambda name=name: _build(name, len(self.classes)),
                os.path.join(model_dir, f"{name}.pth")))

    @staticmethod
    def _load(src):
        try:
            if isinstance(src, Image.Image):
                img = src
            elif isinstance(src, (bytes, bytearray)):
                img = Image.open(io.BytesIO(src)); img.load()
            else:
                img = Image.open(src); img.load()
            return img.convert("RGB")
        except Exception as e:
            raise ValueError("unreadable image") from e

    @torch.inference_mode()
    def predict(self, img_src):
        x = self.tf(self._load(img_src)).unsqueeze(0).to(self.device)
        # 1) average the softmax outputs of the 5 networks
        probs = np.mean([F.softmax(m(x).float(), 1)[0].cpu().numpy() for m in self.models], 0)
        # 2) temperature scaling (calibration)
        z = np.log(np.clip(probs, 1e-8, 1)) / self.temperature
        z -= z.max()
        probs = np.exp(z) / np.exp(z).sum()
        order = np.argsort(-probs)
        return {
            "pred": self.classes[order[0]],
            "conf": float(probs[order[0]]),
            "margin": float(probs[order[0]] - probs[order[1]]),
            "top3": [{"label": self.classes[i], "prob": float(probs[i])} for i in order[:3]],
            "probs": {c: float(p) for c, p in zip(self.classes, probs)},
            "model_version": MODEL_VERSION,
        }
