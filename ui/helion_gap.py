""""What it takes" readout — minimum η_DEC / E_cap to reach net power.

Pure orchestration (no Streamlit). Complements the ghost marker: the marker answers
"can a core slider alone reach Q_eng = 1?" (no — concern #2). This answers "at THIS
plasma point, with core sliders held fixed, what recovery/drive change WOULD close
the gap?" — reported as a stated cost beside the Polaris baseline, never an
optimistic promise.

Exactness. Q_eng = η_DEC·(W_exp + E_fus_charged_coupled)/E_cap, and the two energy
terms depend only on the trajectory (core sliders + r_w), never on η_DEC or E_cap
(proven exactly by the concern-1 ratio tests). So at a fixed plasma point the
requirements are analytic from a single baseline run giving Q_eng0:

    η_DEC_req = η_DEC_baseline / Q_eng0     (hold E_cap; raise recovery)
    E_cap_req = Q_eng0 · E_cap_baseline     (hold η_DEC; shrink wall-plug)

Anti-optimism (load-bearing). Requirements are reported at their TRUE value even
when they exceed the Experimental engineering bounds (η_DEC > 0.95 ceiling, E_cap <
1 MJ floor). At realistic plasma points the gap is NOT closable within plausible
engineering — that is the honest, and most striking, result the tool can give. A
requirement of 6.4 is reported as "> 0.95 — beyond the explorable range", NEVER
clamped down to "0.95 reaches".
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import config as cfg

NET_POWER_Q_ENG: float = 1.0
_GAP_N_POINTS: int = 120


@dataclass(frozen=True)
class LeverRequirement:
    """The change to one §2d constant needed to reach net power at a plasma point.

    ``required`` is the TRUE analytic value, never clamped to ``bound``. ``within_range``
    is False when that true value falls outside the Experimental engineering bound
    (η_DEC ceiling / E_cap floor) — the anti-optimism flag.
    """

    constant: str          # "eta_DEC" | "E_cap"
    baseline: float        # Polaris device value
    required: float        # true value to reach Q_eng = 1 (may exceed bound)
    bound: float           # Experimental ceiling (η_DEC) or floor (E_cap)
    favorable: str         # "high" (η_DEC) | "low" (E_cap)
    within_range: bool     # required achievable within Experimental bounds
    already_met: bool      # Q_eng0 ≥ 1 already → no change needed
    unit: str = ""

    def message(self) -> str:
        if self.already_met:
            return "already at or above net power (Q_eng ≥ 1)"
        if self.constant == "eta_DEC":
            if self.within_range:
                return (
                    f"requires η_DEC ≥ {self.required:.3f} "
                    f"(Polaris {self.baseline:.2f})"
                )
            return (
                f"requires η_DEC > {self.bound:.2f} — "
                "beyond the explorable engineering range"
            )
        # E_cap
        if self.within_range:
            return (
                f"requires E_cap ≤ {self.required / 1e6:.2f} MJ "
                f"(Polaris {self.baseline / 1e6:.0f} MJ)"
            )
        return (
            f"requires E_cap < {self.bound / 1e6:.0f} MJ — "
            "beyond the explorable engineering range"
        )


@dataclass(frozen=True)
class GapReadout:
    """Net-power gap analysis at one plasma point (core sliders held fixed)."""

    q_eng_baseline: float          # Q_eng at the Polaris-baseline constants
    baseline_constants: dict[str, float]
    eta_dec: LeverRequirement
    e_cap: LeverRequirement

    @property
    def closable_within_range(self) -> bool:
        """True if either lever reaches net power within Experimental bounds."""
        return self.eta_dec.within_range or self.e_cap.within_range


def eta_dec_requirement(
    q_eng0: float,
    baseline: float,
    ceiling: float = cfg.HELION_EXP_ETA_DEC_HI,
) -> LeverRequirement:
    """Minimum η_DEC to reach net power at a point with gain ``q_eng0`` (hold E_cap)."""
    if not math.isfinite(q_eng0) or q_eng0 <= 0.0:
        return LeverRequirement(
            "eta_DEC", baseline, math.inf, ceiling, "high",
            within_range=False, already_met=False, unit="—",
        )
    required = baseline / q_eng0
    already = q_eng0 >= NET_POWER_Q_ENG
    return LeverRequirement(
        "eta_DEC", baseline, float(required), ceiling, "high",
        within_range=bool(required <= ceiling),
        already_met=bool(already),
        unit="—",
    )


def e_cap_requirement(
    q_eng0: float,
    baseline: float,
    floor: float = cfg.HELION_EXP_E_CAP_LO,
) -> LeverRequirement:
    """Maximum E_cap to reach net power at a point with gain ``q_eng0`` (hold η_DEC)."""
    if not math.isfinite(q_eng0) or q_eng0 <= 0.0:
        return LeverRequirement(
            "E_cap", baseline, 0.0, floor, "low",
            within_range=False, already_met=False, unit="J",
        )
    required = q_eng0 * baseline
    already = q_eng0 >= NET_POWER_Q_ENG
    return LeverRequirement(
        "E_cap", baseline, float(required), floor, "low",
        within_range=bool(required >= floor),
        already_met=bool(already),
        unit="J",
    )

