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
  - **L4 breeding** → [H-14] fuel-cycle trend over many pulses; no per-pulse Q_eng effect
    (§3.2 L4 bound — show the trend, never a breakeven crossing).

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
from .helion_two_axis_readout import build_two_axis_readout, cycle_budget_at_levers

# Target net-gain line — shown, never asserted (§5.1, §5.2).
TARGET_Q_ENG: float = NET_POWER_Q_ENG

# L1 recovery band [H-15] (S1, S2, S3): Faithful default == locked η_DEC; ceiling 0.95.
ETA_RECOVER_DEFAULT: float = float(cfg.ETA_RECOVER_DEFAULT)
ETA_RECOVER_CEILING: float = float(cfg.ETA_RECOVER_CEILING)
# L3 contested-ratio band [H-9]/[H-10] (S5, S6): floor 2.7 (equipartition collapse), cap 10.
TI_TE_RATIO_FLOOR: float = float(cfg.TI_TE_RATIO_FLOOR)
TI_TE_RATIO_CEILING: float = float(cfg.TI_TE_RATIO_CEILING)
# L2 rep-rate band (average power only) [H-15] (S7, S8); L4 breeding toggle [H-14] (S8, S9).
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
    lever changes single-pulse Q_eng at all — False for L2 (average power only) and L4
    (fuel-cycle trend), so their per-pulse contribution is honestly reported as 0.
    """

    lever_id: str                  # "L1".."L4"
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
        couples="average-power / Mode-B accounting ONLY; amortizes fixed per-cycle overhead",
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
    LeverCard(
        lever_id="L4",
        key="breeding_enabled",
        name="Fuel-cycle breeding (cumulative pulses)",
        h_eq="[H-14]",
        couples="³He/T breeding + decay over device life (Mode C); fuel-inventory trend",
        helion_quote=(
            "D-D breeds ³He and T (which decays to ³He), a renewable D-He³ fuel cycle; "
            "continued pulses improve fuel inventory over device life (S8, S9)."
        ),
        sources=("S8", "S9"),
        opposing_view=(
            "Breeding gain is small per pulse (§3.2 L4 bound): this shows the fuel-inventory "
            "TREND over many pulses, not a per-pulse Q_eng gain and never a breakeven "
            "crossing. [H-15] now credits charged fusion into recovery, but breeding's "
            "single-pulse effect on Q_eng is negligible — it moves the fuel-inventory "
            "diagnostic ([H-14]) over device life, not per-pulse Q_eng. Honest framing."
        ),
        opposing_sources=("S8",),
        slider_lo=0.0,
        slider_hi=1.0,
        slider_default=float(cfg.BREEDING_ENABLED_DEFAULT),
        unit="off/on",
        moves_per_pulse_qeng=False,
    ),
)


# ---------------------------------------------------------------------------
# Compute — Q_eng numbers, all through the one [H-15] seam (q_eng_at_recovery)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LeverSensitivity:
    """Isolated Q_eng swing of one lever from Faithful → its ceiling (others at floor)."""

    lever_id: str
    name: str
    delta_q_eng: float
    moves_per_pulse_qeng: bool


@dataclass(frozen=True)
class LeverContribution:
    """One lever's live Q_eng contribution at the current slider value (vs Faithful)."""

    lever_id: str
    name: str
    delta_q_eng: float
    moves_per_pulse_qeng: bool


@dataclass(frozen=True)
class KpiColumn:
    """One column of the §5.1 comparison strip."""

    label: str
    q_eng: float
    q_sci: float
    fusion_recovery_delta_q: float
    assumption: str


@dataclass(frozen=True)
class KpiStrip:
    """Faithful | Exploration | Helion-target Q_eng comparison (§5.1)."""

    faithful: KpiColumn
    exploration: KpiColumn
    target: KpiColumn
    target_line: float = TARGET_Q_ENG


def faithful_q_eng(faithful_traj, baseline: dict[str, float]) -> float:
    """Q_eng of the Faithful anchor: floor trajectory, η_recover at its locked default [H-15]."""
    return q_eng_at_recovery(
        faithful_traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )


# Separate η_circuit contribution id (Decision 8 / Phase E) — not folded into L1–L4.
ETA_CIRCUIT_LEVER_ID: str = "η_circuit"
ETA_CIRCUIT_LEVER_NAME: str = "Magnetic circuit recovery"


