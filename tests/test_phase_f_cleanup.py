"""Phase F — dead code, layering, residue, and polish guards (rendered / AST / grep).

Backed by ``scripts/dead_code_audit.py``, ``name_audit.py``, ``dead_constants_audit.py`` and
``dead_blurbs_audit.py`` so the same tools produce the numbers in docs/gates/phase-f.md.
"""

from __future__ import annotations

import ast
import re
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
    """Repo ``.py`` files matching any glob — tracked ∪ untracked ∪ filesystem fallback (never vacuous)."""
    import fnmatch

    from _files import py_files

    files = [f for f in py_files() if any(fnmatch.fnmatch(f, g) for g in globs)]
    assert files, f"file discovery returned nothing for {globs}"
    return [REPO / f for f in files]


def test_file_discovery_is_not_vacuous_and_sees_untracked_files(tmp_path, monkeypatch) -> None:
    from _files import py_files

    files = py_files()
    assert len(files) > 150 and "app.py" in files and "config.py" in files
    assert "scripts/card_inventory.py" in files and "tests/test_phase_f_cleanup.py" in files
    # no-.git simulation: git unusable -> filesystem walk must still find the tree
    import _files

    monkeypatch.setattr(_files, "_git", lambda args: [])
    assert set(_files.py_files()) >= {"app.py", "config.py", "ui/kpi_card.py"}


# ── Dead machinery ───────────────────────────────────────────────────────────
# `scripts/app_graph_audit.py` resolves import/alias bindings from app.py. Bare imports, `__main__`
# guards, re-exports and name collisions earn NO credit. Anything it reports as unreachable from the
# app must be named here with a justification and the test that exercises it — otherwise it is
# deleted. (Phase F corrective pass: the earlier "4 helpers" claim was wrong; 52 were unreachable,
# 22 were deleted or moved to tests/support.py, 30 remain, all listed below.)
# Tyler waived literal Decision 7 for these 30 test-reached spec-gate references (retain, do not delete).
# Step numbers/titles are verified against FaithfulHelionSpec.md's build list; the named test file must
# contain the public name as a whole word; each "internal" must be reachable (static call/reference
# closure inside its module) from a public reference that a test names - so every retained def is
# test-reached, directly or through a gate function. NOT live: none is reachable from app.py.
_STEP_TITLES = {
    1: "State vector + equilibrium", 2: "Compression core", 3: "Split T_i, T_e", 4: "Reactivity",
    5: "Losses", 7: "Energy budget + Q_eng", 10: "Calibration pass",
}
_NON_LIVE_COMPRESSION = (
    "NON-LIVE reference: the live pulse (single_pulse.py) integrates [H-5]/[H-6] in its own RHS and never "
    "imports compression.py; no test cross-checks this module against the live pulse"
)
# (module, spec step | None, test file, test-named public defs, internals reached only through them, note)
_GATES: list[tuple[str, int | None, str, list[str], list[str], str]] = [
    ("physics.helion.calibration", 10, "tests/helion/test_calibration.py",
     ["evaluate_trenta_anchor", "evaluate_trenta_pulse_plateau", "evaluate_polaris_anchor",
      "evaluate_cygnus_mhd_agreement", "generate_calibration_report", "format_step10_gate_table",
      "format_calibration_report"],
     ["AnchorMetric", "AnchorEvaluation", "CalibrationReport", "_rel_err", "_metric", "effective_line_density"],
     "calibration vs §8 anchors; [H-11a] C_tau"),
    ("physics.helion.compression", 2, "tests/helion/test_compression.py",
     ["make_linear_ramp", "run_compression", "temperature_from_scaling", "derive_compression_state",
      "compression_ode_rhs"],
     ["_x_s_sq"], _NON_LIVE_COMPRESSION),
    ("physics.helion.energy_balance", 3, "tests/helion/test_equipartition.py",
     ["run_two_temp_relaxation"], [], "[H-9] two-temperature relaxation reference"),
    ("physics.helion.equilibrium", 1, "tests/helion/test_equilibrium.py",
     ["solve_equilibrium"], [], "[H-2]/[H-3] FRC equilibrium solve reference"),
    ("physics.helion.gain", 7, "tests/helion/test_gain.py",
     ["format_energy_accounting"], [], "[H-15] energy-accounting formatter"),
    ("physics.helion.gain", 7, "tests/helion/test_eta_circuit.py",
     ["compute_cold_recovery_baseline", "compute_cold_recovery_diagnostic"], ["ColdRecoveryBaseline"],
     "[H-15] cold-recovery guardrail"),
    ("physics.helion.reactivity", 4, "tests/helion/test_reactivity.py",
     ["sigma_v_dd_total_si"], [], "[H-12] DD total reactivity validation table"),
    ("physics.helion.single_pulse", 10, "tests/helion/test_single_pulse.py",
     ["trenta_reference_state"], [], "Trenta reference state vs §8 anchors"),
    ("physics.helion.transport", 5, "tests/helion/test_calibration.py",
     ["derive_c_tau_from_anchor"], [], "[H-11a] C_tau derived from the Trenta anchor"),
]


