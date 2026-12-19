# tests/test_r5_polish.py — Phase R5 cosmetics / honesty gates.

from __future__ import annotations

import pytest

pytest.importorskip("streamlit.testing.v1")

from conftest import make_app_test
from ui.info_blurbs import HOW_TO_USE_STEPS
from ui.reactor_selector import REACTOR_MSR, REACTOR_PWR
from ui.transient import _time_xaxis
import plotly.graph_objects as go


def test_how_to_use_steps_have_no_lifetime_mode() -> None:
    text = " ".join(HOW_TO_USE_STEPS)
    assert "Lifetime mode" not in text
    assert "Plant year" not in text


def test_time_xaxis_includes_right_endpoint_tick() -> None:
    fig = go.Figure(go.Scatter(x=[0.0, 3600.0], y=[1.0, 1.0]))
    _time_xaxis(fig, [0.0, 3600.0])
    xaxis = fig.layout.xaxis
    assert float(xaxis.range[1]) == pytest.approx(3600.0)
    assert xaxis.tickmode == "linear"
    dtick = float(xaxis.dtick)
    assert abs(3600.0 % dtick) < 1e-9 or abs((3600.0 / dtick) - round(3600.0 / dtick)) < 1e-9


def test_homepage_how_to_drive_replaced_by_models_link() -> None:
    """Phase H: the 'How to drive this' paragraph is gone; one link line to Models & Validation remains."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = "home"
    at.run()
    assert not at.exception
    body = " ".join(getattr(m, "value", "") or "" for m in at.markdown)
    assert "How to drive this" not in body
    links = [b for b in at.button if b.label == "How these models work — and how they've been checked →"]
    assert len(links) == 1


def test_pwr_pressurizer_card_label() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    body = " ".join(getattr(m, "value", "") or "" for m in at.markdown)
    assert "Pressurizer" in body


def test_msr_xenon_card_and_rod_step_unit() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    at.run()
    assert not at.exception
    body = " ".join(getattr(m, "value", "") or "" for m in at.markdown)
    assert "Xenon worth" in body
    # Sidebar label carries pcm.
    labels = " ".join(getattr(s, "label", "") or "" for s in at.slider)
    assert "pcm" in labels.lower() or "Control-rod step [pcm]" in labels


def test_efficiency_sliders_are_percent() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception
    labels = [getattr(s, "label", "") or "" for s in at.slider]
    assert any("efficiency [%]" in lab.lower() or "Efficiency [%]" in lab for lab in labels)
