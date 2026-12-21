# tests/test_homepage.py — Homepage wiring + the equation catalog it links to.
#
# Phase H moved the science / equations / assumptions off the homepage onto the
# "Models & Validation" view (ui/models_validation.py). The catalog's highest risk is not a
# crash — it is drifting out of sync with the physics: claiming an equation the code does
# not solve, or dropping one it does. The label-integrity tests below pin the catalog to the
# specs AND to the real implementations, and the rendering tests pin it to the page where it
# now lives, so that page cannot quietly start lying about the model.

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("streamlit.testing.v1")
from streamlit.testing.v1 import AppTest  # noqa: E402

from conftest import make_app_test  # noqa: E402
from ui.equations_guide import REACTOR_EQUATIONS, SPEC_SOURCES, equation_count
from tests.support import all_labels
from ui.models_validation import (  # noqa: E402
    SCIENCE_FRC,
    SCIENCE_MSR,
    SCIENCE_PWR,
    SCIENCE_TOKAMAK,
)
from ui.info_blurbs import HOW_TO_USE_STEPS  # noqa: E402
from ui.variables_guide import (  # noqa: E402
    EQUATION_SYMBOLS,
    EXTRA_SYMBOLS,
    HELION_SYMBOLS,
    MSR_SYMBOLS,
    PWR_SYMBOLS,
    REACTOR_SYMBOLS,
    UNIVERSAL_SYMBOLS,
    _fmt,
    find_symbol,
    key_constants_for,
    resolve_value,
    symbols_for_equation,
)
from ui.model_assumptions import (  # noqa: E402
    HELION_ASSUMPTIONS,
    MSR_ASSUMPTIONS,
    PWR_ASSUMPTIONS,
    TOKAMAK_ASSUMPTIONS,
    assumptions_for,
)

REPO = Path(__file__).resolve().parent.parent
REACTORS = ("PWR", "MSR", "Tokamak", "Helion")

# Where each reactor's labels must be defined, and which code trees must cite them.
_SPEC_FILE = {
    "PWR": "SPEC.md",
    "MSR": "MSRSpec.md",
    "Tokamak": "TokamakSpec.md",
    "Helion": "FaithfulHelionSpec.md",
}
_CODE_TREES = {
    "PWR": ("models/pwr", "physics", "solvers"),
    "MSR": ("physics/msr", "solvers/msr_short.py"),
    "Tokamak": ("physics/tokamak", "solvers/tokamak_short.py"),
    "Helion": ("physics/helion",),
}


def _atomic_labels(label: str) -> list[str]:
    """
    Expand a catalog label into the individual spec labels it covers.

    Handles the grouping forms the catalog uses:
        "I.1.1a-c"      → I.1.1a, I.1.1b, I.1.1c
        "[M-8a-c]"      → [M-8a], [M-8b], [M-8c]
        "[T-17] [T-18]" → [T-17], [T-18]
        "[M-22a-b]"     → [M-22a], [M-22b]
    """
    out: list[str] = []
    for part in label.split():
        bare = part.strip("[]")
        m = re.fullmatch(r"(.*?)([a-z])-([a-z])", bare)
        if m:
            stem, first, last = m.groups()
            for ch in range(ord(first), ord(last) + 1):
                out.append(f"{stem}{chr(ch)}")
        else:
            out.append(bare)
    return out


def _spec_text(reactor: str) -> str:
    return (REPO / _SPEC_FILE[reactor]).read_text()


def _code_text(reactor: str) -> str:
    chunks: list[str] = []
    for rel in _CODE_TREES[reactor]:
        path = REPO / rel
        if path.is_file():
            chunks.append(path.read_text())
        else:
            for py in path.rglob("*.py"):
                if "__pycache__" not in str(py):
                    chunks.append(py.read_text())
    return "\n".join(chunks)


