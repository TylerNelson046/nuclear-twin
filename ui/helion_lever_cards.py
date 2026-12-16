"""Exploration lever cards L1–L4 + comparison KPI strip (HelionTwoModeSpec.md §5.1, §5.4).

Sourced card metadata + pure orchestration. NO physics math, NO Streamlit. Every Q_eng
number traces to the SAME engine seam the rest of the module uses
(``compute_cycle_energy_budget`` via :func:`helion_recovery_sweep.q_eng_at_recovery`) — no
forked codepath, no duplicated [H-15] formula. This is the single-engine discipline of
HelionTwoModeSpec.md §6: the levers are *parameters fed to the one core*, never a new path.

How each lever reaches the engine (HelionTwoModeSpec.md §3.2, §4):
  - **L1 η_recover** → the single [H-15] recovery term, applied *post-hoc* on a finished
    trajectory (no η_DEC·η_recover stack, §4.2 #2). The dominant lever: Q_eng is linear in
    η_recover ([H-15]), so it moves the headline most (S1, S2, S3).
  - **L3 T_i/T_e** → the [H-9] override carried into ``run_single_pulse`` (an assumption
    injection, not a model output — S5, S6). It changes the *trajectory*, so its effect is
    read from a re-run at the dialed ratio. Its physical value is suppressing P_brem ∝ √T_e
    ([H-10], §4.4), surfaced separately as a live diagnostic.
  - **L2 f_rep** → average-power accounting only; per-pulse Q_eng is invariant under
    repetition rate (§4.1). Its per-pulse Q_eng contribution is therefore 0 by construction.
  - **L4 breeding** → removed in Phase F (the Mode-C fuel-cycle machinery it toggled was
    deleted; HelionTwoModeSpec §3.2 L4 is documented but not exposed).

Honesty invariants (HelionTwoModeSpec.md §3.3, §5, §8 gate):
  1. Three-column strip orders Helion-target ≥ Exploration ≥ Faithful in Q_eng, and the
     target column stays **< 1** (E_cap fixed and locked; only L1→0.95 and L3→10 are
     headroom, both Helion-sourced). Faithful is the anchor.
  2. Sensitivity ranks levers by isolated Q_eng swing; L1 is the largest mover ([H-15]
     linearity, §3.3).
  3. Every Exploration value is conditional ("IF assumption holds"), never a prediction (§7).
"""

from __future__ import annotations

from dataclasses import dataclass

import config as cfg
from .helion_gap import NET_POWER_Q_ENG
from .helion_recovery_sweep import q_eng_at_recovery

# Target net-gain line — shown, never asserted (§5.1, §5.2).
TARGET_Q_ENG: float = NET_POWER_Q_ENG

# L1 recovery band [H-15] (S1, S2, S3): Faithful default == locked η_DEC; ceiling 0.95.
ETA_RECOVER_DEFAULT: float = float(cfg.ETA_RECOVER_DEFAULT)
ETA_RECOVER_CEILING: float = float(cfg.ETA_RECOVER_CEILING)
# L3 contested-ratio band [H-9]/[H-10] (S5, S6): floor 2.7 (equipartition collapse), cap 10.
TI_TE_RATIO_FLOOR: float = float(cfg.TI_TE_RATIO_FLOOR)
TI_TE_RATIO_CEILING: float = float(cfg.TI_TE_RATIO_CEILING)
# L2 rep-rate band (average power only) [H-15] (S7, S8).
F_REP_DEFAULT_HZ: float = float(cfg.F_REP_DEFAULT_HZ)
F_REP_CEILING_HZ: float = float(cfg.F_REP_CEILING_HZ)


# ---------------------------------------------------------------------------
# Disclaimers — HelionTwoModeSpec.md §3.5 (Exploration), §4.4 (P_brem mechanism)
# ---------------------------------------------------------------------------

EXPLORATION_BANNER: str = (
    "Exploration Mode applies assumptions Helion argues for but a classical 0D model "
    "cannot itself produce. Values here are conditional ('if X holds, then…'), not model "
    "predictions. The headline framing holds: favorable assumptions close the gap; net "
    "gain still requires physics outside this 0D model (HelionTwoModeSpec.md §3.5)."
)

# L3 carries the strongest label: the single contested, load-bearing quantity (§3.5, S5).
L3_CONTESTABILITY_LABEL: str = (
    "Strongest contestability: T_i/T_e is the single load-bearing assumption Lackner (2026, "
    "S5) disputes. It is an assumption injection that OVERRIDES the classical equipartition "
    "collapse ([H-9]) — never a model output, never a derived result. Lackner argues "
    "collisional ion→electron transfer exceeds fusion power by ≳1 order at 100 keV and ≳2 "
    "orders at 40 keV, so this ratio cannot survive at reactor conditions."
)

