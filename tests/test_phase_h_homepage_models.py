# tests/test_phase_h_homepage_models.py — Phase H: homepage rebuild + Models & Validation view.
#
# Rendered AppTest coverage of the homepage contract (one click target per card, verbatim
# one-liners, no science sections, the models link) and of the new view (four family
# sections, the verification table recomputed from live code). AppTest is not pixel QA.

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

import config as c  # noqa: E402
from conftest import make_app_test  # noqa: E402
from ui.reactor_selector import (  # noqa: E402
    REACTOR_COMPARE,
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)

REPO = Path(__file__).resolve().parent.parent

ONE_LINERS = {
    REACTOR_PWR: (
        "Pressurized Water Reactor",
        "Run a 3,400 MWth pressurized-water reactor live — rods, boron, pumps, SCRAM, even a leak.",
    ),
    REACTOR_MSR: (
        "Molten Salt Reactor",
        "Liquid-fuel reactor where the fuel itself circulates — xenon off-gassing, online refueling, thorium option.",
    ),
    REACTOR_TOKAMAK: (
        "Tokamak (Magnetic Fusion)",
        "ITER and SPARC side by side — 0D power balance, confinement scaling, POPCON.",
    ),
    REACTOR_HELION: (
        "Field-Reversed Configuration",
        "Fire one Helion-class fusion pulse — then see what it would take to break even.",
    ),
}
FAMILY_PAGE_TITLE = {
    REACTOR_PWR: "Pressurized Water Reactor",
    REACTOR_MSR: "Molten Salt Reactor",
    REACTOR_TOKAMAK: "Tokamak — Magnetic-Confinement Fusion",
    REACTOR_HELION: "Helion Field-Reversed Configuration",
}
MODELS_LINK = "How these models work — and how they've been checked →"


def _home() -> AppTest:
    at = make_app_test(default_timeout=300)
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def _models() -> AppTest:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = "models"
    at.run()
    assert not at.exception, [str(e) for e in at.exception]
    return at


def _text(at: AppTest) -> str:
    return " ".join(m.value for m in at.markdown)


# ── Homepage ─────────────────────────────────────────────────────────────────

def test_homepage_title_heading_and_page_title() -> None:
    body = _text(_home())
    assert '<h1 class="home-title">Nuclear Reactor Simulators</h1>' in body
    assert "Choose a reactor type" in body
    assert "Choose a reactor twin" not in body
    assert 'page_title="Nuclear Reactor Simulators"' in (REPO / "app.py").read_text()


def test_homepage_has_no_twin_wording() -> None:
    at = _home()
    text = _text(at) + " ".join(b.label for b in at.button) + " ".join(
        str(b.help or "") for b in at.button if b.key != "home_open_compare"
    )
    assert "twin" not in text.lower()


def test_homepage_has_no_open_buttons_and_one_target_per_card() -> None:
    at = _home()
    labels = [b.label for b in at.button]
    assert not [lab for lab in labels if lab.lower().startswith("open")], labels
    assert [b.key for b in at.button] == [
        "home_open_PWR", "home_open_MSR", "home_open_Tokamak", "home_open_Helion",
        "home_open_models", "home_open_compare", "home_reset_session",
    ]


def test_homepage_cards_show_name_and_verbatim_one_liner_only() -> None:
    cards = [m.value for m in _home().markdown if m.value.startswith('<div class="home-reactor-card">')]
    assert len(cards) == 4
    for (name, line), html in zip(ONE_LINERS.values(), cards):
        assert [s for s in re.split(r"<[^>]+>", html) if s.strip()] == [name, line]
    body = " ".join(cards)
    for old in ("MWe nameplate", "not a second nameplate", "not “4”", "Bosch–Hale reactivity and pulsed"):
        assert old not in body, old


def test_homepage_has_no_science_sections() -> None:
    at = _home()
    body = _text(at)
    assert [e.label for e in at.expander] == []
    assert len(at.get("latex")) == 0
    for gone in ("How the science works", "Equations and explanations", "Variables &amp; constants",
                 "How to drive this", "Model assumptions", "Symbol reference", "How it makes heat"):
        assert gone not in body, gone


@pytest.mark.parametrize("reactor", list(ONE_LINERS))
def test_card_click_navigates_to_its_family(reactor: str) -> None:
    at = _home()
    at.button(key=f"home_open_{reactor}").click().run()
    assert not at.exception, [str(e) for e in at.exception]
    assert at.session_state["app_view"] == reactor
    assert at.session_state["active_reactor"] == reactor
    assert any(t.value == FAMILY_PAGE_TITLE[reactor] for t in at.title)


def test_models_link_navigates_to_models_view() -> None:
    at = _home()
    [link] = [b for b in at.button if b.label == MODELS_LINK]
    link.click().run()
    assert not at.exception
    assert at.session_state["app_view"] == "models"
    assert [t.value for t in at.title] == ["Models & Validation"]
    at.button(key="models_home").click().run()
    assert at.session_state["app_view"] == "home"
    assert any(b.key == "home_open_compare" for b in at.button)


def test_models_view_reachable_from_sidebar_like_compare() -> None:
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_MSR
    at.session_state["active_reactor"] = REACTOR_MSR
    at.run()
    at.button(key="nav_models").click().run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Models & Validation"]


def test_compare_block_unchanged() -> None:
    at = _home()
    assert "Or see all four at once" in _text(at)
    btn = at.button(key="home_open_compare")
    assert btn.label == "Compare all four reactors →"
    btn.click().run()
    assert at.session_state["active_reactor"] == REACTOR_COMPARE
    assert any(t.value == "Four Reactors, Side by Side" for t in at.title)


