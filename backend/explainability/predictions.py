"""Patient-facing descriptions of A2 labels. Confidence is the returned A2 value."""
import math
from numbers import Real

_CLASSES = {
    "akiec": ("Actinic keratoses and intraepithelial carcinoma",
              "This group includes sun-related changes in surface skin cells and squamous cell carcinoma in situ.",
              "The score cannot distinguish the conditions grouped under this label."),
    "bcc": ("Basal cell carcinoma", "This is a type of skin cancer that starts in basal cells.",
            "A photograph alone cannot establish whether basal cell carcinoma is present."),
    "bkl": ("Benign keratosis-like lesions", "This group includes several growths and spots, such as seborrhoeic keratoses.",
            "Other conditions, including skin cancers, can look similar in an image."),
    "df": ("Dermatofibroma", "A dermatofibroma is a benign growth that often feels like a firm bump.",
           "The model cannot feel the bump or assess its history."),
    "mel": ("Melanoma", "Melanoma is a skin cancer that develops from pigment-producing cells.",
            "The score cannot confirm melanoma or establish its stage."),
    "nv": ("Melanocytic nevi (moles)", "Moles are growths made up of pigment-producing cells.",
           "A mole-like appearance in a photograph cannot exclude skin cancer."),
    "vasc": ("Vascular lesions", "This group includes marks formed by blood vessels, such as angiomas.",
             "A photograph alone cannot identify the type of vascular lesion or exclude other causes."),
}


def confidence_category(confidence):
    """Map a calibrated confidence score [0, 1] to a plain-language display category.

    Display bands are informational only and do not alter Phase 1 decision thresholds.
    """
    if isinstance(confidence, bool) or not isinstance(confidence, Real) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("Expected a confidence between zero and one.")
    score = float(confidence)
    if score >= 0.80:
        return "High confidence"
    if score >= 0.50:
        return "Moderate confidence"
    return "Low confidence"


def explain_prediction(label, confidence):
    if label not in _CLASSES or isinstance(confidence, bool) or not isinstance(confidence, Real) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("Expected a known A2 label and a confidence between zero and one.")
    name, description, limitation = _CLASSES[label]
    category = confidence_category(confidence)
    next_step = ("Arrange a prompt clinical assessment of this spot." if label in {"bcc", "akiec", "mel"}
                 else "Discuss the spot with a clinician, especially if it is new, changing, bleeding or causing concern.")
    return {"label": label, "full_name": name, "description": description,
            "meaning": f"Of the seven groups it compares, the model gave its highest score to {name.lower()}.",
            "confidence": float(confidence), "confidence_category": category,
            "confidence_note": "This is the model's calibrated score for this image. A clinician needs more information to make a diagnosis.",
            "limitations": limitation, "next_steps": next_step}
