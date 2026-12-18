"""Phase F (F5 + Phase 8 deferrables) — rendered-path tests for polish items."""

from __future__ import annotations

import math
import re
from types import SimpleNamespace

import numpy as np
import plotly.graph_objects as go
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")

import config as cfg
from conftest import make_app_test
from ui.reactor_selector import REACTOR_HELION, REACTOR_MSR, REACTOR_PWR, REACTOR_TOKAMAK


def _open(reactor: str, **state):
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = reactor
    at.session_state["active_reactor"] = reactor
    at.session_state["scenario_cache"] = {}
    for k, v in state.items():
        at.session_state[k] = v
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


# ── Sliders disclose range / unit / step ─────────────────────────────────────

_SLIDER_SURFACES = [
    (REACTOR_PWR, {"pwr_view_mode": "snapshot"}),
    (REACTOR_PWR, {}),  # Live Plant (default view)
    (REACTOR_MSR, {}),
    (REACTOR_TOKAMAK, {"tok_machine": cfg.TOK_MACHINE_ITER}),
    (REACTOR_TOKAMAK, {"tok_machine": cfg.TOK_MACHINE_COMPARE}),
    (REACTOR_HELION, {}),
]


@pytest.mark.parametrize("reactor,state", _SLIDER_SURFACES)
def test_every_slider_states_range_unit_and_step_matching_its_real_bounds(reactor, state) -> None:
    at = _open(reactor, **state)
    sliders = list(at.slider)
    assert sliders, f"{reactor}: no sliders rendered"
    for s in sliders:
        help_txt = str(s.help or "")
        m = re.search(r"Range ([^\s–]+)–(\S+)(?: \[([^\]]+)\])? · step ([^\s*]+)", help_txt)
        assert m, f"{reactor}/{s.label}: tooltip lacks 'Range a–b · step s': {help_txt!r}"
        lo, hi, unit, step = m.group(1), m.group(2), m.group(3), m.group(4)
        # The disclosed numbers are the slider's actual bounds/step (compared after display scaling).
        assert math.isclose(float(lo), float(s.min), rel_tol=1e-5, abs_tol=1e-9), (s.label, lo, s.min)
        assert math.isclose(float(hi), float(s.max), rel_tol=1e-5, abs_tol=1e-9), (s.label, hi, s.max)
        assert math.isclose(float(step), float(s.step), rel_tol=1e-5, abs_tol=1e-9), (s.label, step, s.step)
        label_unit = re.search(r"\[([^\]]+)\]", str(s.label))
        if label_unit and label_unit.group(1).strip() not in {"—", "-"}:
            assert unit == label_unit.group(1), (s.label, unit)


# ── Full-session reset ───────────────────────────────────────────────────────

def test_full_session_reset_clears_every_family_and_returns_home() -> None:
    at = _open(REACTOR_PWR, pwr_view_mode="snapshot")
    at.slider(key="power_pct").set_value(40).run()
    at.session_state["tok_machine"] = cfg.TOK_MACHINE_SPARC
    at.session_state["helion_lever_eq_mult"] = 0.5
    at.session_state["msr_probe"] = 123
    assert at.session_state["power_pct"] == 40
    at.button(key="nav_reset_session").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    keys = set(at.session_state.filtered_state)
    for gone in ("power_pct", "tok_machine", "helion_lever_eq_mult", "msr_probe"):
        assert gone not in keys, f"{gone} survived the full-session reset"
    from ui.app_sections import VIEW_HOME

    assert at.session_state["app_view"] == VIEW_HOME
    # Back on the homepage with the reset control still reachable.
    assert any(b.key == "home_reset_session" for b in at.button)
    # Re-entering PWR snapshot shows factory defaults again.
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.run()
    assert at.slider(key="power_pct").value == cfg.PWR_DEFAULT_POWER_PCT


def test_reset_is_reachable_from_every_reactor_sidebar() -> None:
    for reactor in (REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK, REACTOR_HELION):
        at = _open(reactor)
        assert any(b.key == "nav_reset_session" for b in at.sidebar.button), reactor