# §4.4: L3's mechanism is brem suppression, not a direct Q_eng term.
P_BREM_DIAGNOSTIC_CAPTION: str = (
    "L3's mechanism is indirect (HelionTwoModeSpec.md §4.4): a high T_i/T_e keeps T_e low so "
    "bremsstrahlung P_brem ∝ √T_e ([H-10]) stays suppressed while ion-driven fusion proceeds "
    "(S3). P_brem is shown live so the mechanism of the ratio lever is visible — not just its "
    "Q_eng effect."
)

KPI_STRIP_CAPTION: str = (
    "Three-column comparison (HelionTwoModeSpec.md §5.1): Faithful is the honest 0D anchor; "
    "Exploration is the current sliders; Helion-target pins every lever to its Helion-sourced "
    "ceiling. The trend toward Q_eng = 1 is real — and the target column stays below it. "
    "E_cap is fixed and locked in every column; only L1→0.95 and L3→10 are headroom."
)


# ---------------------------------------------------------------------------
# Lever card metadata — each lever sourced to Helion + its opposing view (§5.4)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LeverCard:
    """Static §5.4 card metadata for one Exploration lever.

    Carries the slider bounds, the Helion quote + source IDs, the [H-n] it couples into, and
    the opposing view (with its own source). ``moves_per_pulse_qeng`` records whether the
    lever changes single-pulse Q_eng at all — False for L2 (average power only),
    so its per-pulse contribution is honestly reported as 0.
    """

    lever_id: str                  # "L1".."L3"
    key: str                       # lever override key (matches LEVER_KEYS)
    name: str
    h_eq: str                      # "[H-15]" etc — the coupled governing equation
    couples: str                   # one-line coupling description
    helion_quote: str
    sources: tuple[str, ...]       # Helion source IDs backing the claim
    opposing_view: str
    opposing_sources: tuple[str, ...]
    slider_lo: float
    slider_hi: float
    slider_default: float
    unit: str
    moves_per_pulse_qeng: bool


LEVER_CARDS: tuple[LeverCard, ...] = (
    LeverCard(
        lever_id="L1",
        key="eta_recover",
        name="Direct conversion efficiency",
        h_eq="[H-15]",
        couples="E_recovered = η·(W_exp + charged fusion); raises the recovered fraction",
        helion_quote=(
            "“As much as 90% of the energy in the system ends up in the magnetic fields… we "
            "can recover most of the initial charge.” Net gain is possible if 95% of the "
            "input energy per pulse is recovered (η_elec), even at Q_sci < 1."
        ),
        sources=("S1", "S2", "S3"),
        opposing_view=(
            "Wurzel-Hsu typical-efficiency caveat (S2): the η_in ≈ 1 optimism is flagged "
            "against their typical-efficiency tables — recovery this high is Helion's stated "
            "claim, not a demonstrated device measurement. Ceiling hard-capped at 0.95 "
            "(Helion's own threshold) so the mode cannot trivially fake Q_eng = 1."
        ),
        opposing_sources=("S2",),
        slider_lo=cfg.ETA_RECOVER_SWEEP_FLOOR,
        slider_hi=cfg.ETA_RECOVER_CEILING,
        slider_default=cfg.ETA_RECOVER_DEFAULT,
        unit="—",
        moves_per_pulse_qeng=True,
    ),
    LeverCard(
        lever_id="L2",
        key="f_rep",
        name="Repetition rate f_rep",
        h_eq="[H-15]",
        couples="average-power accounting ONLY; amortizes fixed per-cycle overhead",
        helion_quote=(
            "System intended for ~1 Hz, scaling toward 1–10 Hz: “short bursts… add up to "
            "significant, commercial levels when operated at a high repetition rate.”"
        ),
        sources=("S7", "S8", "S9"),
        opposing_view=(
            "Per-pulse vs average-power honesty (§4.1): rep rate raises AVERAGE power, NOT "
            "per-pulse Q_eng — so its single-pulse Q_eng contribution is 0 here. The 1–10 Hz "
            "figures are design intent, not demonstrated sustained operation (S7, S8)."
        ),
        opposing_sources=("S7", "S8"),
        slider_lo=cfg.F_REP_DEFAULT_HZ,
        slider_hi=cfg.F_REP_CEILING_HZ,
        slider_default=cfg.F_REP_DEFAULT_HZ,
        unit="Hz",
        moves_per_pulse_qeng=False,
    ),
    LeverCard(
        lever_id="L3",
        key="ti_te_ratio",
        name="T_i/T_e ratio (contested assumption)",
        h_eq="[H-9]",
        couples=(
            "OVERRIDES the equipartition collapse; raises P_fus (∝ T_i) and suppresses "
            "P_brem ∝ √T_e ([H-10]). Its Q_eng effect is now DIRECT — [H-15] credits the "
            "charged fusion energy the reversible-adiabat W_exp discards into recovery — but "
            "in 0D D-³He fusion is ~1000× too weak (Lackner S5), so the Q_eng movement is "
            "minuscule. The live P_fus / P_brem diagnostics are its real effect, not a defect."
        ),
        helion_quote=(
            "Kirtley & Milroy's gain case assumes T_i/T_e ≈ 10 from supersonic merge + "
            "adiabatic compression (S6); Helion's position is that kinetic/profile effects "
            "sustain a high ratio that classical 0D under-predicts."
        ),
        sources=("S6",),
        opposing_view=(
            "Lackner (2026, S5) — the contested point: collisional ion→electron transfer "
            "exceeds fusion power by ≳1 order at T_i = 100 keV and ≳2 orders at 40 keV, so "
            "the load-bearing T_i/T_e ≈ 10 cannot survive at reactor conditions. This dial "
            "parameterizes physics 0D cannot resolve — never a model output."
        ),
        opposing_sources=("S5",),
        slider_lo=cfg.TI_TE_RATIO_FLOOR,
        slider_hi=cfg.TI_TE_RATIO_CEILING,
        slider_default=cfg.TI_TE_RATIO_FLOOR,
        unit="—",
        moves_per_pulse_qeng=True,
    ),
)


