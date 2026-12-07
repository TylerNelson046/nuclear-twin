# tests/test_reactor_comparison.py — the cross-reactor comparison page.
#
# A comparison table is a claim that the numbers in it are comparable. These tests hold that
# claim up: each column must agree with the reactor's own model, the arithmetic must be the
# same one in every column, and the page must stay pinned to the default operating points
# rather than drifting with whatever the reader last dragged on another page.

import math

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402
from ui.reactor_comparison import (  # noqa: E402
    COMPARISON_ORDER,
    REACTOR_COLORS,
    ReactorProfile,
    build_comparison,
    cascade_rows,
    delivered_fraction_figure,
    design_point_rows,
    efficiency_availability_figure,
    lifetime_energy_note,
    operating_temperature_figure,
    plant_scale_figure,
    recirculating_note,
)
from ui.reactor_selector import (  # noqa: E402
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_OPTIONS,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)


@pytest.fixture(scope="module")
def profiles() -> tuple[ReactorProfile, ...]:
    """The four profiles, built once (bypassing the Streamlit cache wrapper)."""
    return build_comparison.__wrapped__()


def _p(profiles: tuple[ReactorProfile, ...], key: str) -> ReactorProfile:
    return next(p for p in profiles if p.key == key)


# ─────────────────────────────────────────────────────────────────────────────
# The columns agree with the reactors they claim to describe
# ─────────────────────────────────────────────────────────────────────────────

def test_every_reactor_appears_once_in_display_order(profiles):
    assert tuple(p.key for p in profiles) == COMPARISON_ORDER
    assert set(COMPARISON_ORDER) == {
        REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK, REACTOR_HELION,
    }


def test_pwr_column_matches_the_pwr_model(profiles):
    """Primary power is rated thermal power; net electric is the Transient tab's own figure."""
    from solvers.short_scale import find_critical_power_fraction
    from ui.transient import (
        _electric_mwe,
        _operating_power_fraction,
        _outlet_temp_from_power,
    )

    pwr = _p(profiles, REACTOR_PWR)
    assert pwr.P_primary_MW == pytest.approx(float(c.P_RATED_TH) / 1e6)
    power_frac = c.PWR_DEFAULT_POWER_PCT / 100.0
    flow_frac = c.PWR_DEFAULT_COOLANT_FLOW_PCT / 100.0
    rod_frac = c.PWR_DEFAULT_ROD_INSERTION_PCT / 100.0
    # Phase 5.5 — same criticality-limited operating power as Transient
    crit_pf, _ = find_critical_power_fraction(
        B_ppm=float(c.PWR_DEFAULT_BORON_PPM),
        flow_frac=flow_frac,
        rod_fraction=rod_frac,
    )
    operating_pf, _ = _operating_power_fraction(power_frac, crit_pf)
    expected = _electric_mwe(
        operating_pf, flow_frac,
        _outlet_temp_from_power(operating_pf * float(c.P_RATED_TH), flow_frac),
        c.PWR_DEFAULT_ETA_THERMAL,
    )
    assert pwr.P_net_MWe == pytest.approx(expected)
    # Critical at rated power — the same claim tests/test_default_operating_points.py pins.
    assert pwr.gain_value == pytest.approx(1.0, abs=1e-3)


def test_msr_column_matches_the_msr_model(profiles):
    msr = _p(profiles, REACTOR_MSR)
    assert msr.P_primary_MW == pytest.approx(float(c.P_RATED_MSR_TH) / 1e6)
    assert msr.P_net_MWe == pytest.approx(
        float(c.P_RATED_MSR_TH) / 1e6 * c.MSR_DEFAULT_ETA_THERMAL,
    )


def test_tokamak_column_matches_the_tokamak_model(profiles):
    """Fusion power, gain and recirculating power come from the same solve the page uses."""
    from physics.tokamak.machines import get_machine
    from solvers.tokamak_short import TokamakDrivers, solve_operating_point

    machine = get_machine(c.TOK_MACHINE_DEFAULT)
    op = solve_operating_point(TokamakDrivers(
        machine=machine, f_G=machine.fG_ref, Z_eff=machine.Zeff_ref,
        P_aux_MW=machine.P_aux_ref, H98=c.TOK_DEFAULT_H98,
    ))
    tok = _p(profiles, REACTOR_TOKAMAK)
    assert tok.gain_value == pytest.approx(op.Q, rel=1e-9)
    # Recirculating power is the heating system's wall plug, [T-16].
    assert tok.P_recirc_MWe == pytest.approx(op.P_aux / c.ETA_AUX_TOK / 1e6, rel=1e-9)


