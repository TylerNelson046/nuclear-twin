"""Honest-framing + wiring guard for the SINGLE-MODE educational Helion narrative.

The Helion UI is one guided walkthrough of the Lackner dispute (five beats), superseding
the former two-view Section radio (HelionTwoModeSpec.md UI deviation, 2026-07-07 — presentation
only, physics/gates unchanged). This module extends the standing prose-regression discipline
(test_helion_framing / test_exploration_framing / test_orion_framing) to the new narrative:

  * the five beat blurbs exist and are non-empty;
  * the emitted narrative prose is conditional and NEVER claims net gain;
  * it keeps the honest "not a verdict on the device" framing and names the dispute;
  * the new orchestration functions exist, including the pulse-anatomy and
    repeat-accounting helpers.

If any assertion fails, the single-mode framing has drifted toward a fusion-gain claim or a
required narrative beat has gone missing — fix the drift, never weaken the assertion.
"""

from __future__ import annotations

import ui.helion_panel as hp
import ui.helion_sections as hs
from ui.info_blurbs import blurb

_BEAT_KEYS = (
    "helion_intro",
    "helion_beat_tech",
    "helion_beat_critique",
    "helion_beat_0d_demo",
    "helion_beat_rebuttals",
    "helion_beat_why_0d",
)


def _all_narrative_prose() -> str:
    return "\n".join(blurb(k) for k in _BEAT_KEYS).lower()


def test_all_beat_blurbs_present_and_nonempty() -> None:
    for key in _BEAT_KEYS:
        text = blurb(key)
        assert text and text.strip(), f"missing/empty narrative blurb: {key}"


def test_narrative_prose_is_conditional_and_never_claims_net_gain() -> None:
    low = _all_narrative_prose()
    # Conditional / non-claiming framing must be present somewhere in the walkthrough.
    assert "if" in low
    # No affirmative net-gain achievement claim anywhere in the emitted narrative.
    forbidden = [
        "q_eng >= 1", "q_eng ≥ 1",
        "reaches net energy", "reaches net gain", "reaches q_eng = 1",
        "achieves net", "net gain achieved", "net energy is confirmed",
        "will reach unity", "crosses unity", "proves the device",
    ]
    for phrase in forbidden:
        assert phrase not in low, f"narrative prose overclaims net gain: {phrase!r}"


def test_narrative_keeps_honest_device_framing_and_names_dispute() -> None:
    low = _all_narrative_prose()
    # Names the dispute it teaches.
    assert "lackner" in low
    # Keeps the "not a verdict on the device" honesty (the load-bearing framing).
    assert "verdict" in low
    # The 0D-limit point is made explicitly.
    assert "orders of magnitude" in low or "1000" in low


def test_rebuttals_beat_is_explicitly_conditional() -> None:
    low = blurb("helion_beat_rebuttals").lower()
    # Levers are IF/what-if inputs, never model predictions.
    assert "if" in low
    assert "never" in low and "prediction" in low


def test_narrative_orchestration_functions_present() -> None:
    for fn in (
        "render_helion_narrative",
        "render_helion_narrative_sidebar",
        "_render_beat_tech",
        "_render_beat_critique",
        "_render_beat_0d_demo",
        "_render_beat_rebuttals",
        "_render_beat_why_0d",
        "_render_lever_rebuttal_cards",
        "_ensure_faithful_snapshot",
        "_render_pulse_anatomy",
        "_repeat_accounting_from_session",
        "_render_repeat_accounting",
    ):
        assert hasattr(hs, fn), f"missing narrative function: {fn}"
    assert callable(hp.render_helion_panel)


def test_reused_section_functions_retained() -> None:
    # The narrative reuses these; tests import them; they must not have been deleted.
    for fn in (
        "render_polaris_lackner_section",
        "compute_polaris_snapshot",
        "compute_hypothetical_snapshot",
    ):
        assert hasattr(hs, fn), f"reused section function removed: {fn}"


def test_phase_blurbs_present() -> None:
    for key in (
        "helion_phase_formation",
        "helion_phase_compression",
        "helion_phase_burn",
        "helion_phase_expansion",
        "helion_phase_recovery",
        "helion_repeat_accounting",
        "helion_density_anchor",
    ):
        text = blurb(key)
        assert text and text.strip(), f"missing/empty Phase 7 blurb: {key}"
