"""Private binary products and public metadata for frozen A2 attributions."""
import io
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import torch
from PIL import Image
from torchvision.models import DenseNet, EfficientNet, MobileNetV3, ResNet

from backend.agents.diagnosis_agent import MODEL_VERSION


@dataclass
class Attribution:
    metadata: dict
    original_png: bytes | None = None
    heatmap_png: bytes | None = None
    overlay_png: bytes | None = None


def _png(array):
    stream = io.BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


def _target(module):
    if isinstance(module, ResNet):
        return "layer4", module.layer4
    if isinstance(module, (EfficientNet, MobileNetV3)):
        return "features", module.features
    if isinstance(module, DenseNet):
        return "features.denseblock4", module.features.denseblock4
    return None


def _component(network, layer, inputs, index):
    # This is the same lock as MappedNetwork.__call__. No prediction can see our hook.
    with network.lock:
        if network.module.training:
            raise ValueError("Expected an evaluation model")
        activation = None

        def capture(_module, _inputs, output):
            nonlocal activation
            activation = output.detach().requires_grad_()
            return activation

        hook = layer.register_forward_hook(capture)
        try:
            if network.serial:
                network._map()
            logits = network.module(inputs)
            score = logits.float().softmax(1)[0, index]
            gradient, = torch.autograd.grad(score, activation)
            weights = gradient.mean(dim=(2, 3), keepdim=True)
            return (weights * activation.detach()).sum(1)[0].relu().cpu().numpy()
        finally:
            hook.remove()
            if network.serial:
                network.module.to("meta")


def generate_gradcam(source, prediction=None, *, agent=None):
    """Pass the trusted native A2 result for these exact bytes, or let A2 predict."""
    from backend.agents.a2_diagnosis import _get_agent

    try:
        if not isinstance(source, (bytes, bytearray, Image.Image)):
            raise ValueError("Expected image bytes or a decoded image")
        with torch.inference_mode(False), torch.enable_grad():
            agent = agent if agent is not None else _get_agent()
            image = agent._load(source)
            prediction = agent.predict(image) if prediction is None else prediction
            label = prediction["pred"]
            if prediction["model_version"] != MODEL_VERSION:
                raise ValueError("Unsupported version")
            index = agent.classes.index(label)
            x = agent.tf(image).unsqueeze(0).to(agent.device)
            total = None
            contributors = []
            omitted = []
            for network in agent.models:
                name = Path(network.path).stem
                target = _target(network.module)
                if target is None:
                    omitted.append({"component": name, "reason": "unsupported architecture"})
                    continue
                layer_name, layer = target
                cam = _component(network, layer, x, index)
                if not np.isfinite(cam).all() or np.ptp(cam) <= 0:
                    omitted.append({"component": name, "reason": "no spatial contrast"})
                    continue
                mapped = cv2.resize(cam, image.size, interpolation=cv2.INTER_LINEAR)
                total = mapped if total is None else total + mapped
                contributors.append({"component": name, "layer": layer_name})
            if total is None or np.ptp(total) <= 0:
                return Attribution({"available": False, "reason": "No spatial attribution available.", "omitted": omitted})
            intensity = np.rint(255 * (total - total.min()) / np.ptp(total)).astype(np.uint8)
            color = cv2.applyColorMap(intensity, cv2.COLORMAP_VIRIDIS)[:, :, ::-1]
            original = np.array(image)
            overlay = cv2.addWeighted(original, 0.55, color, 0.45, 0)
            return Attribution({
                "available": True, "kind": "gradcam_heatmap", "media_type": "image/png",
                "encoding": "binary", "width": image.width, "height": image.height,
                "target_class": label, "method": "Grad-CAM", "model_version": MODEL_VERSION,
                "contributors": contributors, "omitted": omitted,
                "legend": {"0": "#440154", "0.5": "#21918c", "1": "#fde725"},
                "note": "Purple through green to yellow shows increasing relative model attribution within this image. It does not measure disease severity or confirm a lesion boundary.",
            }, _png(original), _png(intensity), _png(overlay))
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, AttributeError, IndexError):
        return Attribution({"available": False, "reason": "Attribution unavailable for this image or model."})
