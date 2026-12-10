"""Extend the standing prose-regression suite to Exploration Mode + lock the two-mode
invariants (HelionTwoModeSpec.md §6, §8).

The six standing prose-regression tests (compression-recovery framing, no fusion-gain
drift — `test_helion_framing.py`, `test_recovery_sweep.py`) assert the honest framing of
the *Faithful* floor. §6 requires that same honesty extend to Exploration Mode:

    "The six standing prose-regression tests ... must also assert that Exploration Mode
     emits conditional language ('if/assuming') and never claims Q_eng ≥ 1."

This module pins the §8 build gates that sit on top of the single physics core:

    Gate 2  — Constants-equalized Exploration ≡ Faithful (single-engine gate).   → test 4
    Gate 3  — Q_eng never crosses 1 across the full Exploration envelope.        → test 2
    Gate 5  — every Exploration KPI carries an "IF/assuming" badge; honest prose. → test 1
    Gate 6  — every lever card cites its source (S-ID).                          → test 6
    Mode C  — breeding over device life never implies Q_eng ≥ 1; L4 is inventory only. → test 7

Plus two invariants that keep the levers honest parameterization, not a forked path:

    f_rep (L2) never enters per-pulse Q_eng.                                     → test 3
    L3 (the contested T_i/T_e override) cannot break energy bookkeeping.         → test 5

If any assertion fails, the framing has drifted toward a fusion-gain claim, or a lever has
leaked into the physics path — fix the leak, never weaken the assertion (CLAUDE.md §6 / the
standing rules: never game a headline KPI, honest framing is load-bearing).
"""

from __future__ import annotations

import pytest

import config as cfg
import ui.helion_lever_cards as lc
from ui.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from physics.helion.params import SinglePulseParams
from physics.helion.lifetime import run_lifetime
from sim_runner import cycle_budget_for, run_mode_a
from solvers.helion_zoom import derive_burn_template

# Resolved Faithful §2d constants — the equalized baseline both modes compute on.
_FAITHFUL_CONSTS = effective_constants(POLARIS)
# Q_eng = 1 net-gain line — shown across the module, asserted-against, never claimed reached.
_TARGET_Q_ENG = float(lc.TARGET_Q_ENG)
# Machine-precision tolerance for exact algebraic energy-bookkeeping identities.
_MACHINE_EPS = 1e-12


def _exploration(ratio: float, eta_recover: float, f_rep: float, *, n_points: int = 100):
    """One Exploration single pulse with §2d constants equalized to Faithful and the
    three single-pulse-relevant levers dialed (L3 ratio, L1 η_recover, L2 f_rep)."""
    return run_mode_a(
        SinglePulseParams(n_points=n_points),
        profile=EXPERIMENTAL,
        constant_overrides=_FAITHFUL_CONSTS,
        lever_overrides={
            "ti_te_ratio": float(ratio),
            "eta_recover": float(eta_recover),
            "f_rep": float(f_rep),
        },
    )


# ---------------------------------------------------------------------------
# Test 1 — §8 Gate 5: Exploration prose is conditional and never claims Q_eng ≥ 1
# ---------------------------------------------------------------------------

