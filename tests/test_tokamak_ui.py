# tests/test_tokamak_ui.py — Tokamak UI smoke tests.
# Phase 6.2: one discharge view — lifetime chart paths excised.

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402
from ui.reactor_selector import REACTOR_TOKAMAK  # noqa: E402

_TITLE = "Tokamak — Magnetic-Confinement Fusion"


def _run(**session) -> AppTest:
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = REACTOR_TOKAMAK
    at.session_state["active_reactor"] = REACTOR_TOKAMAK
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    return at


def _assert_on_tokamak_page(at: AppTest) -> None:
    assert not at.exception
    assert any(t.value == _TITLE for t in at.title), "not on the tokamak page"


def test_tokamak_discharge_renders():
    _assert_on_tokamak_page(_run(tok_machine=c.TOK_MACHINE_ITER))


def test_compare_both_exposes_every_operating_slider():
    """
    Compare-both uses % of design for aux / f_G / Z_eff / Ip / B0 (Phase E),
    plus shared H98 — not absolute ITER MW / f_G / Z_eff.
    """
    at = _run(tok_machine=c.TOK_MACHINE_COMPARE)
    _assert_on_tokamak_page(at)
    for key in (
        "tok_paux_frac",
        "tok_fg_frac",
        "tok_zeff_frac",
        "tok_h98",
        "tok_ip_frac",
        "tok_b0_frac",
    ):
        assert at.slider(key=key) is not None, f"missing compare slider: {key}"
    assert at.slider(key="tok_paux_frac").value == 100
    assert at.slider(key="tok_fg_frac").value == 100
    assert at.slider(key="tok_zeff_frac").value == 100
    assert at.slider(key="tok_ip_frac").value == 100
    assert at.slider(key="tok_b0_frac").value == 100
    # f_G % must reach past Greenwald on SPARC (ref 0.37 → need ≥271%).
    assert c.TOK_COMPARE_FG_FRAC_PCT_MAX >= 270
    # Live check: 300% of SPARC 0.37 crosses Greenwald; slider accepts that setpoint.
    at.slider(key="tok_fg_frac").set_value(c.TOK_COMPARE_FG_FRAC_PCT_MAX).run()
    assert not at.exception
    assert at.slider(key="tok_fg_frac").value == c.TOK_COMPARE_FG_FRAC_PCT_MAX


def test_no_lifetime_mode_radio():
    """Phase 6.2 — Tokamak is discharge-only; no Transient/Lifetime mode switch."""
    at = _run()
    _assert_on_tokamak_page(at)
    mode_radios = [r for r in at.radio if r.label == "Simulation mode"]
    assert not mode_radios


def test_margins_section_present():
    at = _run(tok_machine=c.TOK_MACHINE_ITER)
    _assert_on_tokamak_page(at)
    body = " ".join(m.value for m in at.markdown)
    assert "How close to the walls" in body


def test_greenwald_overdrive_terminates_discharge():
    """Phase 6.3: pushing density past Greenwald shows a termination banner."""
    at = _run(
        tok_machine=c.TOK_MACHINE_ITER,
        **{f"tok_fg_{c.TOK_MACHINE_ITER}": 1.15},
    )
    _assert_on_tokamak_page(at)
    errs = " ".join(e.value for e in at.error)
    assert "Discharge terminated" in errs or "Greenwald" in errs


@pytest.mark.parametrize("machine", [c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC])
def test_each_machine_defaults_to_its_own_reference_discharge(machine):
    at = _run(tok_machine=machine)
    _assert_on_tokamak_page(at)
    expected = c.TOK_MACHINES[machine]["P_aux_ref"]
    assert at.slider(key=f"tok_paux_{machine}").value == pytest.approx(expected)


def test_switching_machine_does_not_carry_the_other_machines_discharge():
    at = _run(
        tok_machine=c.TOK_MACHINE_SPARC,
        **{f"tok_paux_{c.TOK_MACHINE_ITER}": 50.0,
           f"tok_fg_{c.TOK_MACHINE_ITER}": 0.85},
    )
    _assert_on_tokamak_page(at)
    sparc_ref = c.TOK_MACHINES[c.TOK_MACHINE_SPARC]["P_aux_ref"]
    assert at.slider(key=f"tok_paux_{c.TOK_MACHINE_SPARC}").value == pytest.approx(sparc_ref)
