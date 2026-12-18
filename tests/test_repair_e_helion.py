"""Phase E Helion production-path AppTests (Decision 8 / Lackner exhibit).

Sibling to any Tokamak/MSR `tests/test_repair_e.py` — Helion-only, no clobber.

Covers:
  * Faithful Q_eng invariant when η_circuit slider moves
  * Lever cards: η_circuit not double-counted into L1/L3; separate circuit contribution
  * Lever persistence across family switch (Helion→PWR→Helion keeps T_i/T_e)
  * Exhibit structure present
  * No cadence/recovery approach / system-power / R7 leakage on rendered page
"""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

import config as cfg
import ui.helion_lever_cards as lc
from physics.helion.params import SinglePulseParams
from sim_runner import nominal_single_pulse_params, run_mode_a
from solvers.helion_modes import EXPERIMENTAL, POLARIS, effective_constants
from ui.helion_sections import compute_polaris_snapshot


# ---------------------------------------------------------------------------
# Pure Decision 8 invariants (no Streamlit)
# ---------------------------------------------------------------------------

def test_e4_faithful_q_eng_invariant_when_eta_circuit_arg_moves() -> None:
    """Faithful snapshot pins η_circuit=0 — argument must not move Q_eng."""
    params = nominal_single_pulse_params()
    q0 = compute_polaris_snapshot(params, eta_circuit=0.0).diag.Q_eng
    q1 = compute_polaris_snapshot(params, eta_circuit=0.90).diag.Q_eng
    assert q0 == q1, (
        f"Faithful Q_eng moved with eta_circuit arg: {q0:.6f} → {q1:.6f} (Decision 8)"
    )


def test_e4_lever_contributions_isolate_eta_circuit() -> None:
    """L1/L3 must not absorb η_circuit; circuit is its own marginal."""
    base = SinglePulseParams(n_points=60)
    baseline = effective_constants(POLARIS)

    def traj(ratio: float):
        return run_mode_a(
            base,
            profile=EXPERIMENTAL,
            constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": ratio},
        )

    faithful = traj(lc.TI_TE_RATIO_FLOOR)
    current = traj(8.0)
    eta_r, eta_c = 0.95, 0.90
    by_id = {
        c.lever_id: c.delta_q_eng
        for c in lc.lever_contributions(
            faithful, current, baseline, eta_recover=eta_r, eta_circuit=eta_c,
        )
    }
    assert lc.ETA_CIRCUIT_LEVER_ID in by_id, "η_circuit must be a separate contribution"
    # Isolated L1 is η_recover-only — tiny vs circuit on this trajectory.
    assert abs(by_id["L1"]) < 0.05, (
        f"L1 appears to include circuit gain: {by_id['L1']:+.4f}"
    )
    assert abs(by_id["L3"]) < 0.05, (
        f"L3 appears to include circuit gain: {by_id['L3']:+.4f}"
    )
    assert by_id[lc.ETA_CIRCUIT_LEVER_ID] > 0.5, (
        f"separate η_circuit contribution too small: "
        f"{by_id[lc.ETA_CIRCUIT_LEVER_ID]:+.4f}"
    )
    # No double-count: L1 + circuit ≈ combined η_recover+circuit swing on faithful traj.
    from ui.helion_recovery_sweep import q_eng_at_recovery

    base_q = q_eng_at_recovery(
        faithful, eta_recover=lc.ETA_RECOVER_DEFAULT, baseline=baseline, eta_circuit=0.0,
    )
    both_q = q_eng_at_recovery(
        faithful, eta_recover=eta_r, baseline=baseline, eta_circuit=eta_c,
    )
    assert by_id["L1"] + by_id[lc.ETA_CIRCUIT_LEVER_ID] == pytest.approx(
        both_q - base_q, rel=1e-9, abs=1e-12,
    )


def test_e4_l1_dominates_plasma_levers_in_live_contributions() -> None:
    """Among L1–L3 (live lever set), L1 remains the dominant plasma-side mover (§3.3).

    Uses the live ``lever_contributions`` helper (the dead ``lever_sensitivities`` table was
    deleted in Phase F): L1 > L3, L2 (f_rep) never enters per-pulse Q_eng, η_circuit is separate.
    """
    base = SinglePulseParams(n_points=60)
    baseline = effective_constants(POLARIS)

    def traj(ratio: float):
        return run_mode_a(
            base, profile=EXPERIMENTAL, constant_overrides=baseline,
            lever_overrides={"ti_te_ratio": ratio},
        )

    contribs = lc.lever_contributions(
        traj(lc.TI_TE_RATIO_FLOOR), traj(lc.TI_TE_RATIO_CEILING), baseline,
        eta_recover=0.95, eta_circuit=0.90,
    )
    by_id = {c.lever_id: abs(c.delta_q_eng) for c in contribs}
    assert by_id["L1"] > by_id["L3"] > 0.0
    assert by_id["L2"] == 0.0
    assert lc.ETA_CIRCUIT_LEVER_ID in by_id


# ---------------------------------------------------------------------------
# AppTest production path
# ---------------------------------------------------------------------------

def _helion_exhibit_script() -> None:
    import ui.helion_panel as hp

    hp.render_helion_panel(include_sidebar=True)


