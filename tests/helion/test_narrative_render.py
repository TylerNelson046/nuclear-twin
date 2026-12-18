"""Render-level gate for the Phase E Helion Lackner exhibit.

Drives the real render path through Streamlit's AppTest and asserts on what is
actually emitted:

  * the page renders without exception;
  * exhibit structure is ON SCREEN (question, ledger, faithful vs favorable,
    levers, gap table, conclusion);
  * calibrated density/Lawson anchor is at the headline, not only buried;
  * no cadence / recovery-approach / system-power / internal R7 leakage;
  * every KPI carries its plain-language tooltip;
  * conditional Exploration numbers are IF-badged.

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


def test_exhibit_structure_present(rendered) -> None:
    """Phase G.5 two-mode exhibit — required sections present."""
    text = _all_text(rendered)
    headers = " ".join(h.value for h in rendered.header)
    sub = " ".join(s.value for s in rendered.subheader)
    combined = f"{headers}\n{sub}\n{text}"
    for phrase in (
        "Run the pulse",
        "What would it take",
        "One pulse energy ledger",
        "Lackner-faithful versus Helion-favorable",
        "What public data cannot settle",
    ):
        assert phrase in combined, f"exhibit section missing: {phrase}"


def test_calibrated_anchor_on_screen(rendered) -> None:
    text = _all_text(rendered)
    assert "Calibrated anchor" in text, "calibrated density/Lawson anchor missing from page"


def test_no_cadence_recovery_system_power_or_r7_leakage(rendered) -> None:
    """Dead panels must not mount; user-facing copy must not leak internal tags."""
    import re

    text = _all_text(rendered)
    low = text.lower()
    for phrase in (
        "recovery approach",
        "net power vs repetition rate",
        "repeat-this-pulse",
        "r7a",
        "r7b",
        "r7c",
    ):
        assert phrase not in low, f"forbidden leakage on rendered page: {phrase!r}"
    assert re.search(r"\bmode c\b", low) is None, "Mode C leakage on rendered page"
    # Internal spec filenames must not appear in user-facing captions/markdown.
    assert "heliontwomodespec" not in low
    assert "faithfulhelionspec" not in low


def test_every_kpi_carries_a_plain_language_tooltip(rendered) -> None:
    """No bare numbers: each metric explains itself on hover."""
    bare = [m.label for m in rendered.metric if not getattr(m, "help", None)]
    assert not bare, f"metrics rendered without an explanatory tooltip: {bare}"


def test_conditional_target_column_is_if_badged() -> None:
    """§5.5 / gate §8.5 — Mode 2 live Q_eng is IF-badged (never reads as a prediction)."""

    def _script() -> None:
        import streamlit as st
        import ui.helion_panel as hp
        from ui.helion_pulse_lab import MODE_GAP

        st.session_state["helion_lab_mode"] = MODE_GAP
        hp.render_helion_panel(include_sidebar=True)

    at = AppTest.from_function(_script)
    at.run(timeout=400)
    assert not at.exception, [str(e) for e in at.exception]
    labels = [m.label for m in at.metric]
    assert any("IF" in lbl for lbl in labels), (
        "no IF-badged metric found; conditional Mode 2 numbers must be badged so they "
        f"cannot read as model outputs. labels={labels}"
    )


def test_page_never_claims_net_gain_on_screen(rendered) -> None:
    """Only unambiguously affirmative claims are forbidden here."""
    low = _all_text(rendered).lower()
    for phrase in (
        "achieves net", "net gain achieved", "reaches net energy",
        "reaches net gain", "crosses unity", "will reach unity",
        "net electricity is confirmed", "net energy is confirmed",
        "proves the device",
    ):
        assert phrase not in low, f"rendered page overclaims net gain: {phrase!r}"
