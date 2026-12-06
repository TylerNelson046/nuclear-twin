"""Render-level gate for the single-mode Helion narrative page.

The standing framing tests (test_narrative_mode / test_orion_framing) assert that the
honest-framing *constants* exist and say the right thing. They cannot see whether those
constants ever reach a user's screen — a disclaimer that is defined, sourced and
regression-tested but never rendered passes every one of them while the page silently
drops it. (ORION_ESTIMATED_CONSTANTS_DISCLAIMER did exactly that.)

This module closes that gap by driving the real render path through Streamlit's AppTest
and asserting on what is actually emitted:

  * the page renders top-to-bottom without exception;
  * the required disclaimers are ON SCREEN, not merely defined;
  * every KPI carries its plain-language tooltip, so no metric is a bare number;
  * conditional Exploration numbers are IF-badged (HelionTwoModeSpec §5.5, gate §8.5).

If one fails, the page has dropped a disclaimer or an explanation — restore the render,
never weaken the assertion.
"""

from __future__ import annotations

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
AppTest = st_testing.AppTest

def _narrative_script() -> None:  # runs inside the AppTest sandbox
    # Sandbox executes this function's source standalone — no module globals, so keep
    # every import local (same pattern as tests/helion/test_polaris_panel_render.py).
    import ui.helion_panel as hp

    hp.render_helion_panel(include_sidebar=True)


@pytest.fixture(scope="module")
def rendered():
    at = AppTest.from_function(_narrative_script)
    at.run(timeout=300)
    return at


def _all_text(at) -> str:
    chunks: list[str] = []
    for getter in ("markdown", "caption", "info", "warning", "header", "subheader"):
        for el in getattr(at, getter, []):
            for attr in ("value", "body", "label"):
                chunks.append(str(getattr(el, attr, "")))
    return "\n".join(chunks)


def test_narrative_page_renders_without_exception(rendered) -> None:
    assert not rendered.exception, [str(e) for e in rendered.exception]


def test_all_five_beats_render(rendered) -> None:
    headers = " ".join(h.value for h in rendered.header)
    for beat in ("①", "②", "③", "④", "⑤"):
        assert beat in headers, f"narrative beat missing from page: {beat}"


def test_orion_estimated_constants_disclaimer_is_on_screen(rendered) -> None:
    """Orion's device numbers are estimates — the KPIs must not render bare.

    Guards the exact defect this module was written for: the disclaimer existed and was
    content-tested, but no code path rendered it.
    """
    import ui.helion_sections as hs

    text = _all_text(rendered)
    assert hs.ORION_ESTIMATED_CONSTANTS_DISCLAIMER in text, (
        "Orion's ESTIMATED/INFERRED-constants disclaimer is defined but never rendered — "
        "the projection's KPIs would read as Helion-published device specs."
    )


def test_orion_timeline_and_lever_contract_are_on_screen(rendered) -> None:
    import ui.helion_sections as hs

    text = _all_text(rendered)
    assert hs.ORION_TIMELINE_DISCLAIMER in text
    assert hs.HYPOTHETICAL_SECTION_DISCLAIMER in text
    assert hs.ORION_SECTION_DISCLAIMER in text


def test_every_kpi_carries_a_plain_language_tooltip(rendered) -> None:
    """No bare numbers: each metric explains itself on hover."""
    bare = [m.label for m in rendered.metric if not getattr(m, "help", None)]
    assert not bare, f"metrics rendered without an explanatory tooltip: {bare}"


def test_conditional_target_column_is_if_badged(rendered) -> None:
    """§5.5 / gate §8.5 — conditional Exploration numbers never read as predictions."""
    labels = [m.label for m in rendered.metric]
    assert any("IF" in lbl for lbl in labels), (
        "no IF-badged metric found; conditional lever numbers must be badged so they "
        f"cannot read as model outputs. labels={labels}"
    )


def test_page_never_claims_net_gain_on_screen(rendered) -> None:
    """Only unambiguously affirmative claims are forbidden here.

    Deliberately does NOT scan for bare "Q_eng ≥ 1": the rendered page states the honest
    negation "the engine never manufactures Q_eng ≥ 1", so a substring match on the symbol
    flags correct copy. The affirmative-phrase guards below cannot be satisfied by a
    denial; the symbol-level checks stay in the blurb-scoped prose tests
    (test_narrative_mode / test_orion_framing) where no such negation appears.
    """
    low = _all_text(rendered).lower()
    for phrase in (
        "achieves net", "net gain achieved", "reaches net energy",
        "reaches net gain", "crosses unity", "will reach unity",
        "net electricity is confirmed", "net energy is confirmed",
        "proves the device",
    ):
        assert phrase not in low, f"rendered page overclaims net gain: {phrase!r}"
