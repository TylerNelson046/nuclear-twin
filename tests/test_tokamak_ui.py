# tests/test_tokamak_ui.py — Tokamak UI smoke tests. Renders the app end-to-end via Streamlit
# AppTest and asserts no exception. No physics here — guards the UI wiring, and in particular
# that every Lifetime chart view renders (each one is a distinct code path behind a radio).

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402
from ui.reactor_selector import REACTOR_TOKAMAK  # noqa: E402

_TITLE = "Tokamak — Magnetic-Confinement Fusion"

_LIFETIME_VIEWS = [
    "Neutron damage & materials",
    "Tritium fuel cycle",
    "Plant output",
    "Plant availability",
]


def _run(**session) -> AppTest:
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = REACTOR_TOKAMAK
    at.session_state["active_reactor"] = REACTOR_TOKAMAK
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    return at


def _assert_on_tokamak_page(at: AppTest) -> None:
    """
    Guard that the run actually reached the tokamak section.

    app.py falls through to the PWR page for any unrecognised ``active_reactor``, so a smoke
    test that only asserts ``not at.exception`` passes just as happily while rendering a
    different reactor entirely. Pin the title so these tests fail when they stop testing the
    thing they name.
    """
    assert not at.exception
    assert any(t.value == _TITLE for t in at.title), "not on the tokamak page"


def test_tokamak_transient_renders():
    _assert_on_tokamak_page(_run(tok_active_tab="transient"))


def test_tokamak_lifetime_renders():
    at = _run(tok_active_tab="lifetime")
    _assert_on_tokamak_page(at)
    # The lifetime tab's structural blocks, mirroring PWR/MSR: snapshot strip, summary row,
    # and the chart switcher. Titles are HTML-rendered, so look in the markdown body.
    body = " ".join(m.value for m in at.markdown)
    assert "Lifetime snapshot" in body
    assert "Lifetime summary" in body
    assert "How the plant behaves over time" in body


@pytest.mark.parametrize("view", _LIFETIME_VIEWS)
def test_every_lifetime_chart_view_renders(view):
    """Each chart-switcher view is its own code path — all must render. Mirrors PWR/MSR."""
    at = _run(tok_active_tab="lifetime", tok_lifetime_chart_mode=view)
    _assert_on_tokamak_page(at)
    assert at.radio(key="tok_lifetime_chart_mode").value == view
    # Every view must actually draw something; a silently-empty branch would still pass a
    # bare no-exception check.
    assert len(at.get("plotly_chart")) >= 1


@pytest.mark.parametrize("machine", [c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC])
def test_lifetime_renders_for_each_machine(machine):
    _assert_on_tokamak_page(_run(tok_active_tab="lifetime", tok_machine=machine))


def test_compare_both_exposes_every_operating_slider():
    """
    Compare-both must keep the full operating-point control set, including plasma
    current and magnetic field (as % of each machine's design).
    """
    at = _run(tok_active_tab="transient", tok_machine=c.TOK_MACHINE_COMPARE)
    _assert_on_tokamak_page(at)
    for key in (
        f"tok_paux_{c.TOK_MACHINE_ITER}",
        f"tok_fg_{c.TOK_MACHINE_ITER}",
        "tok_h98",
        f"tok_zeff_{c.TOK_MACHINE_ITER}",
        "tok_ip_frac",
        "tok_b0_frac",
    ):
        assert at.slider(key=key) is not None, f"missing compare slider: {key}"
    assert at.slider(key="tok_ip_frac").value == 100
    assert at.slider(key="tok_b0_frac").value == 100


def test_lifetime_compare_not_available():
    """
    Compare-both is transient-only (app.py). Lifetime re-projects a single machine;
    a leftover COMPARE selection must fall back to ITER (mirrors MSR fuel-cycle guard).
    """
    at = _run(tok_active_tab="lifetime", tok_machine=c.TOK_MACHINE_COMPARE)
    _assert_on_tokamak_page(at)
    machine_radios = [r for r in at.radio if r.label == "Machine"]
    assert machine_radios
    assert c.TOK_MACHINE_COMPARE not in machine_radios[0].options
    assert at.session_state["tok_machine"] == c.TOK_MACHINE_ITER



