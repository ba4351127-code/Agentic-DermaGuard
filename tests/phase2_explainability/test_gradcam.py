import io
import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from threading import Lock

import numpy as np
import pytest
import torch
from PIL import Image
from torch import nn
from torchvision.models import ResNet
from torchvision.transforms import Compose, Resize, ToTensor

from backend.agents.diagnosis_agent import DiagnosisAgent, MODEL_VERSION
from backend.visuals.gradcam import generate_gradcam
from .fixtures import fixture


class SpatialModel(ResNet):
    """Deterministic spatial probe. The ensemble target can differ from its winner."""
    def __init__(self):
        nn.Module.__init__(self)
        self.layer4 = nn.Identity()

    def forward(self, x):
        pooled = self.layer4(x).mean((2, 3))
        return torch.stack((pooled[:, 0] + 1, pooled[:, 1]), dim=1)


def test_space_class_cleanup_and_unsupported():
    model = SpatialModel().eval()
    network = SimpleNamespace(module=model, path="probe.pth", serial=False, lock=Lock())
    unsupported = SimpleNamespace(module=nn.Identity(), path="unknown.pth")
    agent = SimpleNamespace(models=[network, unsupported], classes=["red", "green"], device="cpu",
                            _load=DiagnosisAgent._load, tf=Compose([Resize((64, 64)), ToTensor()]))
    array = np.zeros((80, 200, 3), dtype=np.uint8)
    array[20:40, 130:160, 1] = 255
    image = Image.fromarray(array)
    target = {"pred": "green", "model_version": MODEL_VERSION}
    result = generate_gradcam(image, target, agent=agent)
    heat = np.asarray(Image.open(io.BytesIO(result.heatmap_png)))
    assert np.array_equal(np.array(Image.open(io.BytesIO(result.original_png))), array)
    assert Image.open(io.BytesIO(result.overlay_png)).size == image.size
    assert heat.shape == array.shape[:2] and heat[30, 145] == 255 and heat[60, 25] == 0
    assert result.metadata["target_class"] == "green" and result.metadata["omitted"][0]["component"] == "unknown"
    agent.classes.append("invalid-index")
    assert not generate_gradcam(image, dict(target, pred="invalid-index"), agent=agent).metadata["available"]
    assert not model.layer4._forward_hooks
    agent.models = [unsupported]
    assert not generate_gradcam(image, target, agent=agent).metadata["available"]


@pytest.mark.skipif(not os.getenv("A2_MODEL_DIR"), reason="requires frozen development runtime")
def test_trained_models_concurrent_equivalence():
    from backend.agents.a2_diagnosis import _get_agent
    agent = _get_agent()
    image = Image.fromarray(fixture()[0])
    before = agent.predict(image)
    with ThreadPoolExecutor(max_workers=3) as pool:
        maps = [pool.submit(generate_gradcam, image, before, agent=agent) for _ in range(2)]
        assert pool.submit(agent.predict, image).result() == before
    first, second = [job.result() for job in maps]
    assert first.metadata["available"] and first.metadata["target_class"] == before["pred"]
    assert first.heatmap_png == second.heatmap_png
    assert len(first.metadata["contributors"]) + len(first.metadata["omitted"]) == 5
    assert agent.predict(image) == before
    for network in agent.models:
        assert all(not layer._forward_hooks for layer in network.module.modules())
        assert all(p.grad is None for p in network.module.parameters())

@pytest.mark.skipif(not (os.getenv("DERMAGUARD_TEST_IMAGE") and os.getenv("A2_MODEL_DIR")),
                    reason="requires an approved development image and frozen A2")
def test_development_asset_listing():
    import json
    from pathlib import Path
    from backend.agents.a2_diagnosis import _get_agent
    from backend.explainability.comparison import compare_lesions

    agent = _get_agent()
    source = Path(os.environ["DERMAGUARD_TEST_IMAGE"]).read_bytes()
    expected = agent.predict(source)
    with torch.inference_mode():
        result = generate_gradcam(source, agent=agent)
    assert result.metadata["available"]
    assert result.metadata["target_class"] == expected["pred"]
    assert agent.predict(source) == expected
    overlay = Image.open(io.BytesIO(result.overlay_png))
    assert overlay.format == "PNG" and overlay.size == Image.open(io.BytesIO(source)).size
    assert result.metadata["width"] == overlay.width and result.metadata["height"] == overlay.height
    sid = "00000000-0000-4000-8000-000000000001"
    url = f"/api/v2/screenings/{sid}/visuals/gradcam_heatmap"
    listing = json.dumps({"screening_id": sid, "assets": [dict(result.metadata, url=url)]})
    assert os.environ["A2_MODEL_DIR"] not in listing and "base64" not in listing
    quality = {"image_reliable": True, "mask_reliable": False}
    comparison = compare_lesions(source, source, None, None, baseline_quality=quality, current_quality=quality)
    assert not comparison["available"]