# Label forms that appear in docstrings, e.g. "Eqs I.1.4a-b", "[M-9a-c]", "Eq I.2.2", "[T-8]".
_LABEL_RE = re.compile(r"(?:I\.\d+\.\d+|LF\.\d+|[MTH]-\d+)[a-z]?(?:-[a-z])?")


def _cited_atoms(reactor: str) -> set[str]:
    """
    Every atomic equation label the reactor's code cites.

    Docstrings cite ranges ("Eqs I.1.4a-b" covers both I.1.4a and I.1.4b), so ranges are
    expanded on BOTH sides before comparison — a literal substring search would wrongly
    report I.1.4b as unimplemented.
    """
    atoms: set[str] = set()
    for token in _LABEL_RE.findall(_code_text(reactor)):
        atoms.update(_atomic_labels(token))
    return atoms


# ── Label integrity: the catalog may not invent or drop physics ───────────────

@pytest.mark.parametrize("reactor", REACTORS)
def test_every_catalogued_label_exists_in_its_spec(reactor):
    """A documented equation must be a real equation in that reactor's governing spec."""
    text = _spec_text(reactor)
    missing = [
        atom
        for label in all_labels(reactor)
        for atom in _atomic_labels(label)
        if atom not in text
    ]
    assert not missing, f"{reactor}: labels not found in {_SPEC_FILE[reactor]}: {missing}"


@pytest.mark.parametrize("reactor", REACTORS)
def test_every_catalogued_label_is_cited_by_real_code(reactor):
    """
    A documented equation must be one the twin actually solves.

    Guards the failure mode that matters most here: describing physics to a user that no
    code implements. [M-22i] is the sole exception — the spec defines it as KPI-only.
    """
    cited = _cited_atoms(reactor)
    # [M-22*] are spec-only: the load-following code was deleted (Phase F) and the guide marks
    # each entry "documented model — not exposed in UI" (NOT_EXPOSED_NOTES). Exempt ONLY those.
    from ui.equations_guide import NOT_EXPOSED_NOTES

    kpi_only = {a for lab in NOT_EXPOSED_NOTES for a in _atomic_labels(lab)}
    missing = [
        atom
        for label in all_labels(reactor)
        for atom in _atomic_labels(label)
        if atom not in kpi_only and atom not in cited
    ]
    assert not missing, f"{reactor}: labels never cited in code: {missing}"


@pytest.mark.parametrize("reactor", REACTORS)
def test_no_duplicate_labels(reactor):
    """Each equation is explained once — a repeat means a copy-paste slip."""
    labels = all_labels(reactor)
    assert len(labels) == len(set(labels)), f"{reactor}: duplicated labels"


def test_pwr_core_physics_is_documented():
    """The equations that define a PWR must all be present (regression against omission)."""
    labels = " ".join(all_labels("PWR"))
    # Phase 3 excised burnup / refueling / embrittlement from the live twin —
    # document only what the Transient ODE path still solves.
    for required in ("I.1.1a-b", "I.1.2", "I.1.3", "I.1.5a-c", "I.1.6a-c", "I.2.5a-c"):
        assert required in labels, f"PWR missing core equation {required}"


def test_msr_signature_physics_is_documented():
    """The MSR's defining behaviours (MSRSpec §1) must each be explained on Models & Validation."""
    labels = " ".join(all_labels("MSR"))
    for required in (
        "[M-4]",        # circulating-fuel delayed-neutron loss
        "[M-5]",        # prompt negative fuel-salt feedback
        "[M-9a-c]",     # off-gas xenon stripping
        "[M-18]",       # fuel-cycle selector (U vs Th delayed-neutron sets)
        "[M-22a-b]",    # load follows heat removal
    ):
        assert required in labels, f"MSR missing signature equation {required}"


def test_tokamak_signature_physics_is_documented():
    """The tokamak's defining behaviours (TokamakSpec §1) must each be explained."""
    labels = " ".join(all_labels("Tokamak"))
    # R4 excised lifetime [T-17]–[T-20]; document the live discharge / BOP set.
    for required in ("[T-8]", "[T-12]", "[T-13]", "[T-3]", "[T-4]", "[T-5]", "[T-16]"):
        assert required in labels, f"Tokamak missing signature equation {required}"


