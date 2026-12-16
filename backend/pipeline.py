from importlib import import_module
from collections.abc import Mapping
from typing import Any

from backend.agents.a5_safety import review_safety
from backend.agents.a6_coordinator import coordinate


class AgentsNotReady(RuntimeError):
    pass


class AgentContractError(RuntimeError):
    pass


class AgentProcessingError(RuntimeError):
    pass


def _to_dict(output: Any, agent_id: str) -> dict[str, Any]:
    if hasattr(output, "model_dump"):
        output = output.model_dump()
    elif hasattr(output, "dict"):
        output = output.dict()

    if not isinstance(output, Mapping):
        raise AgentContractError(
            f"{agent_id} must return a dictionary-like result."
        )

    return dict(output)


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
            f"{agent_id} is unavailable."
        ) from exc

    try:
        return _to_dict(
            runner(image_bytes, metadata), agent_id
        )
    except FileNotFoundError as exc:
        raise AgentsNotReady(
            f"{agent_id} required artifact is unavailable."
        ) from exc
    except (AgentContractError, AgentsNotReady):
        raise
    except Exception as exc:
        raise AgentProcessingError(
            f"{agent_id} processing failed."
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
                "A0 image validation failed internally."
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
                "A0 returned an inconsistent validation result."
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
                "A1 issues must be a list."
            )

        if any(
            issue in issues
            for issue in (
                "processing_error",
                "invalid_metadata",
            )
        ):
            raise AgentProcessingError(
                "A1 image processing failed internally."
            )

        quality_status = a1.get("quality_status")

        if quality_status == "FAIL":
            reasons = a1.get("reasons", [])

            if not isinstance(reasons, list):
                raise AgentContractError(
                    "A1 reasons must be a list."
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
                "A1 returned an unknown quality status."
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
                "A4 context agent is unavailable."
            ) from exc

        a4 = _to_dict(
            analyze_context(
                age=metadata.get("age"),
                sex=metadata.get("sex"),
                lesion_location=metadata.get("lesion_location"),
            ),
            "A4",
        )

        agents["A4"] = a4

        # A5 - Safety review
        a5 = review_safety(a1, a2, a3, a4)
        agents["A5"] = a5

        # A6 - Final coordination
        a6 = coordinate(a1, a2, a3, a4, a5)
        agents["A6"] = a6

        probabilities = a2.get("class_probabilities")

        if not isinstance(probabilities, dict):
            raise AgentContractError(
                "A2 class_probabilities must be a dictionary."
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