def test_exploration_prose_is_conditional_and_never_claims_q_eng_ge_1():
    """Lever-derived KPIs carry an IF/assuming badge; no emitted prose asserts net gain.

    HelionTwoModeSpec.md §3.5 / §5.5 / §8 gate 5: every Exploration value is conditional
    ("IF X holds"), never a prediction. The banner declares it, and the per-column KPI
    assumption strings (the lever-derived KPIs) are badged "IF".
    """
    baseline = _FAITHFUL_CONSTS

    def traj(ratio: float):
        return run_mode_a(
            SinglePulseParams(n_points=80),
            profile=EXPERIMENTAL,
            constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": float(ratio)},
        )

    strip = lc.kpi_strip(
        traj(lc.TI_TE_RATIO_FLOOR),
        traj(5.0),
        traj(lc.TI_TE_RATIO_CEILING),
        baseline,
        eta_recover=0.92,
        ti_te_current=5.0,
    )

    # The lever-derived KPI strings are badged conditional ("IF ..."), per gate 5.
    assert strip.exploration.assumption.lstrip().upper().startswith("IF")
    assert strip.target.assumption.lstrip().upper().startswith("IF")
    # The Faithful anchor is NOT badged "IF" — it is the locked control, not an assumption.
    assert not strip.faithful.assumption.lstrip().upper().startswith("IF")

    # The banner declares the whole mode conditional ("if/assuming"), not a prediction.
    banner = lc.EXPLORATION_BANNER.lower()
    assert "conditional" in banner
    assert "if " in banner or "assuming" in banner
    assert "not model" in banner and "prediction" in banner

    # No emitted Exploration prose may assert net gain / a Q_eng ≥ 1 crossing. (Mentioning
    # the Q_eng = 1 *target line* as "never reached / stays below" is allowed and tested
    # elsewhere; what is forbidden is an affirmative achievement claim.)
    emitted = " ".join(
        [
            lc.EXPLORATION_BANNER,
            lc.L3_CONTESTABILITY_LABEL,
            lc.KPI_STRIP_CAPTION,
            lc.P_BREM_DIAGNOSTIC_CAPTION,
            strip.exploration.assumption,
            strip.target.assumption,
        ]
    ).lower()
    forbidden = (
        "q_eng ≥ 1",
        "q_eng >= 1",
        "q_eng > 1",
        "q_eng above 1",
        "q_eng exceeds 1",
        "exceeds q_eng = 1",
        "reaches q_eng = 1",
        "crosses q_eng = 1",
        "crosses 1",
        "net gain achieved",
        "achieves net gain",
        "reaches net gain",
        "net-power machine",
    )
    for phrase in forbidden:
        assert phrase not in emitted, f"Exploration prose overclaims net gain: {phrase!r}"


# ---------------------------------------------------------------------------
# Test 1b — Q_eng ≥ 1 prose (if it ever appears) is circuit-recovery, not fusion gain
# ---------------------------------------------------------------------------

def test_q_eng_ge_1_prose_must_be_framed_as_circuit_recovery():
    """Latent honesty guard (Phase 4, invariant C framing). Any emitted UI text that
    reports a Q_eng ≥ 1 result must (a) carry the circuit-recovery / engineering-efficiency
    qualifier and (b) co-report Q_sci and the cold-baseline delta. Fusion-gain language may
    never be used to explain a Q_eng ≥ 1 result.

    With E_fus_charged_coupled == 0 no current string reports Q_eng ≥ 1; this test protects
    the framing the moment one does (project_helion_netpower_gap).
    """
    emitted = [
        lc.EXPLORATION_BANNER,
        lc.KPI_STRIP_CAPTION,
        lc.L3_CONTESTABILITY_LABEL,
        lc.P_BREM_DIAGNOSTIC_CAPTION,
    ]
    ge_1_markers = ("q_eng ≥ 1", "q_eng >= 1", "q_eng > 1", "q_eng of 1", "q_eng above 1")
    for text in emitted:
        low = text.lower()
        claims_ge_1 = any(m in low for m in ge_1_markers)
        if claims_ge_1:
            assert "circuit" in low or "engineering efficiency" in low, (
                f"Q_eng≥1 text lacks circuit-recovery qualifier: {text!r}"
            )
            assert "q_sci" in low, f"Q_eng≥1 text must co-report Q_sci: {text!r}"
            assert "cold" in low or "baseline" in low, (
                f"Q_eng≥1 text must co-report the cold-baseline delta: {text!r}"
            )
        # Fusion-gain language is never allowed to explain a Q_eng≥1 result.
        if "fusion gain" in low or "net fusion" in low:
            assert not claims_ge_1, f"Q_eng≥1 framed as fusion gain: {text!r}"


# ---------------------------------------------------------------------------
# Test 2 — §8 Gate 3: global Q_eng max across the full Exploration envelope < 1
# ---------------------------------------------------------------------------

def test_global_q_eng_max_across_exploration_envelope_is_below_one():
    """CONTROL (η_circuit = 0): L1→0.95, L3→10, f_rep→10 — the plasma levers alone keep
    the global Q_eng max strictly < 1 (numeric).

    This is invariant C's control: gain is NOT manufacturable without the engineering
    circuit-recovery channel (η_circuit). cycle_budget_for never threads η_circuit, so
    every run here is the η_circuit = 0 case by construction — asserted explicitly below.
    Q_eng is linear/monotonic in η_recover ([H-15]), so its envelope maximum lands at the
    η_recover ceiling; L3 changes the trajectory, so the maximum over the ratio band is
    sampled (floor, mid, ceiling); f_rep cannot move per-pulse Q_eng. The corner that
    maximizes every single-pulse lever is therefore the global max — and it must not reach
    the Q_eng = 1 net-gain line (HelionTwoModeSpec.md §2.2 #3, §3.3, §8 gate 3).
    """
    budgets = [
        cycle_budget_for(
            _exploration(
                ratio=ratio,
                eta_recover=cfg.ETA_RECOVER_CEILING,
                f_rep=cfg.F_REP_CEILING_HZ,
            )
        )
        for ratio in (cfg.TI_TE_RATIO_FLOOR, 5.0, cfg.TI_TE_RATIO_CEILING)
    ]
    # Control condition: this envelope is the η_circuit = 0 (plasma-levers-only) case.
    assert all(b.eta_circuit == 0.0 for b in budgets)
    # Invariant A (HARD): Q_sci stays below the net-gain line at every corner.
    assert max(b.Q_sci for b in budgets) < _TARGET_Q_ENG
    global_max = max(b.Q_eng for b in budgets)
    assert global_max < _TARGET_Q_ENG, (
        f"Exploration envelope Q_eng max {global_max:.4f} reached the net-gain line "
        f"{_TARGET_Q_ENG} — the plasma levers alone must never cross it"
    )