def lever_sensitivities(
    faithful_traj,
    ceiling_ratio_traj,
    baseline: dict[str, float],
) -> tuple[LeverSensitivity, ...]:
    """Rank levers by isolated Q_eng swing (Faithful → that lever alone at its ceiling).

    L1 swings η_recover to its 0.95 ceiling on the *faithful* trajectory ([H-15], post-hoc),
    with η_circuit pinned at 0. L3 swings T_i/T_e to its ceiling at Faithful η_recover /
    η_circuit = 0. η_circuit swings alone to ETA_CIRCUIT_MAX on the faithful trajectory.
    L2/L4 do not move per-pulse Q_eng (§4.1, §3.2). Ranked descending by |delta_q_eng|.

    Args:
        faithful_traj:      single-pulse trajectory at the Faithful (floor) ratio.
        ceiling_ratio_traj: trajectory re-run at T_i/T_e = ceiling (L3 override).
        baseline:           resolved §2d constants {r_w, E_cap, eta_DEC, ...}.
    Returns:
        LeverSensitivity tuple, sorted by |delta_q_eng| descending.
    """
    base_q = faithful_q_eng(faithful_traj, baseline)
    l1_q = q_eng_at_recovery(
        faithful_traj, eta_recover=ETA_RECOVER_CEILING, baseline=baseline, eta_circuit=0.0,
    )
    l3_q = q_eng_at_recovery(
        ceiling_ratio_traj, eta_recover=ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )
    circuit_q = q_eng_at_recovery(
        faithful_traj,
        eta_recover=ETA_RECOVER_DEFAULT,
        baseline=baseline,
        eta_circuit=float(cfg.ETA_CIRCUIT_MAX),
    )
    by_id: dict[str, float] = {
        "L1": l1_q - base_q,
        "L2": 0.0,
        "L3": l3_q - base_q,
        "L4": 0.0,
        ETA_CIRCUIT_LEVER_ID: circuit_q - base_q,
    }
    sens = [
        LeverSensitivity(
            lever_id=card.lever_id,
            name=card.name,
            delta_q_eng=by_id[card.lever_id],
            moves_per_pulse_qeng=card.moves_per_pulse_qeng,
        )
        for card in LEVER_CARDS
    ]
    sens.append(
        LeverSensitivity(
            lever_id=ETA_CIRCUIT_LEVER_ID,
            name=ETA_CIRCUIT_LEVER_NAME,
            delta_q_eng=by_id[ETA_CIRCUIT_LEVER_ID],
            moves_per_pulse_qeng=True,
        )
    )
    return tuple(sorted(sens, key=lambda s: abs(s.delta_q_eng), reverse=True))


@dataclass(frozen=True)
class L4FuelInventoryReadout:
    """Cumulative fuel-inventory change over a Mode C run — L4 card readout [H-14]."""

    delta_N_He3_bulk: float      # [atoms] net bulk ³He change
    delta_N_T: float             # [atoms] net tritium inventory change
    N_He3_bred_cum: float        # [atoms] gross DDn→³He bred (diagnostic)
    N_T_prod_cum: float          # [atoms] gross T production (diagnostic)
    f_dt_final: float            # [-] D–T fusion power fraction at horizon


def l4_fuel_inventory_readout(lifetime: object) -> L4FuelInventoryReadout:
    """[H-14] L4 lever card readout — cumulative fuel inventory trend, not Q_eng."""
    return L4FuelInventoryReadout(
        delta_N_He3_bulk=float(lifetime.N_He3[-1] - lifetime.N_He3[0]),
        delta_N_T=float(lifetime.N_T[-1] - lifetime.N_T[0]),
        N_He3_bred_cum=float(lifetime.N_He3_bred_cum[-1]),
        N_T_prod_cum=float(lifetime.N_T_prod_cum[-1]),
        f_dt_final=float(lifetime.f_dt[-1]),
    )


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
        "L4": 0.0,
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


def kpi_strip(
    faithful_traj,
    current_ratio_traj,
    ceiling_ratio_traj,
    baseline: dict[str, float],
    *,
    eta_recover: float,
    ti_te_current: float,
    eta_circuit: float = 0.0,
) -> KpiStrip:
    """Build the §5.1 three-column Q_eng comparison strip.

    Faithful: floor ratio, locked η_recover, η_circuit = 0. Exploration: current levers.
    Helion-target: ceiling ratio + η_recover ceiling + η_circuit ceiling. All three use the
    SAME [H-15] seam and the SAME fixed, locked E_cap (HelionTwoModeSpec.md §5.1, §6).
    """
    def _column(traj, *, eta_r: float, eta_c: float, label: str, assumption: str) -> KpiColumn:
        budget = cycle_budget_at_levers(
            traj, baseline, eta_recover=eta_r, eta_circuit=eta_c,
        )
        readout = build_two_axis_readout(budget)
        return KpiColumn(
            label=label,
            q_eng=readout.Q_eng,
            q_sci=readout.Q_sci,
            fusion_recovery_delta_q=readout.fusion_recovery_delta_q,
            assumption=assumption,
        )

    return KpiStrip(
        faithful=_column(
            faithful_traj,
            eta_r=ETA_RECOVER_DEFAULT,
            eta_c=0.0,
            label="Faithful (0D anchor)",
            assumption=(
                f"η_recover = {ETA_RECOVER_DEFAULT:.2f} (locked), "
                f"T_i/T_e = {TI_TE_RATIO_FLOOR:.1f} (equipartition collapse), "
                "η_circuit = 0.0 (Faithful lock)"
            ),
        ),
        exploration=_column(
            current_ratio_traj,
            eta_r=eta_recover,
            eta_c=eta_circuit,
            label="Exploration (current)",
            assumption=(
                f"IF η_recover = {eta_recover:.2f}, η_circuit = {eta_circuit:.2f}, "
                f"and T_i/T_e = {ti_te_current:.1f}"
            ),
        ),
        target=_column(
            ceiling_ratio_traj,
            eta_r=ETA_RECOVER_CEILING,
            eta_c=float(cfg.ETA_CIRCUIT_MAX),
            label="Helion-target (all levers at ceilings)",
            assumption=(
                f"IF η_recover = {ETA_RECOVER_CEILING:.2f}, "
                f"η_circuit = {cfg.ETA_CIRCUIT_MAX:.2f}, and "
                f"T_i/T_e = {TI_TE_RATIO_CEILING:.1f}"
            ),
        ),
    )