def _build_retained() -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for mod, step, tf, public, internal, note in _GATES:
        head = f"Step {step} ({_STEP_TITLES[step]}): {note}"
        for n in public:
            out[f"{mod}.{n}"] = (head, tf)
        for n in internal:
            out[f"{mod}.{n}"] = (head + " [internal of the gate functions above]", tf)
    out["physics.thermal_hydraulics._k_fuel_phonon_term"] = (
        "CLAUDE.md §11 guard: the SPEC k_fuel phonon term is PHYSICS UNDEFINED; raises NotImplementedError, "
        "cited by live k_fuel_W_mK",
        "tests/test_phase_f_cleanup.py",  # exercised by test_k_fuel_phonon_guard_raises below
    )
    return out


_RETAINED_SPEC_GATE_REFERENCES: dict[str, tuple[str, str]] = _build_retained()


def _module_refs(module: str) -> dict[str, set[str]]:
    """name -> names referenced inside that top-level def/class (body, signature, annotations)."""
    tree = ast.parse((REPO / (module.replace(".", "/") + ".py")).read_text(encoding="utf-8"))
    out: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out[node.name] = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {
                n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}
    return out


def test_retained_gate_references_are_justified_with_the_right_step_and_test_file() -> None:
    spec = (REPO / "FaithfulHelionSpec.md").read_text(encoding="utf-8")
    for step, title in _STEP_TITLES.items():
        assert re.search(rf"\*\*Step {step} — {re.escape(title)}", spec), f"spec has no 'Step {step} — {title}'"
    for mod, step, tf, public, internal, _ in _GATES:
        text = (REPO / tf).read_text(encoding="utf-8")
        for n in public:  # a whole-word reference in the named test file (this file itself never counts)
            assert re.search(rf"\b{re.escape(n)}\b", text), f"{mod}.{n}: {tf} never names it"
        refs, reach, todo = _module_refs(mod), set(), list(public)
        while todo:  # same-module static reference closure from the test-named public defs
            n = todo.pop()
            if n in reach:
                continue
            reach.add(n)
            todo += [r for r in refs.get(n, ()) if r in refs]
        for n in internal:
            assert n in reach, f"{mod}.{n}: not reachable from a test-named public reference"
    q = "physics.thermal_hydraulics._k_fuel_phonon_term"
    assert q in _RETAINED_SPEC_GATE_REFERENCES and "def test_k_fuel_phonon_guard_raises" in Path(__file__).read_text()
    # Phase H: sigma_v_dd_total is now app-reached (Models & Validation reference table), 30 → 29.
    assert len(_RETAINED_SPEC_GATE_REFERENCES) == 29


