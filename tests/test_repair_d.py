"""Phase D — failing-first tests for Scenario truth, excess unification, ledger, decay heat & provenance.

Tests real production paths and rendered AppTest outputs per RRepair.md Phase D (D1–D4)
and Appendix A (Samarium provenance).
"""

from __future__ import annotations

import pathlib
import re

import numpy as np
import pytest
from scipy.integrate import solve_ivp

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from cache.scenarios import get_cached_scenario, scenario_run_meta
from conftest import make_app_test
from models.pwr import kinetics, samarium, xenon
from physics.thermal_hydraulics import decay_heat_fraction
from scenarios.library import SCENARIOS
from solvers.short_scale import (
    _RHO_EXCESS_DK_K,
    build_steady_state,
    ode_steady_snapshot,
    snapshot_from_ode_result,
)
from ui.msr_dashboard import _reactivity_figure, _run_msr_transient
from ui.reactor_selector import REACTOR_PWR


def _page_text(at) -> str:
    parts = [
        *(getattr(m, "value", "") or "" for m in at.markdown),
        *(getattr(w, "value", "") or "" for w in at.warning),
        *(getattr(i, "value", "") or "" for i in at.info),
        *(getattr(e, "value", "") or "" for e in at.error),
        *(getattr(s, "value", "") or "" for s in at.success),
        *(getattr(c, "value", "") or "" for c in at.caption),
    ]
    return " ".join(parts)


def _open_pwr():
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    return at


# ── D.2: Single excess-reactivity calibration (no +15,200 vs +16,496.9 split) ─


def test_d2_single_excess_calibration_snapshot_matches_scenario() -> None:
    """Snapshot (force_critical=False) and scenario (force_critical=True) share one excess."""
    snap = ode_steady_snapshot(
        1.0, B_ppm=float(cfg.B_BOC), rod_fraction=0.0, force_critical=False
    )
    _, rho_bias_fc = build_steady_state(
        1.0, B_ppm=float(cfg.B_BOC), force_critical=True
    )
    _, rho_bias_phys = build_steady_state(
        1.0, B_ppm=float(cfg.B_BOC), force_critical=False
    )
    excess_pcm = _RHO_EXCESS_DK_K * 1e5

    assert snap.comps_pcm()["bias"] == pytest.approx(excess_pcm, abs=0.1)
    assert snap.rho_net_pcm == pytest.approx(0.0, abs=0.1)
    assert rho_bias_fc == pytest.approx(0.0, abs=1e-9)
    assert rho_bias_phys == pytest.approx(0.0, abs=1e-9)
    assert cfg.RHO_EXCESS_BOC_PCM == pytest.approx(excess_pcm, abs=0.1)
    assert cfg.PWR_DEFAULT_BORON_PPM == int(round(cfg.B_BOC))


# ── D.3: Reactivity ledger includes Void and sums to Net ─────────────────────


@pytest.mark.parametrize("sc_key", list(SCENARIOS.keys()))
def test_d3_ledger_bars_include_void_and_sum_to_net(sc_key: str) -> None:
    """Production ledger helper must include Void and sum to Net within 1 pcm for all 5 scenarios."""
    from ui.transient import build_pwr_reactivity_ledger_items

    sc = SCENARIOS[sc_key]
    entry = get_cached_scenario(sc_key, {})
    meta = scenario_run_meta(entry, sc)
    comps_dk = snapshot_from_ode_result(
        entry.sol,
        rho_bias=meta["rho_bias"],
        B_ppm=meta["B_ppm"],
        rho_ext_func=meta["rho_ext_func"],
        boron_func=meta.get("boron_func"),
        t_idx=-1,
    )
    comps_pcm = {k: float(v) * 1e5 for k, v in comps_dk.items()}

    labels, keys, values = build_pwr_reactivity_ledger_items(comps_pcm)
    assert "void" in keys, "Reactivity ledger omits 'void' key"
    assert any("void" in lbl.lower() for lbl in labels), "Reactivity ledger omits Void label"
    assert abs(sum(values) - comps_pcm["total"]) < 1.0, (
        f"{sc_key}: ledger sum {sum(values):+.2f} != Net {comps_pcm['total']:+.2f} pcm"
    )
    if sc_key in ("lofa", "sbo"):
        void_idx = keys.index("void")
        assert values[void_idx] < -100.0, f"{sc_key}: expected strong negative void reactivity"


