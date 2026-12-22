"""Competition-only decision configuration; live API settings stay separate."""

from dataclasses import dataclass
from typing import Literal


CONF_TAU_CHOICES = (0.95,)
CONFIDENCE_CHOICES = CONF_TAU_CHOICES
PROPOSED_CONF_TAU = 0.95  # Member 1 approved; formal team approval is pending.
MARGIN_TAU = 0.15
MANDATORY_REFER = frozenset({"mel", "bcc", "akiec"})
A0_MODES = ("disabled", "log-only")


@dataclass(frozen=True)
class SubmissionConfig:
    confidence_tau: float
    margin_tau: float = MARGIN_TAU
    mandatory_refer: frozenset[str] = MANDATORY_REFER
    a0_mode: Literal["disabled", "log-only"] = "log-only"

    def __post_init__(self):
        if self.confidence_tau not in CONFIDENCE_CHOICES:
            raise ValueError("confidence_tau must be explicitly selected as 0.90 or 0.95.")
        if self.margin_tau != MARGIN_TAU:
            raise ValueError(f"margin_tau is fixed at {MARGIN_TAU:.2f}.")
        if self.mandatory_refer != MANDATORY_REFER:
            raise ValueError("mandatory_refer is fixed to mel, bcc, and akiec.")
        if self.a0_mode not in A0_MODES:
            raise ValueError(f"a0_mode must be one of {A0_MODES}.")

    def as_dict(self) -> dict:
        return {
            "CONF_TAU": self.confidence_tau,
            "MARGIN_TAU": self.margin_tau,
            "MANDATORY_REFER": sorted(self.mandatory_refer),
            # This is the exact settings object consumed by the default A5 reviewer.
            "DERMAGUARD_LESION_REFER_THRESHOLD": None,
            "a0_mode": self.a0_mode,
            "a3_reliability_veto": True,
            "a3_conflict_veto": True,
            "offline_bypassed_a5_trigger": "LESION_THRESHOLD_UNSET",
            "live_auto_triage_enabled": False,
        }