def test_helion_column_reports_the_faithful_result(profiles):
    """
    The Helion column must carry the 0D answer, not a rounded-up version of it.

    The whole Helion page exists to show that the faithful model returns no net electricity;
    a comparison table that quietly showed a positive number would contradict it.
    """
    hel = _p(profiles, REACTOR_HELION)
    assert hel.delivers_net_electricity is False
    assert hel.P_net_MWe < 0.0, "the faithful Helion pulse consumes more than it returns"
    assert hel.P_gross_MWe < hel.P_primary_MW
    assert hel.gain_value < 1e-3, "Q_sci should be far below 1 at the faithful baseline"


# ─────────────────────────────────────────────────────────────────────────────
# One arithmetic for every column
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("key", list(COMPARISON_ORDER))
def test_cascade_arithmetic_holds_for_every_reactor(key, profiles):
    """Each cascade row really is derived from the one above — no column is special-cased."""
    p = _p(profiles, key)
    assert p.P_gross_MWe == pytest.approx(p.P_primary_MW * p.eta_conversion, rel=1e-6)
    assert p.P_net_MWe == pytest.approx(p.P_gross_MWe - p.P_recirc_MWe, rel=1e-6, abs=1e-9)
    cf = p.capacity_factor if p.capacity_factor is not None else 1.0
    assert p.lifetime_TWh == pytest.approx(
        p.P_net_MWe * cf * 24.0 * 365.25 * p.design_life_yr / 1e6, rel=1e-9,
    )
    assert p.net_fraction_of_primary == pytest.approx(p.P_net_MWe / p.P_primary_MW, rel=1e-9)


def test_only_the_fusion_machines_charge_recirculating_power(profiles):
    """
    Row ④ is the fission/fusion divide, and it must not be an artefact of the table.

    A PWR's and an MSR's house load is inside the cycle efficiency the user picked, so
    charging them again here would double-count it.
    """
    assert _p(profiles, REACTOR_PWR).P_recirc_MWe == 0.0
    assert _p(profiles, REACTOR_MSR).P_recirc_MWe == 0.0
    assert _p(profiles, REACTOR_TOKAMAK).P_recirc_MWe > 0.0
    assert _p(profiles, REACTOR_HELION).P_recirc_MWe > 0.0


def test_the_three_power_plants_deliver_and_helion_does_not(profiles):
    delivering = {p.key for p in profiles if p.net_fraction_of_primary > 0.0}
    assert delivering == {REACTOR_PWR, REACTOR_MSR, REACTOR_TOKAMAK}


# ─────────────────────────────────────────────────────────────────────────────
# Pinned to the defaults
# ─────────────────────────────────────────────────────────────────────────────

def test_page_is_pinned_to_the_defaults_not_the_sliders():
    """
    The comparison must not move when another page's sliders do.

    Its whole value is being a fixed reference card; if a stale slider from the PWR page
    leaked in, two readers looking at "the comparison" would not be looking at the same
    thing. Session state is loaded with off-default values and the result must be unchanged.
    """
    at = make_app_test(default_timeout=600)
    at.session_state["app_view"] = REACTOR_COMPARE
    at.session_state["active_reactor"] = REACTOR_COMPARE
    # Every operating slider dragged well off its default.
    at.session_state["power_pct"] = 40
    at.session_state["pwr_boron_ppm"] = 1900
    at.session_state["pwr_eta_thermal"] = 0.50
    at.session_state["msr_power_pct"] = 25
    at.session_state["msr_eta_thermal"] = 0.25
    at.session_state["tok_eta_electric"] = 0.20
    at.session_state["tok_h98"] = 0.5
    at.run()
    assert not at.exception

    body = " ".join(m.value for m in at.markdown)
    reference = build_comparison.__wrapped__()
    pwr = _p(reference, REACTOR_PWR)
    # The default-power figures must be on the page, not the 40 %-power / 50 %-η ones.
    assert f"{pwr.P_primary_MW:,.0f} MW" in body
    assert f"{pwr.eta_conversion * 100:.1f} %" in body
    assert f"{c.PWR_DEFAULT_ETA_THERMAL * 100:.1f} %" != f"{0.50 * 100:.1f} %"
    assert "50.0 %" not in body, "the PWR efficiency slider leaked into the comparison"