# ── D.4: Scenario KPIs / coefficients / rods / axial use scenario state only ──


def test_d4_scenario_end_state_controls_ignore_sidebar() -> None:
    """Scenario end-state helper uses scenario boron, rods, flow, and total heat — never sidebar."""
    from ui.transient import scenario_end_state_controls

    # SCRAM: rods at -8000 pcm (~67.4% inserted), decay heat ~71 MWth, B=1200 ppm, flow=100%
    sc_scram = SCENARIOS["scram"]
    e_scram = get_cached_scenario("scram", {})
    m_scram = scenario_run_meta(e_scram, sc_scram)
    c_scram = {
        k: float(v) * 1e5
        for k, v in snapshot_from_ode_result(
            e_scram.sol,
            rho_bias=m_scram["rho_bias"],
            B_ppm=m_scram["B_ppm"],
            rho_ext_func=m_scram["rho_ext_func"],
            boron_func=m_scram.get("boron_func"),
            t_idx=-1,
        ).items()
    }
    st_scram = scenario_end_state_controls(e_scram.sol, m_scram, c_scram)
    assert st_scram["boron_ppm"] == pytest.approx(1200.0, abs=0.5)
    assert st_scram["rod_worth_pcm"] == pytest.approx(-8000.0, abs=5.0)
    assert 60.0 < st_scram["rod_insertion_pct"] < 75.0
    assert st_scram["decay_heat_W"] > 50e6
    assert st_scram["total_heat_W"] >= st_scram["decay_heat_W"]
    assert st_scram["fission_power_frac"] >= 0.0

    # Boron dilution: B drops to ~1170.5 ppm
    sc_bd = SCENARIOS["boron_dilution"]
    e_bd = get_cached_scenario("boron_dilution", {})
    m_bd = scenario_run_meta(e_bd, sc_bd)
    c_bd = {
        k: float(v) * 1e5
        for k, v in snapshot_from_ode_result(
            e_bd.sol,
            rho_bias=m_bd["rho_bias"],
            B_ppm=m_bd["B_ppm"],
            rho_ext_func=m_bd["rho_ext_func"],
            boron_func=m_bd.get("boron_func"),
            t_idx=-1,
        ).items()
    }
    st_bd = scenario_end_state_controls(e_bd.sol, m_bd, c_bd)
    assert st_bd["boron_ppm"] < 1180.0
    assert st_bd["rod_worth_pcm"] == pytest.approx(0.0, abs=0.5)

    # Rod ejection: positive +550 pcm
    sc_rea = SCENARIOS["rod_ejection"]
    e_rea = get_cached_scenario("rod_ejection", {})
    m_rea = scenario_run_meta(e_rea, sc_rea)
    c_rea = {
        k: float(v) * 1e5
        for k, v in snapshot_from_ode_result(
            e_rea.sol,
            rho_bias=m_rea["rho_bias"],
            B_ppm=m_rea["B_ppm"],
            rho_ext_func=m_rea["rho_ext_func"],
            boron_func=m_rea.get("boron_func"),
            t_idx=-1,
        ).items()
    }
    st_rea = scenario_end_state_controls(e_rea.sol, m_rea, c_rea)
    assert st_rea["rod_worth_pcm"] == pytest.approx(550.0, abs=1.0)
    assert "ejection" in st_rea["rod_desc"].lower() or "+550" in st_rea["rod_desc"]

    # SBO: flow=5%, decay heat ~38.9 MWth, fission floored >= 0
    sc_sbo = SCENARIOS["sbo"]
    e_sbo = get_cached_scenario("sbo", {})
    m_sbo = scenario_run_meta(e_sbo, sc_sbo)
    c_sbo = {
        k: float(v) * 1e5
        for k, v in snapshot_from_ode_result(
            e_sbo.sol,
            rho_bias=m_sbo["rho_bias"],
            B_ppm=m_sbo["B_ppm"],
            rho_ext_func=m_sbo["rho_ext_func"],
            boron_func=m_sbo.get("boron_func"),
            t_idx=-1,
        ).items()
    }
    st_sbo = scenario_end_state_controls(e_sbo.sol, m_sbo, c_sbo)
    assert st_sbo["flow_frac"] == pytest.approx(0.05, abs=0.005)
    assert st_sbo["decay_heat_W"] > 30e6
    assert st_sbo["fission_power_frac"] >= 0.0
    assert st_sbo["total_heat_W"] >= st_sbo["decay_heat_W"]