# ── Tokamak limit-bar clipping ───────────────────────────────────────────────

def _bars(f_G: float, f_beta: float, q95: float):
    from ui.tokamak_dashboard import _limit_bars_figure

    return _limit_bars_figure(SimpleNamespace(op=SimpleNamespace(f_G=f_G, f_beta=f_beta, q95=q95)))


def test_tokamak_limit_bar_axis_always_contains_the_tallest_bar_and_its_label() -> None:
    nominal = _bars(0.6, 0.7, 3.5)
    assert tuple(nominal.layout.yaxis.range) == (0, 1.3)  # unchanged when nothing exceeds the frame
    over = _bars(0.9, 2.4, 3.5)  # beta 2.4× the limit used to be clipped at 1.3
    top = float(over.layout.yaxis.range[1])
    assert top >= 2.4 * 1.15, f"tallest bar (2.4) + outside label would be clipped at {top}"


# ── Live Plant: hero frame, event-marker cap, alarm timestamp disclosure ─────

def test_hero_frame_is_fixed_0_100_and_extends_only_when_exceeded() -> None:
    from ui.pwr_live import _hero_y_hi

    assert cfg.LIVE_HERO_POWER_YMAX_PCT == 100.0
    assert _hero_y_hi(0.0) == 100.0 and _hero_y_hi(100.0) == 100.0
    assert _hero_y_hi(100.5) == pytest.approx(100.5 * 1.12)
    assert _hero_y_hi(108.0) > 108.0


def _events(n: int):
    return [
        SimpleNamespace(marker=True, severity="alarm" if i % 2 else "action", t_s=float(i), label=f"E{i}")
        for i in range(n)
    ]


def test_event_marker_cap_is_disclosed_on_the_chart() -> None:
    from ui.pwr_live import _add_live_event_markers

    fig = go.Figure()
    _add_live_event_markers(fig, SimpleNamespace(events=_events(14)), max_markers=10)
    notes = [a.text for a in fig.layout.annotations if "event markers shown" in str(a.text)]
    assert notes == ["Latest 10 of 14 event markers shown — see Event log"]
    quiet = go.Figure()
    _add_live_event_markers(quiet, SimpleNamespace(events=_events(4)), max_markers=10)
    assert not [a for a in quiet.layout.annotations if "event markers shown" in str(a.text)]


def test_live_event_log_discloses_sampled_alarm_timestamps() -> None:
    at = _open(REACTOR_PWR)
    text = " ".join(str(c.value) for c in at.caption)
    assert "first sample where the condition was seen" in text


# ── AUTO overflow-trial guard ────────────────────────────────────────────────

def _auto_rhs(z: np.ndarray):
    from solvers.pwr_live import _pwr_rhs_live_auto

    return _pwr_rhs_live_auto(
        0.0, z, rho_bias=0.0, bias_pct=50.0, load_actual_func=lambda t: 100.0,
        flow_frac_func=lambda t: 1.0, boron_func=lambda t: 1000.0,
        decay_heat_func=lambda t: 0.0, heatsink_frac_func=lambda t: 1.0,
    )


@pytest.mark.parametrize("bad_u", [800.0, 1.0e6, float("inf"), float("nan")])
def test_auto_rhs_rejects_overflow_trials_instead_of_raising(bad_u: float) -> None:
    z = np.zeros(cfg.PWR_STATE_LEN + 2)
    z[cfg.IDX_N] = bad_u
    out = _auto_rhs(z)  # used to raise OverflowError('math range error') at u > ~709
    assert out.shape == z.shape and np.isnan(out).all()


# ── Tooltip focus-stickiness (CSS contract; pixel behaviour verified in the browser QA) ──

def test_info_tooltips_do_not_stay_open_after_a_mouse_click() -> None:
    from ui import info_blurbs, kpi_card

    for mod in (kpi_card, info_blurbs):
        src = open(mod.__file__, encoding="utf-8").read()
        css_lines = [ln for ln in src.splitlines() if "-info-btn" in ln and ":focus" in ln]
        assert css_lines, f"{mod.__name__}: keyboard-focus tooltip rule missing"
        for ln in css_lines:
            # :focus (sticks after click) is forbidden; :focus-visible (keyboard only) is the rule.
            assert re.search(r":focus(?!-visible)", ln) is None, (mod.__name__, ln)


