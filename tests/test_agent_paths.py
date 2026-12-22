from pathlib import Path
from unittest.mock import patch

from backend.agents import a0_validation, a2_diagnosis


def test_a0_default_artifacts_are_repository_relative():
    previous = a0_validation._agent
    try:
        with patch.dict("os.environ", {}, clear=True), patch.object(
            a0_validation, "SkinValidationAgent"
        ) as constructor:
            a0_validation._agent = None
            a0_validation._get_agent()

        constructor.assert_called_once_with(str(Path(a0_validation.__file__).resolve().parents[2] / "models" / "a0"))
    finally:
        a0_validation._agent = previous


def test_a2_default_artifacts_are_repository_relative():
    previous = a2_diagnosis._agent
    try:
        with patch.dict("os.environ", {}, clear=True), patch.object(
            a2_diagnosis, "DiagnosisAgent"
        ) as constructor:
            a2_diagnosis._agent = None
            a2_diagnosis._get_agent()

        constructor.assert_called_once_with(str(Path(a2_diagnosis.__file__).resolve().parents[2] / "models" / "a2"))
    finally:
        a2_diagnosis._agent = previous


def test_absolute_model_directory_overrides_are_preserved(tmp_path):
    override = str(tmp_path.resolve())
    previous_a0 = a0_validation._agent
    previous_a2 = a2_diagnosis._agent
    try:
        with patch.dict("os.environ", {"A0_MODEL_DIR": override, "A2_MODEL_DIR": override}), patch.object(
            a0_validation, "SkinValidationAgent"
        ) as a0_constructor, patch.object(
            a2_diagnosis, "DiagnosisAgent"
        ) as a2_constructor:
            a0_validation._agent = None
            a2_diagnosis._agent = None
            a0_validation._get_agent()
            a2_diagnosis._get_agent()

        a0_constructor.assert_called_once_with(override)
        a2_constructor.assert_called_once_with(override)
    finally:
        a0_validation._agent = previous_a0
        a2_diagnosis._agent = previous_a2
