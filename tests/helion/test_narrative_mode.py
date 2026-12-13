"""Honest-framing + wiring guard for the Phase E Helion Lackner exhibit.

The Helion UI is one Lackner exhibit (question → ledger → faithful vs favorable →
levers → gap → conclusion). This module extends the standing prose-regression
discipline to the exhibit blurbs and orchestration:

  * exhibit blurbs exist and are non-empty;
  * emitted prose is conditional and NEVER claims net gain;
  * honest "not a verdict" framing and Lackner dispute are named;
  * orchestration functions exist (including lever persistence).

If any assertion fails, the framing has drifted toward a fusion-gain claim or a
required exhibit piece has gone missing — fix the drift, never weaken the assertion.
"""

from __future__ import annotations

import ui.helion_panel as hp
import ui.helion_sections as hs
from ui.info_blurbs import blurb

_EXHIBIT_KEYS = (
    "helion_intro",
    "helion_beat_critique",
    "helion_beat_rebuttals",
    "helion_beat_why_0d",
)


def _all_exhibit_prose() -> str:
    return "\n".join(blurb(k) for k in _EXHIBIT_KEYS).lower()


def test_all_exhibit_blurbs_present_and_nonempty() -> None:
    for key in _EXHIBIT_KEYS:
        text = blurb(key)
        assert text and text.strip(), f"missing/empty exhibit blurb: {key}"


def test_exhibit_prose_is_conditional_and_never_claims_net_gain() -> None:
    low = _all_exhibit_prose()
    assert "if" in low
    forbidden = [
        "q_eng >= 1", "q_eng ≥ 1",
        "reaches net energy", "reaches net gain", "reaches q_eng = 1",
        "achieves net", "net gain achieved", "net energy is confirmed",
        "will reach unity", "crosses unity", "proves the device",
    ]
    for phrase in forbidden:
        assert phrase not in low, f"exhibit prose overclaims net gain: {phrase!r}"


def test_exhibit_keeps_honest_device_framing_and_names_dispute() -> None:
    low = _all_exhibit_prose()
    assert "lackner" in low
    assert "verdict" in low
    assert "orders of magnitude" in low or "1000" in low


def test_rebuttals_copy_is_explicitly_conditional() -> None:
    low = blurb("helion_beat_rebuttals").lower()
    assert "if" in low
    assert "never" in low and "prediction" in low
    # Phase E: no dangling repeat-pulse / Mode-C leakage in live exhibit blurbs.
    assert "repeat-this-pulse" not in low
    assert "mode c" not in low


def test_exhibit_blurbs_scrub_internal_r7_leakage() -> None:
    low = _all_exhibit_prose()
    for tag in ("r7a", "r7b", "r7c", "faithfulhelionspec", "heliontwomodespec", "mode c"):
        assert tag not in low, f"internal tag leaked into exhibit blurb: {tag}"


def test_narrative_orchestration_functions_present() -> None:
    for fn in (
        "render_helion_narrative",
        "render_helion_narrative_sidebar",
        "_ensure_faithful_snapshot",
        "persist_helion_levers",
        "restore_helion_levers",
        "compute_polaris_snapshot",
    ):
        assert hasattr(hs, fn), f"missing exhibit function: {fn}"
    assert callable(hp.render_helion_panel)


def test_phase_blurbs_present() -> None:
    for key in (
        "helion_phase_formation",
        "helion_phase_compression",
        "helion_phase_burn",
        "helion_phase_expansion",
        "helion_phase_recovery",
        "helion_density_anchor",
    ):
        text = blurb(key)
        assert text and text.strip(), f"missing/empty Phase 7 blurb: {key}"