def test_lifetime_renders_with_draining_tritium():
    """TBR < 1 drains the inventory: the warning banner path must render, not crash."""
    at = _run(tok_active_tab="lifetime", tok_tbr=0.95,
              tok_lifetime_chart_mode="Tritium fuel cycle")
    _assert_on_tokamak_page(at)
    assert any("below break-even" in w.value for w in at.warning), "no self-sufficiency warning"


def test_lifetime_renders_at_end_of_life():
    """Plant-year at the far end of the horizon still interpolates every trajectory."""
    at = _run(tok_active_tab="lifetime", tok_plant_year=float(c.TOK_LIFETIME_YEARS))
    _assert_on_tokamak_page(at)


def test_capacity_factor_is_a_kpi_not_a_slider():
    """
    [T-16]: capacity factor is derived (availability × duty), so it must NOT appear as a sidebar
    slider — and it must appear as a KPI card in the lifetime snapshot strip instead.
    """
    at = _run(tok_active_tab="lifetime")
    _assert_on_tokamak_page(at)
    slider_keys = {s.key for s in at.slider}
    assert "tok_cf" not in slider_keys, "capacity factor must not be a slider"
    for s in at.slider:
        assert "Capacity factor" not in (s.label or ""), "capacity factor leaked back as a slider"
    body = " ".join(m.value for m in at.markdown)
    assert "Capacity factor" in body, "capacity factor must be shown as a KPI"


def test_flat_top_sliders_are_present_on_the_lifetime_tab():
    """
    The lifetime tab owns its own sustained-discharge controls (the tokamak's answer to the
    PWR/MSR 'sustained power' slider). Without them the life projection cannot move.
    """
    at = _run(tok_active_tab="lifetime")
    _assert_on_tokamak_page(at)
    for key in (f"tok_lt_paux_{c.TOK_MACHINE_ITER}", f"tok_lt_fg_{c.TOK_MACHINE_ITER}",
                "tok_lt_h98"):
        assert at.slider(key=key) is not None


@pytest.mark.parametrize("tab", ["transient", "lifetime"])
def test_each_machine_defaults_to_its_own_reference_discharge(tab):
    """
    Selecting a machine must show THAT machine's reference discharge.

    Streamlit ignores a widget's value= default once its key exists in session_state, so a
    shared slider key carried ITER's 50 MW P_aux over to SPARC (reference 11 MW) — driving it
    at ~5x its published point while the page still called it the reference. Per-machine keys
    fix it; this pins the behaviour for both tabs.
    """
    base = "tok_paux" if tab == "transient" else "tok_lt_paux"
    for machine in (c.TOK_MACHINE_ITER, c.TOK_MACHINE_SPARC):
        at = _run(tok_active_tab=tab, tok_machine=machine)
        _assert_on_tokamak_page(at)
        expected = c.TOK_MACHINES[machine]["P_aux_ref"]
        assert at.slider(key=f"{base}_{machine}").value == pytest.approx(expected), (
            f"{machine} {tab} P_aux did not default to its own reference"
        )


def test_switching_machine_does_not_carry_the_other_machines_discharge():
    """
    The regression itself: ITER's slider state must not become SPARC's operating point. A
    stale 50 MW on SPARC put its fusion power ~4.6x above its 140 MW anchor (A7).
    """
    at = _run(
        tok_active_tab="lifetime",
        tok_machine=c.TOK_MACHINE_SPARC,
        # ITER's slider state, left behind by a previous visit to the ITER page.
        **{f"tok_lt_paux_{c.TOK_MACHINE_ITER}": 50.0,
           f"tok_lt_fg_{c.TOK_MACHINE_ITER}": 0.85},
    )
    _assert_on_tokamak_page(at)
    sparc_ref = c.TOK_MACHINES[c.TOK_MACHINE_SPARC]["P_aux_ref"]
    assert at.slider(key=f"tok_lt_paux_{c.TOK_MACHINE_SPARC}").value == pytest.approx(sparc_ref)