# ── D.5: Consistent fission-power floor (Radau undershoot) ───────────────────


def test_d5_fission_power_floor_eliminates_negative_undershoot() -> None:
    """Stored/displayed fission power is floored consistently at 0 (no negative Radau undershoot)."""
    from solvers.short_scale import floored_fission_power_fraction

    entry = get_cached_scenario("sbo", {})
    n_floored = floored_fission_power_fraction(entry.sol)
    assert float(np.min(n_floored)) >= 0.0
    assert float(n_floored[0]) == pytest.approx(1.0, abs=1e-6)


# ── D.1 + D.3 + D.4 + D.5: Rendered AppTest for all five scenarios ──────────


def _card_block(markdown_items, label_substr: str) -> str:
    """Extract the individual KPI card HTML block containing label_substr."""
    for m in markdown_items:
        val = getattr(m, "value", "") or ""
        if '<div class="kl-card ' not in val or label_substr not in val:
            continue
        chunks = val.split('<div class="kl-card ')
        for chunk in chunks[1:]:
            if label_substr in chunk:
                return '<div class="kl-card ' + chunk
    return ""


@pytest.mark.parametrize("sc_key", list(SCENARIOS.keys()))
def test_d1_apptest_scenario_discloses_preset_ic_duration_and_keeps_sliders(sc_key: str) -> None:
    """Clicking each scenario discloses fixed HFP preset/IC/duration and leaves sliders unchanged."""
    at = _open_pwr()
    # Move sliders away from HFP defaults first to prove sliders stay untouched
    at.slider(key="power_pct").set_value(75).run()
    at.slider(key="pwr_boron_ppm").set_value(850).run()
    at.slider(key="rod_insertion_pct").set_value(20).run()
    at.slider(key="coolant_flow_pct").set_value(85).run()
    # Move η away from default so scenario electrical must ignore it (slider is %)
    at.slider(key="pwr_eta_thermal").set_value(50).run()

    at.button(key=f"btn_scenario_{sc_key}").click().run()
    assert not at.exception

    # Sidebar sliders must be completely unchanged
    assert at.slider(key="power_pct").value == 75
    assert at.slider(key="pwr_boron_ppm").value == 850
    assert at.slider(key="rod_insertion_pct").value == 20
    assert at.slider(key="coolant_flow_pct").value == 85
    assert at.slider(key="pwr_eta_thermal").value == 50

    txt = _page_text(at)
    assert "Traceback" not in txt
    # Fixed preset & exact initial conditions disclosed on screen
    assert "1200 ppm" in txt
    assert "3400" in txt or "100%" in txt
    assert "sliders are unchanged" in txt.lower() or "sidebar sliders" in txt.lower()
    # Real preset keys must appear (or their disclosed values), not silent 0/100 aliases
    assert "rod_worth_pcm" in txt or "+0 pcm" in txt or "withdrawn" in txt.lower()
    # Chosen duration disclosed
    dur_s = int(round(SCENARIOS[sc_key].duration_s))
    assert f"{dur_s}" in txt
    assert "chosen" in txt.lower() and "duration" in txt.lower()
    # Excess reactivity disclosure — no competing 15,200 pcm story
    assert "15,200" not in txt and "15200" not in txt

    # Electrical is N/A — decay heat must not become turbine output; η unused
    elec_html = _card_block(at.markdown, "Electrical power")
    assert elec_html, f"{sc_key}: Electrical power card missing"
    assert "N/A" in elec_html
    assert "turbine/load state not modelled" in (elec_html + " " + txt).lower()
    # Total thermal MW remains visible on the electrical card description
    assert "MWth" in elec_html or "MWth" in txt
    # Must not invent η=50% of 3400 MWth as turbine MWe
    assert "1700" not in elec_html


