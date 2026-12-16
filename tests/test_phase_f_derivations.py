"""Phase F — grep-enforced reconciliation of DERIVATIONS.md against the live tree.

These tests FAIL when:
  - a vault constant carries a calibration label but is missing from the register;
  - a register row names a symbol that no longer exists or is not referenced by production
    code (dead row);
  - a ``path::marker`` row's marker text is not in that file;
  - a row's Chip label has no chip (or the chip does not name the symbol);
  - one of the minimum named calibrations is absent.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))

import calibration_scan  # noqa: E402
import dead_constants_audit  # noqa: E402

import config as cfg  # noqa: E402
from ui.equations_guide import CALIBRATION_CHIPS, NOT_EXPOSED_NOTES, REACTOR_EQUATIONS  # noqa: E402

TEXT = (REPO / "DERIVATIONS.md").read_text(encoding="utf-8")
_TOKEN = re.compile(r"`([^`]+)`")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _rows() -> list[tuple[list[str], str]]:
    """(symbol tokens, chip label) for each 7-column register row."""
    out = []
    for line in TEXT.splitlines():
        if not line.startswith("|") or line.startswith("|--") or "Symbol" in line[:12]:
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 7:
            continue
        out.append((_TOKEN.findall(cells[0]), cells[6]))
    return out


ROWS = _rows()
SYMBOLS = {t for toks, _ in ROWS for t in toks}
CONFIG_SYMBOLS = {t for t in SYMBOLS if _IDENT.match(t) and t.isupper() or t.startswith("_") and _IDENT.match(t)}
MARKER_ROWS = [t for t in SYMBOLS if "::" in t]
LABELS = {d.label for groups in REACTOR_EQUATIONS.values() for _, entries in groups for d in entries}


def test_register_parsed() -> None:
    assert len(ROWS) >= 40, "DERIVATIONS.md register did not parse (7-column rows expected)"


def test_every_labelled_vault_calibration_is_registered() -> None:
    """Fails if a vault constant is labelled [CAL]/CALIBRATED/BACK-FIT/ANCHORED/EMPIRICAL/
    ILLUSTRATIVE/APPROXIMATION/criticality-plug but has no register row."""
    missing = sorted(
        name for name in calibration_scan.labelled()
        if name not in SYMBOLS and f"`{name}`" not in TEXT and name.lstrip("_") not in SYMBOLS
        and name not in _WAIVED_LABELLED
    )
    assert not missing, f"labelled calibrations missing from DERIVATIONS.md: {missing}"


# Labelled in config comments but deliberately not calibrations of a live model quantity.
# Each entry states why; adding a name here is a conscious waiver reviewed in the gate file.
_WAIVED_LABELLED = {
    "N_RODS_PER_ASSEMBLY",      # 17×17 lattice geometry count, APPROXIMATION note only
    "MSR_FUEL_CYCLE_ENRICHED_U",  # selector string label, not a numeric calibration
    "HELION_EXP_E_CAP_LO",      # Exploration slider bound
    "HELION_EXP_V_MERGE_HI",    # Exploration slider bound
    "HELION_POLARIS_FILL_LO",   # slider band anchored to published envelope (not a fit)
    "_T_COOL_HFP_REF",          # derived from rated-point thermal solve, feeds ALPHA_MOD row
    "_XE_EQ_RATED",             # derived from RATED_FLUX + Bateman eq., feeds K_XE row
    "KEV_TO_KELVIN",            # unit conversion
    "TAU_CORE_MSR",             # registered (kept for clarity if tag regex changes)
}


def test_register_symbols_exist_and_are_live() -> None:
    audit = dead_constants_audit.analyse()
    dead = set(audit["dead"]) | set(audit["test-only"])
    for tok in sorted(CONFIG_SYMBOLS):
        assert hasattr(cfg, tok) or tok.startswith("_"), f"register names unknown symbol {tok}"
        assert tok not in dead, f"register row {tok} is dead / test-only — delete the row or the constant"


_SUP = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺", "0123456789-+")
_SCALES = (1.0, 1e2, 1e-2, 1e3, 1e-3, 1e5, 1e-5, 1e6, 1e-6, 60.0, 1 / 60.0, 3600.0, 1 / 3600.0)


def _numbers(cell: str) -> list[float]:
    """Numbers in a register Value cell (handles ×10⁻⁵, thousands commas, unicode minus)."""
    t = cell.replace("−", "-").replace(",", "").translate(_SUP)
    t = re.sub(r"(\d+(?:\.\d+)?)\s*×\s*10(-?\d+)", r"\1e\2", t)
    return [float(x) for x in re.findall(r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?", t)]


def _actual(symbol: str) -> list[float]:
    import numpy as np

    v = getattr(cfg, symbol)
    if isinstance(v, bool) or not isinstance(v, (int, float, tuple, list, np.ndarray)):
        return []
    return [float(x) for x in np.ravel(np.asarray(v, dtype=float))]


def test_register_values_match_the_live_config_values() -> None:
    """VALUE-level check: every registered config symbol's actual value(s) appear in the row's Value
    cell (allowing unit scalings such as pcm↔Δk/k, %↔fraction, min↔s). A wrong number fails here.
    Scope: config-vault symbols only; `path::marker` rows are checked in the next test."""
    bad = []
    for line in TEXT.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 7 or cells[0].startswith(("Symbol", "--")):
            continue
        shown = _numbers(cells[1])
        for tok in _TOKEN.findall(cells[0]):
            if "::" in tok or not _IDENT.match(tok) or not hasattr(cfg, tok):
                continue
            for x in _actual(tok):
                ok = any(abs(y * k - x) <= 2e-3 * abs(x) for y in shown for k in _SCALES)
                if not ok:
                    bad.append((tok, x, cells[1]))
    assert not bad, f"register Value cells disagree with config: {bad}"


def test_marker_rows_literals_appear_in_their_files() -> None:
    """Inline calibrations: each marker's file must still hold the marker AND every numeric literal
    printed in the row's Value cell must occur in that file."""
    for line in TEXT.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) != 7:
            continue
        for tok in _TOKEN.findall(cells[0]):
            if "::" not in tok:
                continue
            path = tok.split("::", 1)[0]
            src = (REPO / path).read_text(encoding="utf-8")
            plain = re.sub(r"\d+(?:\.\d+)?\s*[×x]\s*10\S*", "", cells[1])
            for lit in re.findall(r"(?<![\w.])\d+\.\d+", plain):
                assert lit in src or lit.rstrip("0").rstrip(".") in src, f"{path}: literal {lit} not found"