# ─────────────────────────────────────────────────────────────────────────────
# Palette — colour is the only thing tying a reactor across four charts
# ─────────────────────────────────────────────────────────────────────────────

def _srgb_to_oklab(hex_color: str) -> tuple[float, float, float]:
    """sRGB hex → OKLab (Björn Ottosson). Used only to check the palette separates."""
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) for v in rgb]
    r, g, b = lin
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = (v ** (1.0 / 3.0) for v in (l, m, s))
    return (
        0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
        1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
        0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_,
    )


def _delta_e(a: str, b: str) -> float:
    """OKLab distance ×100 — the separation figure the palette was validated against."""
    la, aa, ba = _srgb_to_oklab(a)
    lb, ab, bb = _srgb_to_oklab(b)
    return 100.0 * math.dist((la, aa, ba), (lb, ab, bb))


def test_every_reactor_has_its_own_colour(profiles):
    assert set(REACTOR_COLORS) == set(COMPARISON_ORDER)
    assert len(set(REACTOR_COLORS.values())) == len(COMPARISON_ORDER)
    for p in profiles:
        assert p.color == REACTOR_COLORS[p.key]


def test_palette_pairs_stay_above_the_readable_floor():
    """
    All four appear together in one chart, so EVERY pair has to separate — not just
    neighbours. 15 is the normal-vision floor below which two hues read as one.

    This is why the page does not reuse the theme's green: green against the theme's cyan
    measures ~14.4 here, which is exactly the failure this test exists to prevent.
    """
    colors = [REACTOR_COLORS[k] for k in COMPARISON_ORDER]
    worst = min(
        (_delta_e(a, b), a, b)
        for i, a in enumerate(colors) for b in colors[i + 1:]
    )
    assert worst[0] >= 15.0, f"{worst[1]} vs {worst[2]} separate by only ΔE {worst[0]:.1f}"


def test_theme_green_would_have_failed_against_the_theme_cyan():
    """Pins the reason for the palette choice, so a future 'tidy-up' cannot silently undo it."""
    from ui.theme import COLORS

    assert _delta_e(COLORS["cyan"], COLORS["green"]) < 15.0


# ─────────────────────────────────────────────────────────────────────────────
# Tables and charts
# ─────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("rows_fn", [design_point_rows, cascade_rows])
def test_every_table_row_has_a_cell_for_every_reactor(rows_fn, profiles):
    rows = rows_fn(profiles)
    assert rows, "table has no rows"
    for label, cells in rows:
        assert len(cells) == len(profiles), f"row '{label}' has {len(cells)} cells"
        assert all(str(cell).strip() for cell in cells), f"row '{label}' has an empty cell"


@pytest.mark.parametrize("figure_fn", [
    delivered_fraction_figure,
    plant_scale_figure,
    efficiency_availability_figure,
    operating_temperature_figure,
])
def test_each_chart_builds_and_covers_all_four(figure_fn, profiles):
    fig = figure_fn(profiles)
    plotted = {
        str(v) for trace in fig.data
        for axis in (trace.x, trace.y) if axis is not None
        for v in axis if isinstance(v, str)
    }
    for p in profiles:
        assert p.short in plotted, f"{p.short} missing from {figure_fn.__name__}"


def test_capacity_factor_chart_leaves_a_gap_rather_than_a_zero(profiles):
    """
    A reactor with no availability model gets no bar, not a zero-height one.

    Drawing 0 % would assert that the Helion plant never runs, which the model does not say.
    """
    fig = efficiency_availability_figure(profiles)
    cf_trace = next(t for t in fig.data if "Capacity factor" in t.name)
    for p, value in zip(profiles, cf_trace.y, strict=True):
        if p.capacity_factor is None:
            assert value is None
        else:
            assert value == pytest.approx(p.capacity_factor * 100.0)