# ── Streamlit "default value + Session State API" warning (seen in the live Helion sidebar) ──

@pytest.mark.parametrize("reactor", [REACTOR_HELION, REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK])
def test_no_streamlit_session_state_api_warning_banner_on_any_family(reactor) -> None:
    at = _open(reactor)
    texts = [str(getattr(w, "value", "")) for w in at.warning]
    texts += [str(getattr(e, "message", "")) for e in at.exception]
    bad = [t for t in texts if "Session State API" in t]
    assert not bad, f"{reactor}: {bad[0][:120]}"


def test_helion_net_energy_bar_legend_fits_inside_the_canvas_by_explicit_geometry() -> None:
    from ui.helion_net_energy_bar import NetEnergyBarData, _build_main_bar_figure

    fig = _build_main_bar_figure(NetEnergyBarData(
        q_eng=0.032, pct_recovered=3.2, pct_deficit=96.8, at_or_above_unity=False,
        sources=(), sinks=(), fusion_recovery_pct=0.0, e_cap_partition_pct=100.0,
    ))
    height, m = int(fig.layout.height), fig.layout.margin
    plot_h = height - int(m.t) - int(m.b)
    leg = fig.layout.legend
    assert leg.orientation == "h" and leg.yanchor == "top" and float(leg.y) < 0.0
    top_below_plot_px = -float(leg.y) * plot_h  # legend top, measured down from the plot-area bottom
    bottom_px = top_below_plot_px + 28           # one legend row
    assert top_below_plot_px >= 40, "legend would overlap the tick labels / axis title"
    assert bottom_px <= int(m.b), f"legend bottom {bottom_px:.0f}px is past the bottom margin {int(m.b)}px (clipped)"


def test_tokamak_compare_page_is_the_compare_page_not_a_single_machine() -> None:
    """Compare-both must render the Compare surface: its own '% of design' sliders and both machines' numbers,
    and its page must differ from the SPARC-only and ITER-only pages (it cannot be a single-machine render)."""
    pages = {}
    for m in (cfg.TOK_MACHINE_SPARC, cfg.TOK_MACHINE_ITER, cfg.TOK_MACHINE_COMPARE):
        at = _open(REACTOR_TOKAMAK, tok_machine=m)
        assert [r.value for r in at.radio if r.key == "tok_machine"] == [m], "session value did not take effect"
        labels = [s.label for s in at.slider]
        body = "\n".join(str(getattr(e, "value", "")) for e in list(at.markdown) + list(at.metric))
        pages[m] = (labels, body)
    cmp_labels, cmp_body = pages[cfg.TOK_MACHINE_COMPARE]
    assert any("% of design" in l for l in cmp_labels), cmp_labels
    for single in (cfg.TOK_MACHINE_SPARC, cfg.TOK_MACHINE_ITER):
        s_labels, s_body = pages[single]
        assert not any("% of design" in l for l in s_labels), (single, s_labels)
        assert cmp_body != s_body, f"Compare page is byte-identical to the {single}-only page"
    assert "ITER" in cmp_body and "SPARC" in cmp_body


def test_net_reactivity_card_prints_the_exact_497_5_pcm_trip_not_498() -> None:
    from ui import kpi_card as kc

    html = kc._build_card_html(kc.make_reactivity_card(0.0))
    assert "497.5" in html and ">498<" not in html and "498 pcm" not in html
    assert kc.reactivity_status_from_rho_pcm(497.5) is kc.StatusLevel.WARNING  # inclusive WARNING at the trip
    assert kc.reactivity_status_from_rho_pcm(200.0) is kc.StatusLevel.NORMAL
    assert kc.reactivity_status_from_rho_pcm(-1000.0) is kc.StatusLevel.SHUTDOWN