def test_helion_signature_physics_is_documented():
    """The FRC's defining behaviours must each be explained."""
    labels = " ".join(all_labels("Helion"))
    for required in ("[H-5] [H-6]", "[H-7] [H-8]", "[H-12]", "[H-14]", "[H-15]"):
        assert required in labels, f"Helion missing signature equation {required}"


def test_helion_catalog_uses_current_spec_not_frozen_legacy():
    """
    Helion must be documented from FaithfulHelionSpec [H-n], not SPEC.md's legacy II.x.

    CLAUDE.md freezes the old Phase 6-7 Helion implementation; documenting those labels
    would point users at code that is no longer the live model.
    """
    for label in all_labels("Helion"):
        assert label.startswith("[H-"), f"Helion label {label!r} is not an [H-n] label"


# ── Content quality ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("reactor", REACTORS)
def test_every_entry_answers_all_three_questions(reactor):
    """
    The brief: each equation says what it does, what it affects, and why it's used.

    Names are held to a much lower bar than the prose — a short, blunt name ("Burn-up —
    the fuel wearing out") is the goal, not a shortfall.
    """
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            assert doc.name.strip(), f"{reactor} {doc.label}: empty name"
            for field in ("does", "affects", "why"):
                value = getattr(doc, field)
                assert value and value.strip(), f"{reactor} {doc.label}: empty {field}"
                assert len(value) > 25, f"{reactor} {doc.label}: {field} too thin: {value!r}"


@pytest.mark.parametrize("reactor", REACTORS)
def test_explanations_avoid_raw_jargon(reactor):
    """
    User-friendly means no unexplained symbol soup in the prose.

    The catalog is the plain-language layer; the specs remain the technical reference.
    """
    banned = ("\\frac", "\\sigma", "$$", "dN/dt", "d/dt", "ODE", "Bateman", "quasi-static")
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            prose = f"{doc.name} {doc.does} {doc.affects} {doc.why}"
            for token in banned:
                assert token not in prose, f"{reactor} {doc.label}: jargon {token!r} in prose"


@pytest.mark.parametrize("reactor", REACTORS)
def test_every_reactor_has_a_substantial_catalog(reactor):
    """Each reactor gets a real catalog, not a token entry or two."""
    assert equation_count(reactor) >= 10
    assert len(REACTOR_EQUATIONS[reactor]) >= 3      # grouped into themes
    assert SPEC_SOURCES[reactor].endswith(("I.x and LF.x", "[M-n]", "[T-n]", "[H-n]"))


@pytest.mark.parametrize(
    "items", [SCIENCE_PWR, SCIENCE_MSR, SCIENCE_TOKAMAK, SCIENCE_FRC],
)
def test_science_sections_are_populated(items):
    assert len(items) >= 4
    for heading, text in items:
        assert heading and len(text) > 60


@pytest.mark.parametrize(
    "reactor,expected",
    [
        ("PWR", PWR_ASSUMPTIONS),
        ("MSR", MSR_ASSUMPTIONS),
        ("Tokamak", TOKAMAK_ASSUMPTIONS),
        ("Helion", HELION_ASSUMPTIONS),
    ],
)
def test_assumptions_resolve_per_reactor(reactor, expected):
    """
    Every reactor gets its OWN assumptions.

    Before MSR/Tokamak were added, assumptions_for() fell through to the Helion list for
    anything that was not a PWR — so an MSR user was shown FRC caveats.
    """
    assert assumptions_for(reactor) is expected
    assert len(expected) >= 6


def test_msr_and_tokamak_state_what_is_not_modelled():
    """
    Limitations must be explicit, not implied.

    Both specs carry a "NOT modelled" list; the honest thing is to surface it.
    """
    for items in (MSR_ASSUMPTIONS, TOKAMAK_ASSUMPTIONS):
        titles = [t for t, _ in items]
        assert "Not modelled" in titles