def test_generated_notes_carry_the_live_numbers(profiles):
    """
    The prose under each table is generated, not written down.

    Hardcoded figures in explanation copy go stale the moment a default moves — the notes
    must quote the profiles they sit under.
    """
    tok = _p(profiles, REACTOR_TOKAMAK)
    energy = lifetime_energy_note(profiles)
    recirc = recirculating_note(profiles)
    assert f"{tok.lifetime_TWh:,.1f} TWh" in energy
    assert f"{tok.recirc_fraction * 100:.0f}%" in recirc
    assert f"{_p(profiles, REACTOR_PWR).lifetime_TWh:,.0f} TWh" in energy


def test_note_and_table_quote_the_same_lifetime_figure(profiles):
    """
    A note that says 14.9 TWh under a table that says 15 TWh reads as two different claims.

    Both come from the same property, so they can only disagree through formatting — which
    is exactly the kind of drift that survives review.
    """
    from ui.reactor_comparison import _fmt_energy

    tok = _p(profiles, REACTOR_TOKAMAK)
    table_cell = _fmt_energy(tok.lifetime_TWh, delivers=tok.delivers_net_electricity)
    assert table_cell in lifetime_energy_note(profiles)


# ─────────────────────────────────────────────────────────────────────────────
# Navigation and page render
# ─────────────────────────────────────────────────────────────────────────────

def _compare_page() -> AppTest:
    at = make_app_test(default_timeout=600)
    at.session_state["app_view"] = REACTOR_COMPARE
    at.session_state["active_reactor"] = REACTOR_COMPARE
    at.run()
    assert not at.exception
    return at


def test_comparison_page_renders_every_table_and_chart():
    at = _compare_page()
    assert any(t.value == "Four Reactors, Side by Side" for t in at.title)
    assert len(at.get("plotly_chart")) == 4
    body = " ".join(m.value for m in at.markdown)
    for heading in (
        "The four plants at their default settings",
        "From primary power to the grid",
        "Where the four actually differ",
        "What each number is worth",
    ):
        assert heading in body


def test_comparison_page_names_all_four_reactors():
    body = " ".join(m.value for m in _compare_page().markdown)
    for p in build_comparison.__wrapped__():
        assert p.short in body


def test_comparison_page_states_which_figures_are_hypothetical():
    """
    Two of these four machines generate no electricity at all.

    A table reporting MWe for ITER without saying so would be the most misleading thing on
    the page, so the provenance block is load-bearing, not decoration.
    """
    body = " ".join(m.value for m in _compare_page().markdown)
    assert "Hypothetical" in body
    assert "no turbine" in body


def test_comparison_is_reachable_from_the_sidebar_and_the_homepage():
    assert REACTOR_COMPARE in REACTOR_OPTIONS

    at = make_app_test(default_timeout=600)
    at.run()                                   # homepage
    assert not at.exception
    assert any(b.key == "home_open_compare" for b in at.button), "no homepage entry point"


def test_homepage_button_opens_the_comparison():
    at = make_app_test(default_timeout=600)
    at.run()
    at.button(key="home_open_compare").click().run()
    assert not at.exception
    assert at.session_state["active_reactor"] == REACTOR_COMPARE
    assert any(t.value == "Four Reactors, Side by Side" for t in at.title)


def test_reactor_pages_still_render_with_the_new_nav_option():
    """Adding a fifth radio option must not knock the four twins off their own pages."""
    expected = {
        REACTOR_PWR: "Pressurized Water Reactor",
        REACTOR_MSR: "Molten Salt Reactor",
        REACTOR_TOKAMAK: "Tokamak — Magnetic-Confinement Fusion",
        REACTOR_HELION: "Helion Field-Reversed Configuration",
    }
    for reactor, title in expected.items():
        at = make_app_test(default_timeout=600)
        at.session_state["app_view"] = reactor
        at.session_state["active_reactor"] = reactor
        at.run()
        assert not at.exception
        assert any(t.value == title for t in at.title), f"{reactor} did not render"
