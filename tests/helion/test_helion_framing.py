"""Helion UI structure tests — headline KPIs and collapsible detail sections."""

from __future__ import annotations

import inspect

from sim_runner import run_mode_a
from ui import helion_panel as hp
from ui.info_blurbs import blurb


def test_headline_kpis_are_the_four_primary_metrics() -> None:
    assert hp._HEADLINE_KPI_KEYS == ("Q_eng", "T_i", "T_i / T_e", "Lawson Φ")


def test_ui_sections_group_secondary_metrics() -> None:
    titles = [title for title, _, _ in hp.KPI_UI_SECTIONS]
    assert titles == [
        "Energy Balance",
        "Plasma State",
        "Reaction Accounting",
        "Stability",
    ]


def test_he3_production_rate_populated_at_burn_peak() -> None:
    result = run_mode_a()
    diag = hp.extract_burn_peak_diagnostics(result)
    assert diag.he3_prod_rate_s > 0.0


# ---------------------------------------------------------------------------
# Honest framing of the [H-9] T_i/T_e ratio-collapse result (FaithfulHelionSpec
# §3.4 Correction). The caveat must be surfaced, must stay scoped to the model
# (not the device), and must NOT assert a sustained high ratio or device verdict.
# No golden ratio number is enshrined here.
# ---------------------------------------------------------------------------

def test_ti_te_caveat_is_surfaced_and_scoped_to_model() -> None:
    text = blurb("helion_ti_te_caveat")
    assert text, "T_i/T_e ratio-collapse caveat blurb is missing"
    low = text.lower()
    # surfaces the mechanism and the contested-literature framing
    assert "τ_eq" in text or "equipartition" in low
    assert "outside this model's scope" in low
    assert "r7" in low or "lackner" in low
    # explicitly bounded to the 0D framework, not the real device
    assert "limitation of the 0d framework" in low
    assert "not a claim about device viability" in low


def test_ti_te_caveat_does_not_overclaim() -> None:
    low = blurb("helion_ti_te_caveat").lower()
    # must NOT assert the model sustains the ratio, nor adjudicate the device
    assert "sustained high ratio" not in low
    forbidden = [
        "device is not viable",
        "device will not work",
        "proves the device",
        "cannot work",
        "ratio is sustained",
    ]
    for phrase in forbidden:
        assert phrase not in low, f"caveat overclaims: {phrase!r}"


def test_trajectory_render_uses_friendly_labels() -> None:
    src = inspect.getsource(hp._render_trajectory_plots)
    assert "Ion temperature" in src or "Pulse Trajectory" in src
