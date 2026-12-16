"""Phase F — dead code, layering, residue, and polish guards (rendered / AST / grep).

Backed by ``scripts/dead_code_audit.py``, ``name_audit.py``, ``dead_constants_audit.py`` and
``dead_blurbs_audit.py`` so the same tools produce the numbers in docs/gates/phase-f.md.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
import warnings
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import dead_blurbs_audit  # noqa: E402
import dead_code_audit  # noqa: E402
import dead_constants_audit  # noqa: E402
import name_audit  # noqa: E402


def _tracked(*globs: str) -> list[Path]:
    out = subprocess.run(["git", "ls-files", *globs], cwd=REPO, capture_output=True, text=True).stdout.split()
    return [REPO / p for p in out if (REPO / p).exists()]


# ── Dead machinery ───────────────────────────────────────────────────────────
# Test-only definitions retained ON PURPOSE: spec-gate reference implementations / tested
# helpers with their own physics tests (Helion Steps 2–10 gates, PWR thermal-hydraulics,
# efficiency Eq I.2.5, cold-recovery guardrail). They have no production caller; deleting
# them would delete the only executable check of those spec equations.
_DEAD_HELPERS_OF_TEST_ONLY = {
    "physics.helion.compression._x_s_sq",
    "physics.helion.gain.ColdRecoveryBaseline",
    "physics.thermal_hydraulics._fuel_surface_temp",
    "physics.thermal_hydraulics._k_fuel_phonon_term",
}


def test_no_unreachable_modules_and_no_function_dead_machinery() -> None:
    a = dead_code_audit.analyse()
    assert a["unreachable"] == [], f"production modules unreachable from app.py: {a['unreachable']}"
    dead = {f"{m}.{n}" for m, n, _, _ in a["result"]["dead"]}
    assert dead == _DEAD_HELPERS_OF_TEST_ONLY, f"new function-dead code: {sorted(dead - _DEAD_HELPERS_OF_TEST_ONLY)}"


def test_deleted_lifetime_multi_pulse_breeding_machinery_is_gone() -> None:
    for gone in (
        "physics/helion/lifetime.py", "physics/helion/multi_pulse.py", "physics/helion/breeding.py",
        "physics/helion/fuel_cycle.py", "solvers/helion_zoom.py", "solvers/zoom.py",
        "physics/msr/load_follow.py", "ui/helion_ghost.py", "ui/physics_docs.py",
        "ui/helion_cadence_sweep.py", "ui/helion_system_power.py", "ui/helion_eta_dec_sweep.py",
    ):
        assert not (REPO / gone).exists(), f"{gone} should have been deleted in Phase F"
    import sim_runner

    for name in ("run_mode_b", "run_mode_c", "run_simulation", "save_run_hdf5", "load_run_hdf5"):
        assert not hasattr(sim_runner, name)
    assert [m.name for m in sim_runner.HelionRunMode] == ["SINGLE_PULSE"]


def test_no_dead_constants_and_no_dead_blurb_keys() -> None:
    assert dead_constants_audit.analyse()["dead"] == []
    dead, _ = dead_blurbs_audit.analyse()
    assert dead == []


def test_every_literal_blurb_key_used_by_production_exists() -> None:
    """The converse of the dead-key audit: a deleted/misspelt key silently loses its help text."""
    sys.path.insert(0, str(REPO))
    from ui.info_blurbs import BLURBS

    missing: list[str] = []
    for p in _tracked("ui/*.py"):
        if p.name == "info_blurbs.py":
            continue
        for n in ast.walk(ast.parse(p.read_text())):
            if not isinstance(n, ast.Call):
                continue
            fn = n.func.id if isinstance(n.func, ast.Name) else getattr(n.func, "attr", "")
            key = None
            if fn == "blurb" and n.args and isinstance(n.args[0], ast.Constant):
                key = n.args[0].value
            elif fn == "render_chart_title":
                if len(n.args) >= 2 and isinstance(n.args[1], ast.Constant):
                    key = n.args[1].value
                for kw in n.keywords:
                    if kw.arg == "blurb_key" and isinstance(kw.value, ast.Constant):
                        key = kw.value.value
            if isinstance(key, str) and key not in BLURBS:
                missing.append(f"{p.name}:{n.lineno}:{key}")
    assert not missing, missing


# ── Layering & latent errors ─────────────────────────────────────────────────
@pytest.mark.parametrize("pkg", ["physics", "solvers", "models", "cache", "scenarios"])
def test_lower_layers_never_import_ui(pkg: str) -> None:
    for p in _tracked(f"{pkg}/*.py", f"{pkg}/**/*.py"):
        for n in ast.walk(ast.parse(p.read_text())):
            mods = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in getattr(n, "names", [])] if isinstance(n, ast.Import) else []
            assert not any(m == "ui" or m.startswith("ui.") for m in mods), f"{p} imports ui"


def test_sim_runner_and_config_do_not_import_ui() -> None:
    for name in ("sim_runner.py", "config.py"):
        tree = ast.parse((REPO / name).read_text())
        for n in ast.walk(tree):
            mods = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names] if isinstance(n, ast.Import) else []
            assert not any(m == "ui" or m.startswith("ui.") for m in mods), f"{name} imports ui"


def test_no_latent_name_errors_and_no_unused_imports_in_production() -> None:
    r = name_audit.audit_repo()
    assert r["undefined"] == [], r["undefined"]
    assert r["unused_imports"] == [], r["unused_imports"]


# ── Lifetime grep: every remaining hit is justified ─────────────────────────
_LIFETIME_OK = re.compile(
    r"prompt_neutron_lifetime|prompt neutron generation|neutron generation time|"
    r"pulse lifetime|capacitor|lifetime budget|Lifetime budget|"
    r"cut|excised|deleted|removed|Phase F|Phase 6|no live|historical|"
    r"component-life|Tokamak lifetime|lifetime KPI|life used|lifetime used",
    re.I,
)


def test_remaining_lifetime_hits_are_historical_physical_or_intentional() -> None:
    bad: list[str] = []
    for p in _tracked("*.py"):
        if p.parts[len(REPO.parts)] in ("tests", "scripts"):
            continue
        for i, line in enumerate(p.read_text().splitlines(), 1):
            if re.search(r"lifetime", line, re.I) and not _LIFETIME_OK.search(line):
                bad.append(f"{p.relative_to(REPO)}:{i}: {line.strip()[:90]}")
    assert not bad, "unexplained 'lifetime' hits:\n" + "\n".join(bad)


def test_no_live_transient_lifetime_or_tab_wording() -> None:
    needles = ("Transient/Lifetime", "Lifetime scale", "lifetime mode", "Lifetime tab", "Pulse tab")
    for p in _tracked("ui/*.py", "app.py"):
        text = p.read_text()
        for needle in needles:
            assert needle not in text, f"{needle!r} still in {p.name}"
    from ui.equations_guide import REACTOR_EQUATIONS

    for groups in REACTOR_EQUATIONS.values():
        for _, entries in groups:
            for d in entries:
                blob = f"{d.name} {d.does} {d.affects} {d.why}"
                assert not re.search(r"\btabs?\b", blob), f"stale 'tab' wording in {d.label}"


# ── D5 / D6 / D7 / D8 ────────────────────────────────────────────────────────
def test_app_does_not_reload_config_every_rerun() -> None:
    tree = ast.parse((REPO / "app.py").read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) == "reload"]
    assert calls == []


def test_requirements_header_and_dependencies_are_honest() -> None:
    req = (REPO / "requirements.txt").read_text()
    py = (REPO / "pyproject.toml").read_text()
    assert ">=3.10" in req and 'requires-python = ">=3.10"' in py
    for dead_dep in ("h5py", "numba", "pandas", "sqlalchemy"):
        assert not re.search(rf"^\s*{dead_dep}\b", req, re.I | re.M), dead_dep
        assert dead_dep not in py.split("[tool.pytest")[0].lower().replace("# ", ""), dead_dep
    for p in _tracked("*.py"):
        assert not re.search(r"^\s*(import|from)\s+(h5py|numba)\b", p.read_text(), re.M), p
    assert "events*" not in py  # stale package entry (no events/ package exists)
    assert not (REPO / "events").exists()


def test_bosch_hale_advisory_is_still_raised_and_the_filter_is_scoped() -> None:
    """D7: the out-of-range advisory still fires (pytest.warns overrides the ini filter), and
    the filter is limited to that one message + module so any NEW warning stays visible."""
    from physics.helion import reactivity as rx

    with pytest.warns(UserWarning, match=r"outside validated range"):
        rx.sigma_v_dd_n(500.0)
    ini = (REPO / "pyproject.toml").read_text()
    filters = re.findall(r'^\s*"(ignore[^"]*)"', ini, re.M)
    assert len(filters) == 1 and "physics.helion.reactivity" in filters[0] and "validated range" in filters[0]
    assert "xfail_strict = true" in ini
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("default")
        warnings.warn("some other brand-new warning", UserWarning)
    assert len(w) == 1


def test_remaining_xfails_are_strict() -> None:
    for p in _tracked("tests/**/*.py", "tests/*.py"):
        text = p.read_text()
        for m in re.finditer(r"pytest\.mark\.xfail\((.*?)\)\n", text, re.S):
            assert "strict=True" in m.group(1), f"non-strict xfail in {p.name}"
