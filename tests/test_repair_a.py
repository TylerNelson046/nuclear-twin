# tests/test_repair_a.py — Phase A failing-first gates (RRepair.md).
#
# These tests exercise real production paths. They must fail on 51e0836 and
# pass only after the Phase A production fixes land.

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest

pytest.importorskip("streamlit.testing.v1")

from conftest import make_app_test
from ui.reactor_selector import REACTOR_MSR, REACTOR_PWR


def _ss_get(at, key, default=None):
    if key in at.session_state:
        return at.session_state[key]
    return default


def _markdown_body(at) -> str:
    return "\n".join(getattr(m, "value", "") or "" for m in at.markdown)


def _kpi_grid_html(at) -> str:
    parts = [
        getattr(m, "value", "") or ""
        for m in at.markdown
        if "kl-card" in (getattr(m, "value", "") or "")
    ]
    return "\n".join(parts)


def _visible_card_html(card_html: str) -> str:
    """Strip hover-tip content so assertions hit rendered card body, not tooltips."""
    return re.sub(r'<span class="kl-hover-tip">.*?</span>', "", card_html, flags=re.S)


# ── A1 / A2 — scenario cache fingerprint must include decay physics ───────────


def test_decay_heat_coefficient_change_changes_scenario_fingerprint(monkeypatch):
    """
    Changing DECAY_HEAT_A must change the scenario cache fingerprint.

    On 51e0836 the fingerprint omits decay coefficients/formula version, so stale
    SBO disk cache (≈544.65/539.38 °C) can survive physics changes.
    """
    import config
    from cache.scenarios import _fingerprint

    fp_before = _fingerprint()
    monkeypatch.setattr(
        config,
        "DECAY_HEAT_A",
        np.array([0.0993, 0.02655, 0.0027], dtype=float),
    )
    fp_after = _fingerprint()
    assert fp_before != fp_after, (
        "scenario fingerprint ignored DECAY_HEAT_A change "
        f"(both={fp_before!r})"
    )


def test_decay_heat_formula_version_change_changes_scenario_fingerprint(monkeypatch):
    """A deliberate physics/cache version bump must invalidate scenario cache keys."""
    import config
    from cache.scenarios import _fingerprint

    fp_before = _fingerprint()
    # Production fix introduces SCENARIO_PHYSICS_VERSION (or equivalent). If the
    # attribute is missing on old code, setattr still creates it on the module —
    # but old _fingerprint will not read it, so fp_before == fp_after (fail).
    monkeypatch.setattr(config, "SCENARIO_PHYSICS_VERSION", "repair-a-test-bump", raising=False)
    fp_after = _fingerprint()
    assert fp_before != fp_after, (
        "scenario fingerprint ignored SCENARIO_PHYSICS_VERSION change "
        f"(both={fp_before!r})"
    )


def test_a1_evidence_stale_vs_fresh_sbo_recorded_in_gate_doc():
    """
    A1 gate doc must permanently record the audit stale vs fresh SBO temps.

    The live ``cache/scenario_data/`` tree is gitignored and may be recomputed
    after A2; the numbers that proved the defect live in docs/gates/repair-a.md.
    """
    gate = Path(__file__).resolve().parents[1] / "docs" / "gates" / "repair-a.md"
    text = gate.read_text()
    assert "544.65" in text or "544.6488" in text
    assert "539.38" in text or "539.3829" in text
    assert "513.50" in text or "513.5037" in text
    assert "509.05" in text or "509.0549" in text
    assert "a4da3b54f3ccfb2a" in text


# ── A1 / A3 — homepage HTML integrity ─────────────────────────────────────────


