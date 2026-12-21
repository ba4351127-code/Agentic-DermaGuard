"""Read-only backend setup diagnostic for a local checkout."""

import importlib
import importlib.metadata
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REQUIRED = {
    "A0": ("a0_config.json", "a0_model.joblib", "a0_backbone.pth"),
    "A2": (
        "a2_config.json",
        "densenet121.pth",
        "efficientnet_b0.pth",
        "mobilenet_v3_large.pth",
        "resnet18.pth",
        "resnet50.pth",
    ),
}
DEFAULTS = {"A0": ROOT / "models" / "a0", "A2": ROOT / "models" / "a2"}


def main():
    print(f"Python: {sys.version.split()[0]} ({sys.executable})")
    for package in ("numpy", "opencv-python-headless", "torch", "torchvision", "scikit-learn", "pillow", "joblib"):
        try:
            print(f"{package}: {importlib.metadata.version(package)}")
        except importlib.metadata.PackageNotFoundError:
            print(f"{package}: MISSING")

    failed = False
    for agent, files in REQUIRED.items():
        path = Path(os.environ.get(f"{agent}_MODEL_DIR", str(DEFAULTS[agent]))).expanduser()
        if not path.is_absolute():
            path = (ROOT / path).resolve()
        print(f"{agent} model directory: {path}")
        missing = [name for name in files if not (path / name).is_file()]
        if missing:
            failed = True
            print(f"  MISSING artifacts: {', '.join(missing)}")
        else:
            print("  Required artifacts: present")

    for module in ("backend.main", "backend.agents.a0_validation", "backend.agents.a1_quality", "backend.agents.a2_diagnosis", "backend.agents.a3_lesion"):
        try:
            importlib.import_module(module)
            print(f"Import {module}: OK")
        except Exception as exc:
            failed = True
            print(f"Import {module}: FAILED ({type(exc).__name__}: {exc})")

    for agent, module_name in (("A0", "backend.agents.a0_validation"), ("A2", "backend.agents.a2_diagnosis")):
        try:
            module = importlib.import_module(module_name)
            module._get_agent()
            print(f"{agent} initialization: OK")
        except Exception as exc:
            failed = True
            print(f"{agent} initialization: FAILED ({type(exc).__name__}: {exc})")

    print("AUTO_TRIAGE: disabled unless explicit confidence thresholds are set")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