def test_compression_module_is_a_labelled_non_live_reference_never_crosschecked_with_the_live_pulse() -> None:
    doc = (REPO / "physics/helion/compression.py").read_text(encoding="utf-8")[:1200]
    assert "NON-LIVE REFERENCE" in doc and "no test cross-checks" in doc
    importers = [f for f in _tracked("*.py")
                 if re.search(r"(from physics\.helion\.compression import|from physics\.helion import[^\n]*\bcompression\b|"
                              r"import physics\.helion\.compression)", f.read_text(encoding="utf-8"))
                 and f.name != "test_phase_f_cleanup.py"]
    assert [f.relative_to(REPO).as_posix() for f in importers] == ["tests/helion/test_compression.py"], importers
    live = (REPO / "physics/helion/single_pulse.py").read_text(encoding="utf-8")
    assert "helion.compression" not in live and "from physics.helion import" not in live.replace("single_pulse", "")


def test_no_unreachable_modules_and_every_app_unreachable_def_is_justified() -> None:
    import app_graph_audit

    a = app_graph_audit.analyse()
    assert a["unreachable_modules"] == [], f"modules unreachable from app.py: {a['unreachable_modules']}"
    found = {f"{m}.{n}" for m, n, _, _ in a["unreached"]}
    just = set(_RETAINED_SPEC_GATE_REFERENCES)
    assert found == just, (
        f"unjustified app-unreachable code: {sorted(found - just)}; stale justifications: {sorted(just - found)}"
    )


def test_k_fuel_phonon_guard_raises() -> None:
    from physics.thermal_hydraulics import _k_fuel_phonon_term

    with pytest.raises(NotImplementedError):
        _k_fuel_phonon_term(900.0)


def test_phase_f_removed_helpers_stay_removed() -> None:
    import config, sim_runner
    from models.pwr import efficiency, rods
    from physics import thermal_hydraulics as th
    from solvers import helion_modes, short_scale, tokamak_short
    from ui import equations_guide, helion_gap, helion_lever_cards, helion_panel, transient

    gone = [
        (config, "pcm"), (sim_runner, "run_preset"), (helion_modes, "get_profile"),
        (short_scale, "make_rod_step"), (tokamak_short, "reference_drivers"),
        (equations_guide, "all_labels"), (efficiency, "actual_efficiency"), (efficiency, "electrical_power"),
        (rods, "rod_diff_worth_pcm_per_pct"), (helion_gap, "gap_to_net_power"),
        (helion_panel, "audit_mapping_tables"), (helion_lever_cards, "faithful_q_eng"),
        (transient, "_operating_status"), (transient, "_find_critical_power_fraction"),
        (th, "fuel_centerline_temp"), (th, "coolant_outlet_temp"), (th, "core_delta_T"),
        (th, "decay_heat_series"), (th, "void_fraction"),
    ]
    assert [n for m, n in gone if hasattr(m, n)] == []


def test_kpi_card_has_no_dead_display_modes() -> None:
    text = (REPO / "ui" / "kpi_card.py").read_text()
    assert "display_mode" not in text and "shutdown_margin" not in text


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


def test_card_inventory_regeneration_has_no_drift() -> None:
    """docs/CARD_INVENTORY.md must equal a fresh render of the production cards (run the script to refresh)."""
    import card_inventory

    fresh = card_inventory.render()
    on_disk = (REPO / "docs" / "CARD_INVENTORY.md").read_text(encoding="utf-8")
    assert fresh == on_disk, "docs/CARD_INVENTORY.md is stale — run `python scripts/card_inventory.py`"
    assert "UNCLASSIFIED" not in fresh and "limit 0 " not in fresh
    assert "warn 1.002004" in fresh and "1.002004008" in fresh  # k warn never truncated to 1.002
    for surface in ("SPARC (solo)", "Compare cycles", "`scram`", "invalid domain", "prompt-supercritical",
                    "Homepage", "Compare — cascade"):
        assert surface in fresh, surface


