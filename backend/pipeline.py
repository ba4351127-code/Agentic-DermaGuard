from importlib import import_module
from collections.abc import Mapping
from typing import Any

from backend.agents.a5_safety import review_safety
from backend.agents.a6_coordinator import coordinate
from backend.agents.a2_contract import normalize_a2_output


class AgentsNotReady(RuntimeError):
    def __init__(self, message, agent_id=None):
        super().__init__(message)
        self.agent_id = agent_id


class AgentContractError(RuntimeError):
    def __init__(self, message, agent_id=None):
        super().__init__(message)
        self.agent_id = agent_id


class AgentProcessingError(RuntimeError):
    def __init__(self, message, agent_id=None):
        super().__init__(message)
        self.agent_id = agent_id


def _to_dict(output: Any, agent_id: str) -> dict[str, Any]:
    if hasattr(output, "model_dump"):
        output = output.model_dump()
    elif hasattr(output, "dict"):
        output = output.dict()

    if not isinstance(output, Mapping):
        raise AgentContractError(
            f"{agent_id} must return a dictionary-like result.", agent_id=agent_id
        )

    return dict(output)


def _run_step(agent_id, function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except (AgentsNotReady, AgentContractError, AgentProcessingError):
        raise
    except Exception as exc:
        raise AgentProcessingError(
            f"{agent_id} processing failed.", agent_id=agent_id
        ) from exc


def _run_module_agent(
    agent_id,
    module_path,
    image_bytes,
    metadata,
):
    try:
        module = import_module(module_path)
        runner = getattr(module, "run_agent")
    except (ImportError, AttributeError) as exc:
        raise AgentsNotReady(
            f"{agent_id} is unavailable.", agent_id=agent_id
        ) from exc

    try:
        output = _to_dict(runner(image_bytes, metadata), agent_id)
        if agent_id == "A2":
            try:
                return normalize_a2_output(output)
            except (TypeError, ValueError) as exc:
                raise AgentContractError(
                    "A2 returned an invalid native output contract.", agent_id="A2"
                ) from exc
        return output
    except FileNotFoundError as exc:
        raise AgentsNotReady(
            f"{agent_id} required artifact is unavailable.", agent_id=agent_id
        ) from exc
    except (AgentContractError, AgentsNotReady):
        raise
    except Exception as exc:
        raise AgentProcessingError(
            f"{agent_id} processing failed.", agent_id=agent_id
        ) from exc


def _early_response(image_id, decision, agents, rationale):
    return {
        "image_id": image_id,
        "prediction": None,
        "decision": decision,
        "confidence": None,
        "class_probabilities": {},
        "agents": agents,
        "rationale": rationale,
    }


class DermaGuardPipeline:

    def predict(self, image_bytes, image_id, metadata):

        agents = {}

        # A0 - Skin validation
        a0 = _run_module_agent(
            "A0",
            "backend.agents.a0_validation",
            image_bytes,
            metadata,
        )

        agents["A0"] = a0
        status = a0.get("status")

        if status == "ERROR":
            raise AgentProcessingError(
                "A0 image validation failed internally.", agent_id="A0"
            )

        if (
            status == "INVALID"
            and a0.get("valid") is False
        ):
            return _early_response(
                image_id,
                "INVALID_INPUT",
                agents,
                [str(a0.get("reason", "Invalid input image."))],
            )

        if (
            status != "VALID"
            or a0.get("valid") is not True
            or a0.get("reason_code") != "OK"
        ):
            raise AgentContractError(
                "A0 returned an inconsistent validation result.", agent_id="A0"
            )

        # A1 - Image quality
        a1 = _run_module_agent(
            "A1",
            "backend.agents.a1_quality",
            image_bytes,
            metadata,
        )

        agents["A1"] = a1
        issues = a1.get("issues", [])

        if not isinstance(issues, list):
            raise AgentContractError(
                "A1 issues must be a list.", agent_id="A1"
            )

        if any(
            issue in issues
            for issue in (
                "processing_error",
                "invalid_metadata",
            )
        ):
            raise AgentProcessingError(
                "A1 image processing failed internally.", agent_id="A1"
            )

        quality_status = a1.get("quality_status")

        if quality_status == "FAIL":
            reasons = a1.get("reasons", [])

            if not isinstance(reasons, list):
                raise AgentContractError(
                "A1 reasons must be a list.", agent_id="A1"
                )

            return _early_response(
                image_id,
                "RE_IMAGE",
                agents,
                [str(reason) for reason in reasons]
                or ["Image quality is insufficient."],
            )

        if quality_status != "PASS":
            raise AgentContractError(
                "A1 returned an unknown quality status.", agent_id="A1"
            )

        # A2 - Diagnosis
        a2 = _run_module_agent(
            "A2",
            "backend.agents.a2_diagnosis",
            image_bytes,
            metadata,
        )

        agents["A2"] = a2

        # A3 - Lesion analysis
        a3 = _run_module_agent(
            "A3",
            "backend.agents.a3_lesion",
            image_bytes,
            {
                **metadata,
                "quality_status": quality_status,
            },
        )

        agents["A3"] = a3

        # A4 - Patient context
        try:
            from backend.agents.a4_context import analyze_context
        except ImportError as exc:
            raise AgentsNotReady(
                "A4 context agent is unavailable.", agent_id="A4"
            ) from exc

        a4 = _run_step(
            "A4", lambda: _to_dict(analyze_context(
                age=metadata.get("age"),
                sex=metadata.get("sex"),
                lesion_location=metadata.get("lesion_location"),
            ), "A4")
        )

        agents["A4"] = a4

        # A5 - Safety review
        a5 = _run_step("A5", review_safety, a1, a2, a3, a4)
        agents["A5"] = a5

        # A6 - Final coordination
        a6 = _run_step("A6", coordinate, a1, a2, a3, a4, a5)
        agents["A6"] = a6

        probabilities = a2.get("class_probabilities")

        if not isinstance(probabilities, dict):
            raise AgentContractError(
                "A2 class_probabilities must be a dictionary.", agent_id="A2"
            )

        return {
            "image_id": image_id,
            "prediction": a6["predicted_label"],
            "decision": a6["triage_decision"],
            "confidence": a2.get("confidence"),
            "class_probabilities": probabilities,
            "agents": agents,
            "rationale": a6["rationale"],
        }


pipeline = DermaGuardPipeline()