# ── Models & Validation view ─────────────────────────────────────────────────

def test_models_view_renders_four_family_sections_and_verification() -> None:
    at = _models()
    assert [h.value for h in at.header] == [
        "Pressurized Water Reactor", "Molten Salt Reactor", "Tokamak (Magnetic Fusion)",
        "Field-Reversed Configuration", "Verification",
    ]
    assert [s.value for s in at.subheader] == ["Reference cases", "Not yet validated", "How the app was checked"]
    assert len(at.table) == 1


def _independent_model_values() -> list[float]:
    """Recompute each tabled quantity straight from the physics / solver code."""
    from models.pwr import samarium, xenon
    from physics.helion.reactivity import sigma_v_dd_total, sigma_v_dhe3
    from physics.msr.kinetics import circulation_loss_pcm
    from physics.tokamak.machines import get_machine
    from solvers.tokamak_short import TokamakDrivers, solve_operating_point

    def op(key):
        m = get_machine(key)
        return solve_operating_point(TokamakDrivers(
            machine=m, f_G=m.fG_ref, Z_eff=m.Zeff_ref, P_aux_MW=m.P_aux_ref, H98=c.TOK_DEFAULT_H98,
        ))

    iter_, sparc = op(c.TOK_MACHINE_ITER), op(c.TOK_MACHINE_SPARC)
    return [
        xenon.xenon_reactivity(xenon.xenon_equilibrium(c.RATED_FLUX)) * 1e5,
        samarium.samarium_reactivity(samarium.samarium_equilibrium()) * 1e5,
        circulation_loss_pcm(1.0, c.MSR_FUEL_CYCLE_ENRICHED_U),
        iter_.P_fus / 1e6, iter_.Q, iter_.tau_E, iter_.q95,
        sparc.Q, sparc.P_fus / 1e6,
        sigma_v_dhe3(50.0), sigma_v_dd_total(50.0),
    ]


def test_verification_table_model_values_match_live_code() -> None:
    from ui.models_validation import REFERENCE_CASES, model_value

    live = _independent_model_values()
    assert len(live) == len(REFERENCE_CASES)
    df = _models().table[0].value
    assert list(df.columns) == ["Family", "Quantity", "Model value", "Reference value", "Source", "Type"]
    assert len(df) == len(REFERENCE_CASES)
    for (_, row), case, value in zip(df.iterrows(), REFERENCE_CASES, live):
        assert model_value(case) == pytest.approx(value, rel=1e-12), case.quantity
        assert row["Model value"] == f"{format(value, case.fmt)} {case.unit}".strip(), case.quantity
        assert row["Reference value"] == case.reference
        assert row["Source"] == case.source


# Where each reference value is quoted in-repo (file, verbatim token) — no new numbers.
_CITED = {
    "Equilibrium xenon worth at rated flux": ("SPEC.md", "ρ_Xe_eq ≈ −2500 pcm"),
    "Equilibrium samarium worth": ("SPEC.md", "ρ_Sm_eq ≈ −700 pcm"),
    "Delayed-neutron control lost to circulation, nominal flow (U-235)": ("MSRSpec.md", "≈ 212 pcm (accept 190–215)"),
    "ITER fusion power at the design point": ("TokamakSpec.md", "≈ 500 MW (accept 400–600)"),
    "ITER fusion gain Q at the design point": ("TokamakSpec.md", "≈ 10 (accept 8–12)"),
    "ITER energy confinement time": ("TokamakSpec.md", "≈ 3.7 s (accept 3.0–4.3)"),
    "ITER safety factor q95": ("TokamakSpec.md", "≈ 3.0 (accept 2.7–3.4)"),
    "SPARC fusion gain Q at the design point": ("TokamakSpec.md", "≈ 11 (accept 8–14)"),
    "SPARC fusion power at the design point": ("TokamakSpec.md", "≈ 140 MW (accept 100–180)"),
    "D–³He fusion reactivity at 50 keV": ("FaithfulHelionSpec.md", "| 50 | — | — | 2.12×10⁻¹⁷ | 5.55×10⁻¹⁷ |"),
    "D–D fusion reactivity (both branches) at 50 keV": ("FaithfulHelionSpec.md", "| 50 | — | — | 2.12×10⁻¹⁷ | 5.55×10⁻¹⁷ |"),
}


def test_every_reference_value_is_quoted_from_an_in_repo_source() -> None:
    from ui.models_validation import REFERENCE_CASES

    assert {case.quantity for case in REFERENCE_CASES} == set(_CITED)
    for case in REFERENCE_CASES:
        fname, token = _CITED[case.quantity]
        assert case.source.startswith(fname), (case.quantity, case.source)
        assert token in (REPO / fname).read_text(), (fname, token)


def test_model_values_sit_inside_the_cited_acceptance_band() -> None:
    from ui.models_validation import REFERENCE_CASES, model_value

    for case in REFERENCE_CASES:
        v = model_value(case)
        band = re.search(r"accepted ([\d.]+)–([\d.]+)", case.reference)
        if band:
            lo, hi = float(band.group(1)), float(band.group(2))
            assert lo <= v <= hi, (case.quantity, v, lo, hi)
        else:
            ref = float(re.search(r"[-−]?[\d,.]+(?:e-?\d+)?", case.reference.replace("≈ ", "")).group(0)
                        .replace(",", "").replace("−", "-"))
            assert v == pytest.approx(ref, rel=0.01), (case.quantity, v, ref)


def test_gate_record_citation_matches_the_record() -> None:
    from ui.models_validation import LATEST_GATE

    path, result, _date = LATEST_GATE
    assert result in (REPO / path).read_text()
    body = _text(_models())
    assert f"**{result}**" in body and path in body