def test_tokamak_assumptions_admit_disruptions_are_absent():
    """A tokamak that crosses a limit disrupts — the twin must not imply it models that."""
    text = " ".join(t for _, t in TOKAMAK_ASSUMPTIONS).lower()
    assert "disrupt" in text


def test_how_to_use_covers_all_four_reactors():
    """The old steps named only PWR and FRC, and referenced PWR-only boron."""
    text = " ".join(HOW_TO_USE_STEPS)
    for name in ("PWR", "Molten Salt", "Tokamak", "FRC"):
        assert name in text, f"how-to-use never mentions {name}"
    # R4/R5: Lifetime mode excised — how-to must not revive it.
    assert "Lifetime mode" not in text
    assert "sidebar" in text.lower() or "slider" in text.lower()


# ── Rendering ────────────────────────────────────────────────────────────────

def _home() -> AppTest:
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = "home"
    at.run()
    return at


def _models() -> AppTest:
    at = make_app_test(default_timeout=240)
    at.session_state["app_view"] = "models"
    at.run()
    return at


_FAMILY_TITLES = (
    "Pressurized Water Reactor", "Molten Salt Reactor",
    "Tokamak (Magnetic Fusion)", "Field-Reversed Configuration",
)
_FAMILY_DROPDOWNS = (
    "How it works", "Equations (", "Assumptions (", "Limitations and validity envelope",
    "Key constants",
)


def test_homepage_renders():
    at = _home()
    assert not at.exception
    assert any("Nuclear Reactor Simulators" in m.value for m in at.markdown)


def test_homepage_has_no_dropdowns_and_models_page_has_every_section():
    """Homepage: no documentation dropdowns at all. Models page: 5 dropdowns × 4 families, in order."""
    assert [e.label for e in _home().expander] == []
    at = _models()
    assert not at.exception
    assert [h.value for h in at.header][:4] == list(_FAMILY_TITLES)
    labels = [e.label for e in at.expander]
    assert "How to use the program" not in labels
    assert len(labels) == 5 * len(_FAMILY_TITLES)
    for i, reactor in enumerate(REACTORS):
        block = labels[5 * i: 5 * i + 5]
        for lbl, prefix in zip(block, _FAMILY_DROPDOWNS):
            assert lbl.startswith(prefix), (reactor, block)
        assert block[1] == f"Equations ({equation_count(reactor)})"
        assert block[2] == f"Assumptions ({len(assumptions_for(reactor))})"


def test_how_the_program_works_section_is_gone():
    """Removed per the redesign — must not linger anywhere on the page."""
    at = _home()
    body = " ".join(m.value for m in at.markdown)
    assert "How the program works" not in body
    import ui.homepage as hp
    assert not hasattr(hp, "HOW_PROGRAM_WORKS")


def test_homepage_opens_each_reactor_twin():
    """Every card's single button routes to its own family — the page's actual job."""
    from ui.reactor_cards import REACTORS as CARDS

    for reactor in ("PWR", "MSR", "Tokamak", "Helion"):
        at = _home()
        buttons = [b for b in at.button if b.key == f"home_open_{reactor}"]
        assert len(buttons) == 1, f"expected exactly one click target for {reactor}"
        assert buttons[0].label == CARDS[reactor]["name"]
        buttons[0].click().run()
        assert not at.exception, (reactor, at.exception)
        assert at.session_state["app_view"] == reactor
        assert at.session_state["active_reactor"] == reactor


# ── The equations themselves ─────────────────────────────────────────────────

@pytest.mark.parametrize("reactor", REACTORS)
def test_every_entry_has_a_formula_and_a_reading(reactor):
    """Each card shows the real equation AND says what it means in words."""
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            assert doc.formula.strip(), f"{reactor} {doc.label}: no formula"
            assert doc.reads.strip(), f"{reactor} {doc.label}: no plain-words reading"
            assert len(doc.reads) > 40, f"{reactor} {doc.label}: reading too thin"


