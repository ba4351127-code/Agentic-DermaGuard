"""Adapters for optional modules supplied by the explainability workstream."""


def gradcam(screening_id, source, result):
    a2 = result["agents"].get("A2")
    if not a2:
        return None
    try:
        from backend.visuals.gradcam import generate_gradcam
    except ModuleNotFoundError:
        return None
    attribution = generate_gradcam(source, prediction=a2)
    if attribution.metadata.get("available") is True:
        return attribution.overlay_png, attribution.metadata
    return None


def member_comparison(*images_and_masks, baseline_quality, current_quality):
    try:
        from backend.explainability.comparison import compare_lesions
    except ModuleNotFoundError:
        return {"available": False, "reliability": "unavailable"}
    return compare_lesions(
        *images_and_masks,
        baseline_quality=baseline_quality,
        current_quality=current_quality
    )