def test_homepage_pwr_and_frc_cards_have_no_blank_line_inside_html():
    """
    PWR/FRC cards must not interpolate an empty line into indented HTML.

    Blank lines inside the HTML block make Streamlit markdown render raw
    <p class="home-reactor-meta"> text.
    """
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = "home"
    at.run()
    assert not at.exception

    cards = {
        "PWR": None,
        "FRC": None,
    }
    for m in at.markdown:
        v = getattr(m, "value", "") or ""
        if "home-reactor-card" not in v:
            continue
        if "Pressurized Water Reactor" in v:
            cards["PWR"] = v
        if "Field-Reversed Configuration" in v:
            cards["FRC"] = v

    assert cards["PWR"], "PWR homepage card markdown missing"
    assert cards["FRC"], "FRC homepage card markdown missing"
    for name, html in cards.items():
        blank_idxs = [i for i, line in enumerate(html.splitlines()) if line.strip() == ""]
        assert not blank_idxs, (
            f"{name} card HTML has blank line(s) at {blank_idxs}; "
            f"this breaks markdown HTML and can render raw tags:\n{html!r}"
        )
        # Phase H: a card is exactly the family name + one line — no meta lines.
        assert "home-reactor-meta" not in html
        assert html.count('class="home-reactor-name"') == 1
        assert html.count('class="home-reactor-desc"') == 1