@pytest.mark.parametrize("reactor", REACTORS)
def test_formulas_are_balanced_latex(reactor):
    """
    Unbalanced braces or delimiters render as raw source on the page.

    KaTeX fails soft — a broken formula shows as red literal text rather than raising, so
    nothing else would catch this.
    """
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            f = doc.formula
            assert f.count("{") == f.count("}"), f"{reactor} {doc.label}: brace mismatch"
            # (?![a-z]) so \leftarrow is not miscounted as an unclosed \left.
            n_left = len(re.findall(r"\\left(?![a-z])", f))
            n_right = len(re.findall(r"\\right(?![a-z])", f))
            assert n_left == n_right, f"{reactor} {doc.label}: \\left/\\right mismatch"
            assert f.count(r"\begin") == f.count(r"\end"), f"{reactor} {doc.label}: begin/end mismatch"
            assert "$" not in f, f"{reactor} {doc.label}: st.latex takes bare LaTeX, no $ delimiters"


@pytest.mark.parametrize("reactor", REACTORS)
def test_formulas_use_known_latex_commands(reactor):
    """
    Catch typo'd control sequences that would render as an error.

    Whitelist-based: every backslash command in every formula must be one we expect. This
    is what caught 17 real bugs where a spacing command ran straight into the next letter
    ("\\qquad" + "B" is parsed as the single unknown command "\\qquadB", not as a space
    then a B) — KaTeX fails soft, so those would have shipped as red literal text.
    """
    allowed = {
        "frac", "sum", "int", "sqrt", "exp", "log", "left", "right", "cdot", "times",
        "quad", "qquad", "approx", "propto", "geq", "leq", "neq", "pm", "infty", "equiv",
        "alpha", "beta", "gamma", "delta", "epsilon", "varepsilon", "zeta", "eta",
        "theta", "kappa", "lambda", "mu", "nu", "xi", "pi", "rho", "sigma", "tau",
        "phi", "chi", "psi", "omega", "Delta", "Sigma", "Phi", "Psi", "Omega",
        "Lambda", "Gamma", "text", "mathrm", "bar", "dot", "langle", "rangle",
        "underbrace", "boxed", "Longrightarrow", "Rightarrow", "rightarrow", "leftarrow",
        "to", "gtrsim", "lesssim", ",", ";", "!", "%", "\\", "&", "_", "#", "{", "}",
        "textbf", "tfrac", "nolimits", "limits", "big", "Big", "bigl", "bigr",
        "Bigl", "Bigr",
    }
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            for cmd in re.findall(r"\\([A-Za-z]+|.)", doc.formula):
                assert cmd in allowed, (
                    f"{reactor} {doc.label}: unknown LaTeX command \\{cmd}"
                )


def test_formula_matches_the_implemented_sign_not_the_spec_typo():
    """
    The boron card must show the sign the CODE uses, not SPEC.md's literal form.

    SPEC.md [I.1.7] reads rho = -MTC_B*(B - B_ref) with MTC_B negative, which double-negates
    into "more boron ⇒ more reactivity". physics/reactivity.py implements rho = -w_B*B, the
    physically correct sign. The page documents what the twin solves.
    """
    doc = next(
        d for _, es in REACTOR_EQUATIONS["PWR"] for d in es if d.label == "I.1.7"
    )
    assert "-" in doc.formula.replace(r"\rho", "")   # negative-going
    assert "MTC" not in doc.formula


def test_multiline_formulas_split_cleanly():
    """Formulas are split on newlines into one st.latex call each — no empty lines."""
    for reactor in REACTORS:
        for _, entries in REACTOR_EQUATIONS[reactor]:
            for doc in entries:
                for line in doc.formula.split("\n"):
                    assert line.strip(), f"{reactor} {doc.label}: blank formula line"


# ── Variables & constants ────────────────────────────────────────────────────