# ---------------------------------------------------------------------------
# Compute — Q_eng numbers, all through the one [H-15] seam (q_eng_at_recovery)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeverContribution:
    """One lever's live Q_eng contribution at the current slider value (vs Faithful)."""

    lever_id: str
    name: str
    delta_q_eng: float
    moves_per_pulse_qeng: bool


def faithful_q_eng(faithful_traj, baseline: dict[str, float]) -> float:
    """Q_eng of the Faithful anchor: floor trajectory, η_recover at its locked default [H-15]."""
    return q_eng_at_recovery(
        faithful_traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )


# Separate η_circuit contribution id (Decision 8 / Phase E) — not folded into L1–L4.
ETA_CIRCUIT_LEVER_ID: str = "η_circuit"
ETA_CIRCUIT_LEVER_NAME: str = "Magnetic circuit recovery"


def lever_contributions(
    faithful_traj,
    current_ratio_traj,
    baseline: dict[str, float],
    *,
    eta_recover: float,
    eta_circuit: float = 0.0,
) -> tuple[LeverContribution, ...]:
    """Each lever's *isolated* live Q_eng contribution at current sliders (vs Faithful).

    Decision 8 / Phase E — isolated marginals, no double attribution:
      - L1: change η_recover only (η_circuit pinned at 0)
      - L3: change T_i/T_e only (η_recover = default, η_circuit = 0)
      - η_circuit: change η_circuit only on the faithful trajectory
      - L2/L4: 0 for per-pulse Q_eng (§4.1, §3.2)

    Returns L1–L4 contributions followed by a dedicated η_circuit contribution.
    """
    base_q = q_eng_at_recovery(
        faithful_traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )
    # L1 — η_recover only; never fold η_circuit into this marginal.
    l1_q = q_eng_at_recovery(
        faithful_traj, eta_recover=eta_recover, baseline=baseline, eta_circuit=0.0,
    )
    # L3 — ratio trajectory only; Faithful η_recover and η_circuit = 0.
    l3_q = q_eng_at_recovery(
        current_ratio_traj,
        eta_recover=ETA_RECOVER_DEFAULT,
        baseline=baseline,
        eta_circuit=0.0,
    )
    # Separate η_circuit lever — only this axis moves on the faithful trajectory.
    circuit_q = q_eng_at_recovery(
        faithful_traj,
        eta_recover=ETA_RECOVER_DEFAULT,
        baseline=baseline,
        eta_circuit=eta_circuit,
    )
    by_id: dict[str, float] = {
        "L1": l1_q - base_q,
        "L2": 0.0,
        "L3": l3_q - base_q,
    }
    cards = tuple(
        LeverContribution(
            lever_id=card.lever_id,
            name=card.name,
            delta_q_eng=by_id[card.lever_id],
            moves_per_pulse_qeng=card.moves_per_pulse_qeng,
        )
        for card in LEVER_CARDS
    )
    circuit = LeverContribution(
        lever_id=ETA_CIRCUIT_LEVER_ID,
        name=ETA_CIRCUIT_LEVER_NAME,
        delta_q_eng=circuit_q - base_q,
        moves_per_pulse_qeng=True,
    )
    return cards + (circuit,)