def test_d1_preset_disclosure_reads_real_keys_not_aliases() -> None:
    """Disclosure must use rod_worth_pcm / flow_pct — non-default values prove no 0/100 alias fallback."""
    from dataclasses import replace

    from ui.transient import scenario_preset_disclosure_markdown

    base = SCENARIOS["scram"]
    non_default = replace(
        base,
        presets={
            "power_pct": 80.0,
            "boron_ppm": 1100.0,
            "rod_worth_pcm": -2500.0,
            "flow_pct": 55.0,
        },
    )
    meta = {
        "B_ppm": 1100.0,
        "mdot_start": float(cfg.MDOT_RATED) * 0.55,
        "rho_bias": 0.0,
    }
    md = scenario_preset_disclosure_markdown(non_default, meta)
    assert "rod_worth_pcm" in md
    assert "-2500 pcm" in md
    assert "55%" in md
    assert "80%" in md
    assert "1100" in md
    # Wrong aliases must not be the source of disclosed values
    src = pathlib.Path(__file__).resolve().parent.parent.joinpath("ui/transient.py").read_text(
        encoding="utf-8"
    )
    fn_start = src.index("def scenario_preset_disclosure_markdown")
    fn_end = src.index("\ndef scenario_end_state_controls", fn_start)
    body = src[fn_start:fn_end]
    assert 'presets.get("rod_worth_pcm"' in body
    assert 'presets.get("flow_pct"' in body
    assert 'presets.get("rod_insertion_pct"' not in body
    assert 'presets.get("coolant_flow_pct"' not in body


def test_d1_apptest_msr_shows_120s_time_base() -> None:
    """MSR dashboard must visibly disclose the 0–120 s short-scale window."""
    from ui.reactor_selector import REACTOR_MSR

    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    at.run()
    assert not at.exception
    txt = _page_text(at)
    assert "Traceback" not in txt
    assert "120 s" in txt or "0–120 s" in txt or "0-120 s" in txt


# ── D.6 & D.7: Decay heat labels, unused constants, citations & Sm provenance ─


def test_d6_decay_heat_labels_constants_and_citations() -> None:
    """Decay heat has corrected slow/fast labels, config-sourced constants, no fake +20% or ANS-5.1-2014."""
    root = pathlib.Path(__file__).resolve().parent.parent

    # 1. Reversed fast/slow labels fixed in physics/thermal_hydraulics.py
    th_src = (root / "physics" / "thermal_hydraulics.py").read_text(encoding="utf-8")
    assert "fast (α=0.2)" not in th_src
    assert "slow (α=0.6)" not in th_src
    assert "slow (α=0.2)" in th_src
    assert "fast (α=0.6)" in th_src
    # 2. Uses DECAY_HEAT_T_MIN_S and DECAY_HEAT_T_OP_DEFAULT_S from config.py
    assert hasattr(cfg, "DECAY_HEAT_T_OP_DEFAULT_S")
    assert "DECAY_HEAT_T_MIN_S" in th_src
    assert "DECAY_HEAT_T_OP_DEFAULT_S" in th_src
    # 3. Unused DECAY_HEAT_UNCERTAINTY_FACTOR removed & false +20% claim removed
    assert not hasattr(cfg, "DECAY_HEAT_UNCERTAINTY_FACTOR")
    docs_src = (root / "ui" / "physics_docs.py").read_text(encoding="utf-8")
    assert "+20% uncertainty band applied" not in docs_src
    # 4. Unsupported ANS-5.1-2014 provenance removed from runtime modules
    for rel in (
        "physics/thermal_hydraulics.py",
        "config.py",
        "models/pwr/thermal.py",
        "scenarios/library.py",
        "ui/physics_docs.py",
    ):
        src = (root / rel).read_text(encoding="utf-8")
        assert "ANS-5.1-2014" not in src, f"Unsupported ANS-5.1-2014 provenance remains in {rel}"
    # 5. Stale SBO "~7 % → ~1.5 %" text fixed
    sc_src = (root / "scenarios" / "library.py").read_text(encoding="utf-8")
    assert "~7 % → ~1.5 %" not in sc_src