def test_symbol_reference_is_complete():
    """Shared symbols + all four reactors + per-family supplements feed the per-equation lists."""
    total = (
        len(UNIVERSAL_SYMBOLS)
        + sum(len(s) for _, s in REACTOR_SYMBOLS.values())
        + sum(len(s) for s in EXTRA_SYMBOLS.values())
    )
    assert total >= 100
    assert set(REACTOR_SYMBOLS) == set(REACTORS)
    assert set(EXTRA_SYMBOLS) == set(REACTORS)


@pytest.mark.parametrize("reactor", REACTORS)
def test_every_equation_defines_its_symbols(reactor):
    """
    Each equation card carries its own variable definitions (Phase H replaces the glossary).

    Every listed symbol must resolve to a real definition, and every equation must list some.
    """
    for _, entries in REACTOR_EQUATIONS[reactor]:
        for doc in entries:
            listed = EQUATION_SYMBOLS.get(doc.label, ())
            assert listed, f"{reactor} {doc.label}: no variable definitions"
            missing = [s for s in listed if find_symbol(reactor, s) is None]
            assert not missing, f"{reactor} {doc.label}: undefined symbols {missing}"
            assert len(symbols_for_equation(reactor, doc.label)) == len(listed)


def test_equation_symbol_map_has_no_orphans():
    """A definitions list for a label the catalog does not contain is a copy-paste slip."""
    labels = {doc.label for r in REACTORS for _, es in REACTOR_EQUATIONS[r] for doc in es}
    assert set(EQUATION_SYMBOLS) == labels


def test_every_symbol_entry_is_populated():
    groups = [("universal", UNIVERSAL_SYMBOLS)]
    groups += [(k, s) for k, (_, s) in REACTOR_SYMBOLS.items()]
    groups += [(f"{k} extra", s) for k, s in EXTRA_SYMBOLS.items()]
    for group, items in groups:
        for doc in items:
            assert doc.symbol.strip(), f"{group}: empty symbol"
            assert doc.name.strip(), f"{group} {doc.symbol}: empty name"
            assert len(doc.meaning) > 25, f"{group} {doc.symbol}: meaning too thin"


def test_every_config_backed_value_resolves():
    """
    Callable values read live from config — a renamed constant must fail here, loudly.

    This is the whole point of reading from config rather than retyping numbers: the
    glossary cannot silently drift away from the model.
    """
    for _, (title, items) in REACTOR_SYMBOLS.items():
        for doc in items:
            value = resolve_value(doc)
            assert isinstance(value, str) and value.strip(), f"{title} {doc.symbol}: empty value"
    for doc in UNIVERSAL_SYMBOLS:
        assert resolve_value(doc).strip()
    for reactor, items in EXTRA_SYMBOLS.items():
        for doc in items:
            assert resolve_value(doc).strip(), f"{reactor} extra {doc.symbol}: empty value"


def test_values_match_config_not_the_spec_prose():
    """
    Displayed values come from config, including where config is CALIBRATED away from the
    spec's textbook figure — e.g. the Doppler coefficient is -2.8, not the spec's -2.5.
    """
    import config as c
    doppler = next(d for d in PWR_SYMBOLS if d.symbol == "α_D")
    assert f"{c.ALPHA_DOPPLER * 1e5:.1f}" in resolve_value(doppler)
    beta = next(d for d in PWR_SYMBOLS if d.symbol == "β")
    assert str(c.BETA_TOTAL) in resolve_value(beta)
    liquidus = next(d for d in MSR_SYMBOLS if d.symbol == "T_liquidus")
    assert "450" in resolve_value(liquidus)


def test_symbols_are_unicode_not_latex():
    """
    Definitions render inside raw HTML, where LaTeX never reaches the math renderer.

    Unicode is used instead — and KaTeX draws \\rho as ρ anyway, so the definitions still
    match the typeset equations character for character.
    """
    all_syms = [d.symbol for d in UNIVERSAL_SYMBOLS]
    all_syms += [d.symbol for _, s in REACTOR_SYMBOLS.values() for d in s]
    all_syms += [d.symbol for s in EXTRA_SYMBOLS.values() for d in s]
    for sym in all_syms:
        assert "\\" not in sym, f"symbol {sym!r} still contains LaTeX"
        assert "$" not in sym, f"symbol {sym!r} contains a math delimiter"