def test_homepage_msr_subtitle_is_not_a_title_duplicate():
    """MSR card's one line must be distinct from the title, not a near-repeat of it."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = "home"
    at.run()
    assert not at.exception

    msr_html = next(
        (
            getattr(m, "value", "") or ""
            for m in at.markdown
            if "Molten Salt Reactor" in (getattr(m, "value", "") or "")
            and "home-reactor-card" in (getattr(m, "value", "") or "")
        ),
        "",
    )
    assert msr_html, "MSR homepage card missing"
    metas = re.findall(
        r'class="home-reactor-desc">(.*?)</p>',
        msr_html,
        flags=re.S,
    )
    assert metas, "MSR card has no description line"
    title_dup = re.compile(r"molten[\s\-]*salt[\s\-]*reactor", re.I)
    offenders = [m for m in metas if title_dup.search(m)]
    assert not offenders, (
        "MSR subtitle duplicates the card title (Molten Salt Reactor): "
        f"{offenders!r}"
    )


def test_homepage_all_four_cards_render_required_fields():
    """All four cards expose title + the one-line description (Phase H); PWR power is read live."""
    from physics import constants as PC

    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = "home"
    at.run()
    assert not at.exception

    expected = {
        "Pressurized Water Reactor": (f"{PC.rated_thermal_power_MWth:,.0f} MWth", "SCRAM"),
        "Molten Salt Reactor": ("circulates", "thorium"),
        "Tokamak (Magnetic Fusion)": ("ITER", "0D"),
        "Field-Reversed Configuration": ("Helion-class", "break even"),
    }
    found = {}
    for m in at.markdown:
        v = getattr(m, "value", "") or ""
        if "home-reactor-card" not in v:
            continue
        for title, needles in expected.items():
            if title in v:
                found[title] = v
                for needle in needles:
                    assert needle in v, f"{title} card missing {needle!r}"
                assert "home-reactor-desc" in v
    assert set(found) == set(expected)


# ── A1 / A4 — compact KPI honesty footers ─────────────────────────────────────


def test_compact_kpi_grid_does_not_suppress_honesty_footers():
    """
    Compact operating-snapshot grid must still show honesty-critical footers.

    Pressurizer 'passive / display-only' must appear in the visible footer node
    (kl-desc), not only inside a hover tip.
    """
    from streamlit.testing.v1 import AppTest

    def _script() -> None:
        import streamlit as st
        from ui.kpi_card import KPICard as K, render_kpi_grid as grid

        cards = [
            K(
                "Pressurizer pressure",
                15.51,
                "MPa",
                limit=17.2,
                warning_threshold=16.5,
                direction="lower_is_safer",
                description=(
                    "Pressurizer readout (passive / display-only) — follows coolant "
                    "average; anchored 15.51 MPa at rated T. Not a hydraulics solve."
                ),
                help_key="primary_pressure",
            ),
            K(
                "Fuel centerline (approx)",
                650.0,
                "°C",
                limit=2800.0,
                warning_threshold=2500.0,
                direction="lower_is_safer",
                description=(
                    "Radial-profile extension of Eq I.1.4a "
                    "(not an ODE state; pellet-average is the twin node)"
                ),
            ),
            K(
                "Xenon worth",
                -2500.0,
                "pcm",
                limit=-5000.0,
                warning_threshold=-2800.0,
                direction="higher_is_safer",
                description=(
                    "Xe-135 reactivity from the ODE ledger (Eq I.1.5c). "
                    "Post-shutdown peak ≈ −4754 pcm."
                ),
            ),
        ]
        grid(cards, cols_desktop=4, compact=True)
        st.write("done")

    at = AppTest.from_function(_script, default_timeout=60)
    at.run()
    assert not at.exception
    html = _kpi_grid_html(at)
    assert html, "compact KPI grid produced no card HTML"
    visible = _visible_card_html(html)
    assert "kl-footer" in visible
    assert "passive" in visible.lower()
    assert "display-only" in visible.lower() or "display only" in visible.lower()
    assert "Radial-profile extension" in visible or "APPROXIMATION" in visible
    assert "Xe-135" in visible or "4754" in visible


def test_pwr_live_pressurizer_footer_visible_not_tooltip_only():
    """Live PWR page: pressurizer passive note must be in kl-desc, not tip-only."""
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.session_state["scenario_cache"] = {}
    at.run()
    assert not at.exception

    html = _kpi_grid_html(at)
    assert "Pressurizer" in html
    m = re.search(
        r'<div class="kl-card[^"]*">[^<]*<div class="kl-header">.*?Pressurizer.*?</div>\s*</div>',
        html,
        flags=re.S,
    )
    # Fallback: take the card block containing Pressurizer.
    if not m:
        parts = html.split('<div class="kl-card')
        card = next((p for p in parts if "Pressurizer" in p), "")
        assert card, "Pressurizer card not found"
        card_html = '<div class="kl-card' + card
    else:
        card_html = m.group(0)

    visible = _visible_card_html(card_html)
    assert "kl-footer" in visible, "compact mode suppressed pressurizer footer"
    assert "passive" in visible.lower(), "passive note missing from visible footer"
    # Tooltip-only must not be the sole carrier.
    tip_only = re.search(
        r'<span class="kl-hover-tip">[^<]*passive[^<]*</span>',
        card_html,
        flags=re.I,
    )
    assert tip_only is None or "passive" in visible.lower()


# ── A1 / A5 — switch state + failed solve integrity ───────────────────────────


def test_sbo_msr_pwr_does_not_leave_scenario_under_operating_snapshot():
    """
    SBO → MSR → PWR must not plot a scenario trajectory under 'Operating snapshot'.

    On 51e0836, leaving PWR clears active_scenario_key but keeps last_transient_sol,
    so returning shows the 3600 s SBO solution labelled as an ordinary snapshot.
    """
    at = make_app_test(default_timeout=600)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.run()
    assert not at.exception

    at.button(key="btn_scenario_sbo").click().run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "sbo"
    sol = _ss_get(at, "last_transient_sol")
    assert sol is not None
    assert float(sol.t[-1]) == pytest.approx(3600.0)

    at.session_state["active_reactor"] = REACTOR_MSR
    at.session_state["app_view"] = REACTOR_MSR
    at.run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") is None

    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["app_view"] = REACTOR_PWR
    at.run()
    assert not at.exception

    body = _markdown_body(at)
    active = _ss_get(at, "active_scenario_key")
    sol_back = _ss_get(at, "last_transient_sol")
    meta = _ss_get(at, "last_transient_meta") or {}

    # Either the derived scenario state was fully cleared, or it is preserved
    # with an explicit transient end-state label — never a silent mix.
    if active == "sbo" or meta.get("is_scenario_end_state"):
        assert "Transient end-state" in body
        assert "Operating snapshot" not in body
    else:
        assert "Operating snapshot" in body
        # Must not still be plotting the 3600 s SBO trajectory as ordinary.
        if sol_back is not None:
            assert float(sol_back.t[-1]) != pytest.approx(3600.0, abs=1.0)
        assert "0–3600" not in body and "0-3600" not in body


def test_failed_scenario_load_does_not_leave_previous_solution_looking_current():
    """
    A forced scenario failure must not leave the prior solution looking current,
    and must not render raw local paths in the user-visible error.
    """
    at = make_app_test(default_timeout=600)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.run()
    assert not at.exception

    at.button(key="btn_scenario_scram").click().run()
    assert not at.exception
    assert _ss_get(at, "active_scenario_key") == "scram"
    prior_sol = _ss_get(at, "last_transient_sol")
    assert prior_sol is not None

    boom = RuntimeError("scenario boom at /Users/kingkahuna/NUCLEARTWIN/secret_solver.py:99")
    with patch("ui.transient.get_cached_scenario", side_effect=boom):
        at.session_state["pending_scenario"] = "sbo"
        at.session_state["active_scenario_key"] = None
        at.run()

    assert not at.exception
    body = _markdown_body(at)
    err_text = " ".join(getattr(e, "value", "") or "" for e in at.error)
    combined = body + "\n" + err_text

    from ui.transient import USER_SAFE_SOLVE_FAILURE

    assert USER_SAFE_SOLVE_FAILURE in combined or "failed" in combined.lower()
    assert "/Users/kingkahuna" not in combined
    assert "secret_solver.py" not in combined
    assert "scenario boom" not in combined

    active = _ss_get(at, "active_scenario_key")
    sol = _ss_get(at, "last_transient_sol")
    meta = _ss_get(at, "last_transient_meta") or {}

    # Previous SCRAM must not remain labelled as the current ordinary snapshot.
    if sol is prior_sol or (sol is not None and meta.get("is_scenario_end_state")):
        assert "Operating snapshot" not in body or meta.get("solve_failed") is True
        assert (
            "failed" in body.lower()
            or "stale" in body.lower()
            or "unavailable" in body.lower()
            or meta.get("solve_failed") is True
            or sol is None
        )
    else:
        # Cleared / replaced path — also acceptable.
        assert active != "scram" or sol is None


# ── A2 — physics-versioned cache invalidation ─────────────────────────────────


def test_a2_temp_cache_invalidates_when_physics_version_changes(tmp_path, monkeypatch):
    """Changing SCENARIO_PHYSICS_VERSION must invalidate a previously valid temp cache."""
    import json

    import config
    import cache.scenarios as cs
    from scenarios.library import SCENARIOS

    monkeypatch.setattr(cs, "_CACHE_DIR", tmp_path)
    monkeypatch.setattr(cs, "_MANIFEST_PATH", tmp_path / "manifest.json")

    # Minimal on-disk stubs for every registered scenario + matching manifest.
    for key in SCENARIOS:
        np.savez_compressed(
            tmp_path / f"{key}.npz",
            t=np.array([0.0, 1.0]),
            y=np.zeros((13, 2)),
            rho_bias=0.0,
            mdot=float(config.MDOT_RATED),
            B_ppm=float(config.B_BOC),
            rod_worth_dk_k=0.0,
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {"fingerprint": cs._fingerprint(), "scenarios": list(SCENARIOS.keys())},
            indent=2,
        )
    )
    assert cs._disk_cache_valid()

    monkeypatch.setattr(config, "SCENARIO_PHYSICS_VERSION", "repair-a-test-bump")
    assert not cs._disk_cache_valid()


def test_a2_old_fingerprint_manifest_with_stale_sbo_is_rejected(tmp_path, monkeypatch):
    """
    A disk cache stamped with the pre-A2 fingerprint and stale SBO temps
    (544.65 / 539.38 °C) must not validate; fresh ODE physics remains ~513.50 / 509.05.
    """
    import json

    import config
    import cache.scenarios as cs
    from scenarios.library import SCENARIOS

    monkeypatch.setattr(cs, "_CACHE_DIR", tmp_path)
    monkeypatch.setattr(cs, "_MANIFEST_PATH", tmp_path / "manifest.json")

    # Stale SBO end-state as recorded at A1 against 51e0836.
    y_sbo = np.zeros((13, 2))
    y_sbo[7, -1] = 544.6487877823004
    y_sbo[8, -1] = 539.3829349278533
    for key in SCENARIOS:
        y = y_sbo if key == "sbo" else np.zeros((13, 2))
        np.savez_compressed(
            tmp_path / f"{key}.npz",
            t=np.array([0.0, 3600.0 if key == "sbo" else 1.0]),
            y=y,
            rho_bias=0.0,
            mdot=float(config.MDOT_RATED),
            B_ppm=float(config.B_BOC),
            rod_worth_dk_k=0.0,
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "fingerprint": "a4da3b54f3ccfb2a",  # pre-A2 fingerprint from audit
                "scenarios": list(SCENARIOS.keys()),
            },
            indent=2,
        )
    )
    assert cs._fingerprint() != "a4da3b54f3ccfb2a"
    assert not cs._disk_cache_valid()

    # Stale artifact remains on disk but must not be treated as a cache hit.
    stale = np.load(tmp_path / "sbo.npz")
    assert float(stale["y"][7, -1]) == pytest.approx(544.65, abs=0.05)

    fresh = cs._run_scenario_ode("sbo")
    assert float(fresh.sol.y[7, -1]) == pytest.approx(513.50, abs=0.05)
    assert float(fresh.sol.y[8, -1]) == pytest.approx(509.05, abs=0.05)
    assert not fresh.from_cache


# ── A.6 — independent audit residuals ─────────────────────────────────────────


def test_a6_cp_fuel_change_changes_scenario_fingerprint(monkeypatch):
    """CP_FUEL enters the thermal ODE — fingerprint must include it."""
    import config
    from cache.scenarios import _fingerprint

    fp_before = _fingerprint()
    monkeypatch.setattr(config, "CP_FUEL", float(config.CP_FUEL) * 1.07)
    assert _fingerprint() != fp_before, (
        "scenario fingerprint ignored CP_FUEL change"
    )


def test_a6_beta_groups_change_changes_scenario_fingerprint(monkeypatch):
    """Keepin BETA_GROUPS shape kinetics — fingerprint must include them."""
    import config
    from cache.scenarios import _fingerprint

    fp_before = _fingerprint()
    monkeypatch.setattr(
        config,
        "BETA_GROUPS",
        np.asarray(config.BETA_GROUPS, dtype=float) * 1.03,
    )
    assert _fingerprint() != fp_before, (
        "scenario fingerprint ignored BETA_GROUPS change"
    )


def test_a6_fingerprint_sources_include_config_cache_and_pwr_models():
    """Source hash must cover config, cache, and every PWR model used by scenarios."""
    from cache.scenarios import _FINGERPRINT_SOURCE_FILES

    names = {p.name for p in _FINGERPRINT_SOURCE_FILES}
    required = {
        "config.py",
        "scenarios.py",  # cache/scenarios.py
        "constants.py",  # physics/constants.py (A.6.5)
        "kinetics.py",
        "xenon.py",
        "samarium.py",
        "rods.py",
        "thermal.py",
        "short_scale.py",
        "library.py",
        "thermal_hydraulics.py",
    }
    missing = sorted(required - names)
    assert not missing, f"fingerprint source list missing: {missing}"


def test_a6_kinetics_source_bytes_change_invalidates_fingerprint(tmp_path, monkeypatch):
    """Altering models/pwr/kinetics.py bytes must change the scenario fingerprint."""
    import cache.scenarios as cs

    kin_paths = [p for p in cs._FINGERPRINT_SOURCE_FILES if p.name == "kinetics.py"]
    assert kin_paths, "kinetics.py not in _FINGERPRINT_SOURCE_FILES"
    kin = kin_paths[0]
    alt = tmp_path / "kinetics.py"
    alt.write_bytes(kin.read_bytes() + b"\n# repair-a.6 fingerprint bump\n")
    new_files = tuple(
        alt if p.name == "kinetics.py" else p for p in cs._FINGERPRINT_SOURCE_FILES
    )
    fp_before = cs._fingerprint()
    monkeypatch.setattr(cs, "_FINGERPRINT_SOURCE_FILES", new_files)
    assert cs._fingerprint() != fp_before


def test_a65_physics_constants_fuel_temp_ref_bytes_invalidate_fingerprint(
    tmp_path, monkeypatch,
):
    """
    A.6.5: changing physics/constants.py bytes for fuel_temp_ref_C (T_FUEL_REF
    source) must invalidate the scenario cache fingerprint.
    """
    import cache.scenarios as cs

    const_paths = [
        p for p in cs._FINGERPRINT_SOURCE_FILES
        if p.name == "constants.py" and "physics" in p.parts
    ]
    assert const_paths, "physics/constants.py not in _FINGERPRINT_SOURCE_FILES"
    src = const_paths[0]
    text = src.read_text()
    assert "fuel_temp_ref_C" in text
    # Mutate only the cold Doppler reference literal (293.0 → 294.0).
    assert "fuel_temp_ref_C: float = 293.0" in text
    alt = tmp_path / "constants.py"
    alt.write_text(text.replace(
        "fuel_temp_ref_C: float = 293.0",
        "fuel_temp_ref_C: float = 294.0",
        1,
    ))
    new_files = tuple(
        alt if (p.name == "constants.py" and "physics" in p.parts) else p
        for p in cs._FINGERPRINT_SOURCE_FILES
    )
    fp_before = cs._fingerprint()
    monkeypatch.setattr(cs, "_FINGERPRINT_SOURCE_FILES", new_files)
    assert cs._fingerprint() != fp_before, (
        "scenario fingerprint ignored physics/constants.py fuel_temp_ref_C change"
    )


@pytest.mark.parametrize(
    "exc_text",
    [
        "scenario boom at /Users/kingkahuna/NUCLEARTWIN/secret_solver.py:99",
        "fail reading /home/ubuntu/proj/models/pwr/kinetics.py",
        "cannot open /tmp/agent-tools/xyz.npz",
        "ImportError: /opt/miniconda3/lib/python3.13/site-packages/foo.so",
        r"WindowsPath boom at C:\Users\tyler\NUCLEARTWIN\secret.py:12",
        r"fail D:\build\cache\scenarios.py line 40",
    ],
)
def test_a6_user_facing_solve_error_is_generic_for_path_variants(exc_text):
    """
    User-facing solve errors must be a generic message — no path fragments,
    no exception text. Full details stay in developer logs only (A.6).
    """
    from ui.transient import USER_SAFE_SOLVE_FAILURE, _user_safe_error

    out = _user_safe_error(RuntimeError(exc_text))
    assert out == USER_SAFE_SOLVE_FAILURE
    for leak in (
        "/Users",
        "/home",
        "/tmp",
        "/opt",
        "C:\\",
        "D:\\",
        "secret_solver",
        "secret.py",
        "kinetics.py",
        "xyz.npz",
        "site-packages",
        "kingkahuna",
        "tyler",
        "NUCLEARTWIN",
    ):
        assert leak.lower() not in out.lower(), f"leaked {leak!r} in {out!r}"


def test_a6_live_forced_failure_shows_only_generic_message():
    """AppTest path: forced scenario failure must not echo exception/path text."""
    from ui.transient import USER_SAFE_SOLVE_FAILURE

    at = make_app_test(default_timeout=600)
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.session_state["pwr_view_mode"] = "snapshot"
    at.run()
    assert not at.exception
    at.button(key="btn_scenario_scram").click().run()

    boom = RuntimeError(
        "scenario boom at /Users/kingkahuna/NUCLEARTWIN/secret_solver.py:99"
    )
    with patch("ui.transient.get_cached_scenario", side_effect=boom):
        at.session_state["pending_scenario"] = "sbo"
        at.session_state["active_scenario_key"] = None
        at.run()

    err_text = " ".join(getattr(e, "value", "") or "" for e in at.error)
    assert USER_SAFE_SOLVE_FAILURE in err_text
    assert "secret_solver" not in err_text
    assert "/Users" not in err_text
    assert "scenario boom" not in err_text


def test_a6_family_switch_clears_pwr_solve_failed():
    """Leaving PWR must clear pwr_solve_failed so it cannot leak onto other pages."""
    from streamlit.testing.v1 import AppTest

    def _script() -> None:
        import streamlit as st
        from ui.app_sections import _clear_pwr_transient_overlay as clear

        st.session_state["pwr_solve_failed"] = "scenario_load_failed"
        st.session_state["last_transient_sol"] = object()
        clear()
        st.markdown(
            "cleared"
            if "pwr_solve_failed" not in st.session_state
            else f"kept:{st.session_state['pwr_solve_failed']}"
        )

    at = AppTest.from_function(_script, default_timeout=60)
    at.run()
    assert not at.exception
    joined = " ".join(getattr(e, "value", "") or "" for e in at.markdown)
    assert "cleared" in joined
    assert "kept:" not in joined


def test_a6_centerline_has_no_bare_silent_exception():
    """Centerline path must not use a bare `except Exception:` swallow."""
    import inspect
    import ui.transient as tr

    src = inspect.getsource(tr.render_transient_tab)
    # The silent swallow was: except Exception: T_centerline = nan
    assert "except Exception:\n        T_centerline" not in src.replace("\r\n", "\n")
    assert "except Exception:\n            T_centerline" not in src.replace("\r\n", "\n")