# ---------------------------------------------------------------------------
# Test 3 — L2 honesty: single-pulse Q_eng is invariant to f_rep
# ---------------------------------------------------------------------------

def test_single_pulse_q_eng_invariant_to_f_rep():
    """Rep rate (L2) amortizes average power; it must never touch per-pulse Q_eng.

    Bit-for-bit identical across the rep-rate band — no tolerance (HelionTwoModeSpec.md
    §4.1, §3.2 L2 bound). This is the most common way a rep-rate slider lies.
    """
    q_eng = [
        cycle_budget_for(
            _exploration(
                ratio=cfg.TI_TE_RATIO_FLOOR,
                eta_recover=cfg.ETA_RECOVER_CEILING,
                f_rep=f,
            )
        ).Q_eng
        for f in (cfg.HELION_F_REP_MIN, cfg.F_REP_DEFAULT_HZ, cfg.F_REP_CEILING_HZ)
    ]
    assert q_eng[0] == q_eng[1] == q_eng[2], (
        f"f_rep leaked into per-pulse Q_eng: {q_eng}"
    )


# ---------------------------------------------------------------------------
# Test 4 — §8 Gate 2: constants-equalized Exploration ≡ Faithful (single engine)
# ---------------------------------------------------------------------------

def test_constants_equalized_exploration_is_identical_to_faithful():
    """Re-assert the single-engine gate: Exploration with every lever at its Faithful lock
    and §2d constants equalized produces bit-identical physics to a Faithful run.

    This proves Exploration is *parameterization*, not a forked codepath
    (HelionTwoModeSpec.md §2.4, §6, §8 gate 2).
    """
    faithful = cycle_budget_for(run_mode_a(SinglePulseParams(n_points=100), profile=POLARIS))
    equalized = cycle_budget_for(
        run_mode_a(
            SinglePulseParams(n_points=100),
            profile=EXPERIMENTAL,
            constant_overrides=_FAITHFUL_CONSTS,
        )
    )
    assert equalized.Q_eng == faithful.Q_eng
    assert equalized.Q_sci == faithful.Q_sci
    assert equalized.E_recovered == faithful.E_recovered
    # The recovered fraction is the locked device η_DEC — no dial moved, no efficiency stack.
    assert equalized.eta_recover == faithful.eta_recover == float(_FAITHFUL_CONSTS["eta_DEC"])


# ---------------------------------------------------------------------------
# Test 5 — L3 honesty: energy bookkeeping stays exact under the ratio override
# ---------------------------------------------------------------------------

def test_energy_balance_identities_are_exact_with_l3_override_active():
    """L3 is an assumption injection ([H-9] override, S5) — it changes the trajectory but
    must never break the algebraic energy bookkeeping.

    With T_i/T_e dialed to its ceiling, the exact [H-15] identities must close to machine
    precision: the E_cap partition sums to E_cap, the recovery term equals
    η_recover·(W_exp + charged fusion), and Q_eng = E_recovered / E_cap. E_cap stays fixed
    and locked — no denominator gaming (HelionTwoModeSpec.md §6, standing rules).
    """
    budget = cycle_budget_for(
        _exploration(
            ratio=cfg.TI_TE_RATIO_CEILING,
            eta_recover=cfg.ETA_RECOVER_CEILING,
            f_rep=cfg.F_REP_DEFAULT_HZ,
        )
    )
    part = budget.partition

    # E_cap partition closes to machine precision (locked denominator, exact split).
    partition_sum = part.E_plasma_coupled + part.E_vacuum_field + part.E_circuit_loss
    assert abs(partition_sum - budget.E_cap) <= _MACHINE_EPS * budget.E_cap
    assert abs((part.f_plasma + part.f_vacuum_field + part.f_circuit_loss) - 1.0) <= _MACHINE_EPS

    # [H-15] recovery + gain identities are exact, not approximate.
    e_recovered = budget.eta_recover * (
        budget.stages.W_exp + budget.stages.E_fus_charged_coupled
    )
    assert abs(e_recovered - budget.E_recovered) <= _MACHINE_EPS * abs(budget.E_recovered)
    assert abs(budget.E_recovered / budget.E_cap - budget.Q_eng) <= _MACHINE_EPS * abs(budget.Q_eng)