def test_d7_xenon_and_samarium_provenance_honest() -> None:
    """No unsupported xenon 2500-5000+ or IAEA Sm handbook claims; no duplicate Sm literal."""
    root = pathlib.Path(__file__).resolve().parent.parent
    const_src = (root / "physics" / "constants.py").read_text(encoding="utf-8")
    spec_src = (root / "SPEC.md").read_text(encoding="utf-8")

    assert "2500–5000+" not in const_src and "2500-5000+" not in const_src
    assert "2500–5000" not in spec_src and "2500-5000" not in spec_src
    assert "IAEA poison equilibrium handbook" not in const_src
    # Single Sm literal in physics/constants.py (no duplicate -700.0 literal)
    assert "samarium_eq_poison_pcm_sim: float = -700.0" not in const_src
    # Live model Sm peak (~-937 pcm) reconciled in SPEC.md (not stale ~-1150 pcm claim)
    assert "937" in spec_src


# ── D.8: Model-running xenon test & MSR bias traces over time ────────────────


def test_d8_xenon_model_ode_peak_time_envelope_and_ui_text() -> None:
    """Run actual Xe/I Bateman ODE post-shutdown and verify peak, time, envelope, and UI text."""
    I0 = xenon.iodine_equilibrium(cfg.RATED_FLUX)
    Xe0 = xenon.xenon_equilibrium(cfg.RATED_FLUX)
    sol = solve_ivp(
        lambda t, y: list(xenon.xenon_iodine_bateman(y[0], y[1], 0.0)),
        (0.0, 48.0 * 3600.0),
        [I0, Xe0],
        method=cfg.ODE_METHOD,
        rtol=1e-8,
        atol=1e-10,
        t_eval=np.linspace(0.0, 48.0 * 3600.0, 4801),
    )
    assert sol.success
    rho_pcm = np.array([xenon.xenon_reactivity(float(x)) * 1e5 for x in sol.y[1]])
    idx_peak = int(np.argmin(rho_pcm))
    peak_pcm = float(rho_pcm[idx_peak])
    t_peak_h = float(sol.t[idx_peak]) / 3600.0

    # Exact ODE values: -4754.40 pcm at 8.50 h
    assert peak_pcm == pytest.approx(-4754.40, abs=1.5)
    assert t_peak_h == pytest.approx(8.50, abs=0.15)
    assert float(cfg.XENON_PEAK_POISON_PCM) >= abs(peak_pcm)

    # Verify UI text describes 5000 pcm honestly as project envelope covering -4754 pcm
    root = pathlib.Path(__file__).resolve().parent.parent
    tr_src = (root / "ui" / "transient.py").read_text(encoding="utf-8")
    assert "project envelope" in tr_src.lower()
    assert "2500–5000" not in tr_src and "2500-5000" not in tr_src


@pytest.mark.parametrize("control_pcm", [0.0, 100.0])
def test_d8_msr_reactivity_figure_bias_traces_reconcile_over_all_time(control_pcm: float) -> None:
    """MSR _reactivity_figure plotted traces (including Criticality bias) sum to Net for ALL t."""
    run = _run_msr_transient(
        power_frac=1.0,
        flow_frac=1.0,
        control_pcm=control_pcm,
        fuel_cycle=cfg.MSR_FUEL_CYCLE_ENRICHED_U,
        eps_strip=1.0,
    )
    fig = _reactivity_figure(run.sol.t, {run.fuel_cycle: run}, net_only=False)
    traces_by_name = {getattr(tr, "name", ""): np.asarray(tr.y, dtype=float) for tr in fig.data}

    required = (
        "Control rod",
        "Fuel salt (fast feedback)",
        "Graphite (slower feedback)",
        "Xenon poison",
        "Calibrated criticality plug",
        "Net",
    )
    for name in required:
        assert name in traces_by_name, f"Missing trace '{name}' in MSR reactivity figure"
        assert len(traces_by_name[name]) == len(run.sol.t)

    component_sum = sum(traces_by_name[name] for name in required[:-1])
    net_trace = traces_by_name["Net"]
    max_gap = float(np.max(np.abs(component_sum - net_trace)))
    assert max_gap < 1.0, f"MSR plotted traces deviate from Net by {max_gap:.3f} pcm over time"

    # Non-zero step must actually move the plotted traces over time (not flat!)
    if abs(control_pcm) > 1.0:
        assert float(np.max(np.abs(traces_by_name["Control rod"]))) == pytest.approx(
            abs(control_pcm), abs=1.0
        )
        assert float(np.ptp(traces_by_name["Fuel salt (fast feedback)"])) > 10.0
