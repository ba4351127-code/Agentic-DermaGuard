from io import BytesIO
import json
from xml.sax.saxutils import escape

from backend.history.findings import recommendation


def render(row, result, assets, comparison):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import (
        Image,
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
    )

    out = BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#164c52")
    story = []

    def line(text, style="BodyText"):
        story.append(Paragraph(escape(str(text)), styles[style]))

    line("Agentic DermaGuard", "Title")
    line("Private screening report", "Heading2")
    for title, value in (
        ("Screening", row["id"]),
        ("Screened at (UTC)", row["created"]),
        ("Model version", row["version"]),
        ("Screening decision", result["decision"]),
        ("Model prediction", result["prediction"]),
        ("Model confidence", result["confidence"]),
    ):
        if value is not None:
            line(f"{title}: {value}")
    line("Main findings", "Heading2")
    for reason in result["rationale"]:
        line(reason)
    for issue in result["agents"].get("A1", {}).get("issues", []):
        line(f"Image quality: {issue}")
    if result["class_probabilities"]:
        line("Model class scores", "Heading3")
        line(
            "   |   ".join(
                f"{label}: {value:.3f}"
                for label, value in result["class_probabilities"].items()
            )
        )
    line("Recommended next step", "Heading2")
    line(recommendation(result))
    line("Limitations", "Heading2")
    line(
        "Research prototype. This screening is not a medical diagnosis. Model confidence "
        "is not the probability of disease. Image quality can affect the result."
    )
    if comparison and comparison["lesion"]["available"]:
        line("Registered historical comparison", "Heading2")
        lesion = comparison["lesion"]
        line(
            f"Baseline {comparison['baseline']['created_at']}. Method: {lesion['method']}. "
            f"Mask overlap (IoU): {lesion['overlap_iou']:.3f}. "
            f"Fractional area change: {lesion['area_delta_fraction']:.3f}."
        )
        line(comparison["limitation"])
    labels = {
        "image": "Original image",
        "gradcam_heatmap": "Grad-CAM model attribution",
        "quality_overlay": "Measured image quality regions",
        "segmentation_mask": "Measured lesion boundary (mask)",
    }
    for asset in assets:
        metadata = json.loads(asset["metadata"])
        if asset["kind"] == "gradcam_heatmap":
            line(
                f"Attribution target: {metadata['target_class']}. Method: {metadata['method']}. "
                f"Model: {metadata['model_version']}."
            )
        if asset["kind"] == "quality_overlay":
            for flag in metadata["quality"]["flags"]:
                line(f"Quality flag: {flag['code']} ({flag['severity']}).")
        stream = BytesIO(asset["content"])
        width, height = ImageReader(stream).getSize()
        scale = min(420 / width, 300 / height)
        story.append(
            KeepTogether(
                [
                    Spacer(1, 12),
                    Paragraph(labels[asset["kind"]], styles["Heading2"]),
                    Image(stream, width * scale, height * scale),
                ]
            )
        )

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.drawString(
            72, 36, "Agentic DermaGuard  |  Confidential research screening"
        )
        canvas.drawRightString(A4[0] - 72, 36, str(doc.page))

    SimpleDocTemplate(out, pagesize=A4, title="Private screening report").build(
        story, onFirstPage=footer, onLaterPages=footer
    )
    return out.getvalue()