def _all_text(at) -> str:
    chunks: list[str] = []
    for getter in ("markdown", "caption", "info", "warning", "header", "subheader", "metric"):
        for el in getattr(at, getter, []):
            for attr in ("value", "body", "label"):
                chunks.append(str(getattr(el, attr, "")))
    return "\n".join(chunks)


@pytest.fixture(scope="module")
def helion_page():
    at = AppTest.from_function(_helion_exhibit_script)
    at.run(timeout=300)
    return at


def test_e5_exhibit_structure_on_production_path(helion_page) -> None:
    assert not helion_page.exception, [str(e) for e in helion_page.exception]
    text = _all_text(helion_page)
    for phrase in (
        "Can the public numbers close the energy balance?",
        "One pulse energy ledger",
        "Lackner-faithful versus Helion-favorable",
        "Contested levers that move the answer",
        "What would have to be true?",
        "What public data cannot settle",
        "Calibrated anchor",
    ):
        assert phrase in text, f"missing exhibit text: {phrase}"


def test_e5_no_dead_panel_or_r7_leakage_on_page(helion_page) -> None:
    import re

    low = _all_text(helion_page).lower()
    for phrase in (
        "recovery approach",
        "net power vs repetition rate",
        "repeat-this-pulse",
        "r7a",
        "r7b",
        "r7c",
    ):
        assert phrase not in low, f"forbidden on page: {phrase!r}"
    # Word-boundary: avoid matching "mode cannot" in opposing-view copy.
    assert re.search(r"\bmode c\b", low) is None, "Mode C leakage on rendered page"


def test_e5_faithful_q_eng_invariant_when_circuit_slider_moves() -> None:
    """AppTest: move η_circuit slider; Faithful Q_eng metric must not change."""

    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        hp._init_session_state()
        # Start at Faithful lock.
        st.session_state["helion_lever_eta_circuit"] = 0
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]

    def _faithful_q(at_page) -> float | None:
        for m in at_page.metric:
            if "Q eng (recovered" in str(m.label):
                return float(str(m.value))
        return None

    q_before = _faithful_q(at)
    assert q_before is not None, "Faithful Q eng metric missing"

    # Move circuit slider into the demonstrated band (percent widget storage).
    slider = next(
        (s for s in at.sidebar.slider if "η_circuit" in str(s.label) or "circuit" in str(s.label).lower()),
        None,
    )
    assert slider is not None, "η_circuit slider missing from sidebar"
    slider.set_value(90)  # 90%
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    q_after = _faithful_q(at)
    assert q_after is not None
    assert q_after == pytest.approx(q_before, rel=0, abs=1e-9), (
        f"Faithful Q_eng moved with η_circuit slider: {q_before} → {q_after}"
    )


def test_e5_lever_persistence_across_family_switch() -> None:
    """Helion → leave → Helion keeps T_i/T_e via helion_persisted_levers.

    Exercises the same persist-on-leave / restore-on-entry helpers that
    ``route_active_reactor`` calls, without mounting the full PWR dashboard
    (Tokamak/MSR worker owns that surface).
    """

    def _script() -> None:
        import streamlit as st

        import config as cfg
        from ui.helion_panel import _init_session_state
        from ui.helion_sections import persist_helion_levers, restore_helion_levers

        _init_session_state()
        # Non-default contested ratio while "on Helion".
        st.session_state["helion_lever_ti_te"] = 7.5
        st.session_state["helion_lever_eta_recover"] = int(
            round(float(cfg.ETA_RECOVER_DEFAULT) * 100.0)
        )
        st.session_state["helion_lever_eta_circuit"] = 0
        st.session_state["helion_lever_f_rep"] = float(cfg.F_REP_DEFAULT_HZ)

        # Leave Helion: persist into non-widget keys, then drop widget keys
        # (simulates Streamlit discarding unmounted family widgets).
        persist_helion_levers()
        for key in (
            "helion_lever_ti_te",
            "helion_lever_eta_recover",
            "helion_lever_eta_circuit",
            "helion_lever_f_rep",
        ):
            del st.session_state[key]

        # Re-enter Helion: restore into widget keys before sidebar mounts.
        restore_helion_levers()
        st.write(f"ti_te={st.session_state['helion_lever_ti_te']}")

    at = AppTest.from_function(_script)
    at.run(timeout=120)
    assert not at.exception, [str(e) for e in at.exception]
    assert float(at.session_state["helion_lever_ti_te"]) == pytest.approx(7.5)
    persisted = at.session_state["helion_persisted_levers"]
    assert isinstance(persisted, dict)
    assert float(persisted["ti_te"]) == pytest.approx(7.5)


def test_e5_seeded_ti_te_survives_first_sidebar_mount() -> None:
    """Pre-seeded T_i/T_e must not be overwritten by first-visit ceiling init.

    Persistence is leave/enter only — same-family mount must not write
    ``helion_persisted_levers`` (that path was the η_circuit 90%→0% bug).
    """

    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp

        st.session_state["helion_lever_ti_te"] = 8.0
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=300)
    assert not at.exception, [str(e) for e in at.exception]
    assert float(at.session_state["helion_lever_ti_te"]) == pytest.approx(8.0)
    # Must NOT restore-overwrite on same-family rerun: persist bag stays absent.
    assert "helion_persisted_levers" not in at.session_state
