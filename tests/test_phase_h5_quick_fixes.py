"""Phase H.5 — display-layer quick fixes (Helion Mode 2 first display, homepage card click area).

AppTest reads server-side widget values, which were never wrong. What it CAN check is the
slider message the server sends: when ``set_value`` is False the browser ignores ``value``
and draws ``default`` (the range minimum for these sliders). Browser rendering itself is
not verified here.
"""

from __future__ import annotations

import pytest

pytest.importorskip("streamlit.testing.v1")

import config as cfg
from conftest import make_app_test
from sim_runner import nominal_single_pulse_params
from ui.helion_pulse_lab import (
    KEY_CONF,
    KEY_E_CAP,
    KEY_EQ,
    MODE_GAP,
    _q_eng_at_multipliers,
    default_mode2_settings,
)
from ui.homepage import _HOMEPAGE_CSS

_FAITHFUL_Q_ENG = 0.032081840204512276
_COMBINED_CEILING = 0.9331149315944139
_SEEDED_SLIDERS = (KEY_EQ, KEY_CONF, KEY_E_CAP)


def _open_mode2_via_mode1():
    """The real route: Home -> FRC card (lands in Mode 1) -> switch to Mode 2."""
    at = make_app_test(default_timeout=400)
    at.run()
    at.button(key="home_open_Helion").click().run()
    mode = next(r for r in at.radio if r.key == "helion_lab_mode")
    assert mode.value != MODE_GAP
    mode.set_value(MODE_GAP).run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def test_h5_mode2_first_open_sends_current_values_to_browser() -> None:
    at = _open_mode2_via_mode1()
    expected = {
        KEY_EQ: float(cfg.EQUIPARTITION_MULTIPLIER_DEFAULT),
        KEY_CONF: float(cfg.CONFINEMENT_MULTIPLIER_DEFAULT),
        KEY_E_CAP: float(cfg.HELION_E_CAP) / 1e6,
    }
    for key in _SEEDED_SLIDERS:
        proto = at.slider(key=key).proto
        assert proto.set_value, f"{key}: browser would draw default {list(proto.default)}"
        assert list(proto.value) == [expected[key]], key


def test_h5_mode2_first_open_values_bit_identical() -> None:
    at = _open_mode2_via_mode1()
    d = default_mode2_settings()
    q_live = _q_eng_at_multipliers(
        nominal_single_pulse_params(),
        eq_mult=float(at.session_state[KEY_EQ]),
        conf_mult=float(at.session_state[KEY_CONF]),
        eta_recover=d.eta_recover,
        eta_circuit=d.eta_circuit,
        e_cap=float(at.session_state[KEY_E_CAP]) * 1e6,
    )
    assert q_live == _FAITHFUL_Q_ENG
    assert float(at.session_state["helion_lab_gap_ceilings"].q_combined) == _COMBINED_CEILING
    metrics = {str(m.label): str(m.value) for m in at.metric}
    assert metrics["IF · live Q_eng"] == f"{_FAITHFUL_Q_ENG:.6f}"
    assert metrics["Combined ceiling"] == f"{_COMBINED_CEILING:.6f}"


def test_h5_moved_slider_not_reset_on_later_rerun() -> None:
    at = _open_mode2_via_mode1()
    at.slider(key=KEY_CONF).set_value(1.5).run()
    at.slider(key=KEY_E_CAP).set_value(4.5).run()
    assert at.slider(key=KEY_CONF).value == 1.5
    assert at.slider(key=KEY_E_CAP).value == 4.5
    assert at.session_state[KEY_CONF] == 1.5
    proto = at.slider(key=KEY_CONF).proto
    assert list(proto.value) == [1.5]


def test_h5_card_markdown_margin_zeroed_inside_card_containers() -> None:
    css = " ".join(_HOMEPAGE_CSS.split())
    assert (
        '[class*="st-key-home_card_"] [data-testid="stMarkdownContainer"] { margin-bottom: 0; }'
        in css
    )