def test_marker_rows_find_their_marker_in_the_file() -> None:
    assert MARKER_ROWS, "expected path::marker rows (inline calibrations)"
    for tok in MARKER_ROWS:
        path, marker = tok.split("::", 1)
        src = (REPO / path).read_text(encoding="utf-8")
        assert marker.lower() in src.lower(), f"{path} no longer contains {marker!r}"


def test_chip_column_resolves_to_real_chips_that_name_the_symbol() -> None:
    for toks, chip_label in ROWS:
        label = re.sub(r"\s*\(.*\)\s*$", "", chip_label).strip()
        if label in ("—", ""):
            continue
        assert label in LABELS, f"chip label {label!r} is not an equation-guide entry"
        chips = " ".join(CALIBRATION_CHIPS.get(label, ()))
        assert chips, f"equation {label} has register rows but no CALIBRATION_CHIPS entry"
        for tok in toks:
            if "::" in tok or not _IDENT.match(tok):
                continue
            assert tok in chips, f"chip for {label} does not name {tok}"


def test_dash_chip_rows_state_why_there_is_no_guide_entry() -> None:
    for line in TEXT.splitlines():
        if line.startswith("|") and line.rstrip().endswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) == 7 and cells[6].startswith("—"):
                assert "(" in cells[6], f"'—' chip needs a reason in parentheses: {cells[0]}"


@pytest.mark.parametrize(
    "needle",
    [
        "HELION_Z_EFF_0", "criticality plug", "ALPHA_DOPPLER", "ALPHA_MOD", "F_Q_HOT_CHANNEL",
        "leading constant calibrated", "SCRAM_WORTH_PCM", "M_FUEL", "M_COOLANT", "MDOT_SALT_MSR",
        "R_FG_MSR", "HELION_E_CAP", "HELION_ETA_DEC", "CHARGED_FUSION_RECOVERY_COUPLING",
        "DECAY_HEAT_A", "BETA_N_LIMIT_TOK", "K_XE", "K_SM", "LIVE_AUTO_KP_PCT",
        "LIVE_LEAK_RATE_FRAC_PER_H",
    ],
)
def test_minimum_named_calibrations_present(needle: str) -> None:
    assert needle in TEXT, f"{needle} missing from the derivations register"


def test_not_exposed_equations_are_marked_and_exist() -> None:
    assert NOT_EXPOSED_NOTES, "documented-but-not-exposed entries must be marked"
    for label in NOT_EXPOSED_NOTES:
        assert label in LABELS, f"NOT_EXPOSED entry {label} is not an equation-guide label"
        assert "not exposed" in NOT_EXPOSED_NOTES[label]