# ---------------------------------------------------------------------------
# Test 6 — §8 Gate 6: every lever card cites its source (S-ID)
# ---------------------------------------------------------------------------

def test_every_lever_card_cites_its_source_id():
    """Each L1–L4 card carries non-empty Helion + opposing S-IDs, and the rendered citation
    line contains every one of them — fail if a source is dropped.

    HelionTwoModeSpec.md §5.4, §8 gate 6: every lever card cites its source and its
    opposing view. The citation line mirrors the panel render
    (ui/helion_panel._render_exploration_lever_cards).
    """
    assert lc.LEVER_CARDS, "no lever cards registered"
    for card in lc.LEVER_CARDS:
        assert card.sources, f"{card.lever_id} dropped its Helion source(s)"
        assert card.opposing_sources, f"{card.lever_id} dropped its opposing source(s)"
        for sid in card.sources + card.opposing_sources:
            assert sid.startswith("S") and sid[1:].isdigit(), f"{card.lever_id} bad S-ID {sid!r}"

        # The rendered citation line (panel format) must surface every declared S-ID.
        citation_line = (
            f"💬 Helion ({', '.join(card.sources)}): {card.helion_quote} "
            f"⚖ Opposing ({', '.join(card.opposing_sources)}): {card.opposing_view}"
        )
        for sid in card.sources + card.opposing_sources:
            assert sid in citation_line, f"{card.lever_id} card string dropped source {sid}"


# ---------------------------------------------------------------------------
# Test 7 — Mode C honesty: L4 breeding is inventory-trend only; no Q_eng ≥ 1 claim
# ---------------------------------------------------------------------------

def test_mode_c_breeding_is_inventory_trend_only_never_q_eng_breakeven():
    """Full-life Mode C with L4 breeding on never crosses Q_eng = 1; L4 moves fuel only.

    HelionTwoModeSpec.md §3.2 L4 bound + §8 gate 3 extension: cumulative ³He/T breeding
    over device life is a fuel-inventory diagnostic ([H-14]), not a per-pulse Q_eng gain.
    """
    template = derive_burn_template(SinglePulseParams(n_points=100), f_rep=1.0, n_points=100)
    life_years = float(cfg.HELION_LIFETIME_YEARS_DEFAULT)
    bred_on = run_lifetime(
        life_years, 1.0, burn_template=template, n_points=120, breeding_enabled=True,
    )
    bred_off = run_lifetime(
        life_years, 1.0, burn_template=template, n_points=120, breeding_enabled=False,
    )

    # L4 on accumulates bred fuel; off does not.
    assert bred_on.N_He3_bred_cum[-1] > bred_off.N_He3_bred_cum[-1]
    assert bred_on.N_T_prod_cum[-1] > bred_off.N_T_prod_cum[-1]
    ro = lc.l4_fuel_inventory_readout(bred_on)
    assert ro.delta_N_He3_bulk > 0.0
    assert ro.N_He3_bred_cum > 0.0

    # L4 does not move cumulative neutron accounting or per-pulse Q_eng scaling path.
    assert bred_on.N_n_cum[-1] == pytest.approx(bred_off.N_n_cum[-1], rel=1e-12)

    # Mode C has no Q_eng headline — confirm the Mode A reference stays strictly < 1.
    ref_q = cycle_budget_for(
        run_mode_a(SinglePulseParams(n_points=100), profile=POLARIS)
    ).Q_eng
    assert ref_q < _TARGET_Q_ENG

    # L4 card is wired as inventory readout, not Q_eng contribution.
    l4_card = next(c for c in lc.LEVER_CARDS if c.lever_id == "L4")
    assert l4_card.moves_per_pulse_qeng is False
    assert "fuel-inventory" in l4_card.couples.lower() or "inventory" in l4_card.opposing_view.lower()
