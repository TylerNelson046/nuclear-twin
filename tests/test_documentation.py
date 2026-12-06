# tests/test_documentation.py — Phase 8 UI metadata sanity checks.

from ui.physics_docs import ASSUMPTIONS, EQUATIONS, VALIDITY_ROWS


def test_assumption_ids_unique():
    ids = [a["id"] for a in ASSUMPTIONS]
    assert len(ids) == len(set(ids))
    assert ids[0] == "A1"
    assert ids[-1] == "A15"


def test_equations_have_latex():
    for eq in EQUATIONS:
        assert eq["id"]
        assert "\\" in eq["latex"] or "frac" in eq["latex"] or "=" in eq["latex"]


def test_validity_rows_have_three_fields():
    for row in VALIDITY_ROWS:
        assert row["equation"]
        assert row["grounding"]
        assert row["caveat"]
        assert row["reactor"] in ("PWR", "Helion", "Both")
