"""Render-level gate for the single-mode Helion narrative page.

The standing framing tests assert that the honest-framing copy exists and says the right
thing. They cannot see whether the new Phase 7 anatomy / calibrated-anchor / repeat-
accounting affordances ever reach a user's screen.

This module closes that gap by driving the real render path through Streamlit's AppTest
and asserting on what is actually emitted:

  * the page renders top-to-bottom without exception;
  * the Phase 7 anatomy and calibrated-anchor cues are ON SCREEN, not merely defined;
  * every KPI carries its plain-language tooltip, so no metric is a bare number;
  * conditional Exploration numbers are IF-badged (HelionTwoModeSpec §5.5, gate §8.5).

If one fails, the page has dropped a required explanation — restore the render,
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


def test_phase_7_copy_is_on_screen(rendered) -> None:
    text = _all_text(rendered)
    for phrase in (
        "Pulse anatomy",
        "Formation",
        "Compression",
        "Burn",
        "Expansion",
        "Recovery",
        "Calibrated anchor",
        "Repeat this pulse",
    ):
        assert phrase in text, f"missing Phase 7 render text: {phrase}"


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


def test_repeat_accounting_metrics_render(rendered) -> None:
    labels = [m.label for m in rendered.metric]
    for label in (
        "Pulses / year",
        "Average recovered power",
        "Average wall-plug net",
        "³He balance after horizon",
    ):
        assert label in labels, f"repeat-accounting metric missing: {label}"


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