_HISTORICAL = re.compile(
    r"excis|delet|histor|removed|former|legacy|\bwas\b|\bwere\b|no longer|dropped|replaced|archiv|deprecated|"
    r"gone|not implemented|not reachable|never existed|do not recreate|no such|\(no |\bno\b.*\bexist", re.I)
_LIVE_DOCS = ["README.md", "docs/PROJECT_STATE.md", "docs/PHYSICS_ORIENTATION.md", "CLAUDE.md", "cursorrules.md"]
# Modules deleted by Refinement / R4 / Phase F (git history is the vault). A live doc may name them only on a
# line that says they are gone.
_DELETED_MODULES = [
    "physics/reactivity.py", "physics/transient.py", "physics/steady_state.py", "physics/helion/breeding.py",
    "physics/helion/fuel_cycle.py", "physics/helion/lifetime.py", "physics/helion/multi_pulse.py",
    "physics/msr/load_follow.py", "solvers/zoom.py", "solvers/helion_zoom.py", "solvers/long_scale.py",
    "solvers/msr_long.py", "solvers/tokamak_long.py", "ui/helion_cadence_sweep.py", "ui/helion_eta_dec_sweep.py",
    "ui/helion_ghost.py", "ui/helion_system_power.py", "ui/helion_two_axis_readout.py", "ui/physics_docs.py",
    "ui/helion_modes.py", "ui/lifetime.py", "cache/baseline.py", "events/scheduler.py",
    "helion/core/pulse_solver.py",
]


def test_live_docs_name_no_deleted_or_nonexistent_module_as_live() -> None:
    """Structural stale-reference guard (not a phrase list): every ``*.py`` path in the live docs must exist,
    and no deleted module / ghost / root-mode / repeat-pulse machinery may appear except on a line that says
    it is gone."""
    py_names = {Path(f).name for f in _tracked("*.py")}
    bad: list[tuple[str, int, str]] = []
    for f in _LIVE_DOCS:
        for i, line in enumerate((REPO / f).read_text(encoding="utf-8").splitlines(), start=1):
            if _HISTORICAL.search(line):
                continue
            for m in re.finditer(r"(?<![\w/.])((?:[\w.-]+/)*[\w.-]+\.py)\b", line):
                tok = m.group(1)
                if "*" in tok or (REPO / tok).exists() or ("/" not in tok and tok in py_names):
                    continue
                bad.append((f, i, tok))
            for d in _DELETED_MODULES:
                if d in line:
                    bad.append((f, i, d))
            for pat in (r"\bghost", r"repeat[- ]pulse", r"modes?/params/presets at repo root"):
                if re.search(pat, line, re.I):
                    bad.append((f, i, pat))
    assert not bad, bad[:12]
    # the guard bites: a synthetic live line naming a deleted module is flagged
    assert not _HISTORICAL.search("`physics/reactivity.py` computes the waterfall")


def test_live_docs_carry_no_stale_claims() -> None:
    """The resynced docs must not regress to removed-machinery claims (CLAUDE.md §2 / Phase F corrective)."""
    files = ["README.md", "docs/PROJECT_STATE.md", "docs/PHYSICS_ORIENTATION.md", "CLAUDE.md", "cursorrules.md",
             "NewAdditions.md", "HelionTwoModeSpec.md"]
    stale = [
        r"Phase 8 \(Live Plant\) (stays|remains) gated", r"Transient[- ]only", r"when (the )?user zooms",
        r"Timescale zoom widget behavior", r"stored in `st\.session_state\['baseline_pwr'\]`",
        r"deep subcritical is NORMAL", r"implements \*\*L1 \(η_recover\), L2 \(f_rep\)",
        r"LOAD_FOLLOW uses the PI controller",
    ]
    hits = []
    for f in files:
        text = (REPO / f).read_text(encoding="utf-8")
        hits += [(f, pat) for pat in stale if re.search(pat, text)]
    assert not hits, hits
    assert "not yet a clean pass" in (REPO / "README.md").read_text(encoding="utf-8")