def test_helion_recovery_efficiency_is_flagged_as_user_supplied():
    """CLAUDE.md §5.7: eta_DEC is proprietary and must never read as a known value."""
    doc = next(d for d in HELION_SYMBOLS if d.symbol == "η_DEC")
    text = f"{doc.meaning} {resolve_value(doc)}".lower()
    assert "user" in text or "assumption" in text
    assert "unpublished" in text or "proprietary" in text


def test_fmt_handles_the_ranges_config_actually_contains():
    """Values span 1e-20 to 1e22 — the formatter must stay readable across all of it."""
    assert "10^" in _fmt(2.6e-18)          # tiny cross-section → scientific
    assert "10^" in _fmt(3.0e22)           # huge fluence → scientific
    assert _fmt(0.82) == "0.82"            # plain fraction stays plain
    assert _fmt(1200.0) == "1,200"         # thousands get a separator
    assert _fmt(28.0, "°C") == "28 °C"     # units append


# ── Rendering ────────────────────────────────────────────────────────────────

def test_models_page_renders_typeset_equations():
    """Every formula line reaches the Models & Validation page as a real st.latex element."""
    at = _models()
    assert not at.exception
    expected = sum(
        len(doc.formula.split("\n"))
        for r in REACTORS
        for _, entries in REACTOR_EQUATIONS[r]
        for doc in entries
    )
    assert len(at.get("latex")) == expected
    assert len(_home().get("latex")) == 0


def test_models_page_cards_carry_labels_chips_and_definitions():
    """Spec label, calibration chip, per-equation definitions and spec source all render in place."""
    from ui.equations_guide import CALIBRATION_CHIPS

    body = " ".join(m.value for m in _models().markdown)
    for reactor in REACTORS:
        for _, entries in REACTOR_EQUATIONS[reactor]:
            for doc in entries:
                assert f'<span class="eq-label">{doc.label}</span>' in body, doc.label
                for chip in CALIBRATION_CHIPS.get(doc.label, ()):
                    assert chip in body, f"{doc.label}: chip missing: {chip}"
    assert body.count('<ul class="var-eq-list">') == sum(equation_count(r) for r in REACTORS)
    import config as c
    assert f"{c.ALPHA_DOPPLER * 1e5:.1f} pcm/°C" in body   # live config value in an I.1.2 definition
    captions = " ".join(cap.value for cap in _models().caption)
    for reactor in REACTORS:
        assert SPEC_SOURCES[reactor] in captions


def test_key_constants_render_live_from_config():
    """Each family's Key constants table shows the config-backed values, read at render time."""
    body = " ".join(m.value for m in _models().markdown)
    for reactor in REACTORS:
        consts = key_constants_for(reactor)
        assert len(consts) >= 3, reactor
        for doc in consts:
            assert callable(doc.value)
            assert f'<td class="var-val">{resolve_value(doc)}</td>' in body, (reactor, doc.symbol)


def test_no_standalone_glossary_anywhere():
    """The symbol reference / variables glossary is gone as a surface on both pages (Phase H)."""
    import ui.variables_guide as vg

    assert not hasattr(vg, "render_variables_reference")
    assert not hasattr(vg, "NOTATION")
    for at in (_home(), _models()):
        assert not at.exception
        labels = [e.label for e in at.expander]
        for banned in ("Symbol reference", "Reading the maths", "Used everywhere", "Variables & constants"):
            assert not any(lbl.startswith(banned) for lbl in labels), (banned, labels)
        text = " ".join(m.value for m in at.markdown) + " ".join(c.value for c in at.caption)
        for sentence in ("Values are read live from", "values are read live from",
                         "Symbols are defined in", "Every equation this twin"):
            assert sentence not in text, sentence
