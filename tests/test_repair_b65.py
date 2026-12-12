"""B.6.5 residuals — inventory completeness, k print, Compare denoms, 1271px CSS."""

from __future__ import annotations

import re

import pytest

from ui.helion_panel import HELION_KPI_DISPLAY_BY_KEY, _kpi_values_by_key
from ui.kpi_card import _KPI_CSS, _build_card_html, make_keff_card
from ui.layout import _helion_limit_groups, _pwr_limit_groups
from ui.reactor_cards import REACTORS
from ui.reactor_comparison import build_comparison, design_point_rows
from ui.transient import _k_eff_from_rho_pcm


def test_b65_keff_warn_prints_exact_1_002004() -> None:
    """Phase C amendment: k warn prints 1.002004 (exact +200 pcm), not rounded 1.002."""
    k_warn_exact = _k_eff_from_rho_pcm(200.0)
    assert abs(k_warn_exact - 1.002004) < 5e-7

    html = _build_card_html(make_keff_card(1.0))
    readout = re.search(r'kl-limit-readout">(.*?)</div>', html, re.S)
    assert readout, html
    text = re.sub(r"<[^>]+>", "", readout.group(1))
    assert "1.002004" in text, text
    assert re.search(r"trip\s+1\.005\b", text), text
    assert not re.search(r"warn\s+1\.002(?!\d)", text), text


def test_b65_compare_all_families_label_eta_denominator_or_na() -> None:
    """Compare must disclose η denominator for every family or explicit N/A reason."""
    profiles = build_comparison()
    rows = dict(design_point_rows(profiles))
    eta_cells = rows["Conversion efficiency"]
    assert len(eta_cells) == len(profiles)
    for p, cell in zip(profiles, eta_cells):
        label = (getattr(p, "eta_denominator_label", "") or "").strip()
        assert label, f"{p.short} missing eta_denominator_label"
        blob = f"{label} {p.eta_label} {cell}".lower()
        assert (
            "rated" in blob
            or "operating" in blob
            or "n/a" in blob
            or "pulse" in blob
            or "thermal" in blob
            or "primary" in blob
        ), f"{p.short} η denominator disclosure opaque: {blob!r}"


def test_b65_kpi_css_no_overflow_wrap_anywhere_on_titles() -> None:
    """1271px: titles must not use overflow-wrap:anywhere (hyphenates mid-word)."""
    assert "overflow-wrap: anywhere" not in _KPI_CSS
    assert "overflow-wrap:  anywhere" not in _KPI_CSS
    for sel in (".kl-label", ".kl-badge"):
        chunk = _KPI_CSS.split(sel, 1)
        assert len(chunk) > 1, sel
        body = chunk[1].split("}", 1)[0]
        assert "word-break: break-all" not in body


def test_b65_inventory_surfaces_exportable() -> None:
    """Homepage / Helion metrics / Theoretical Limits rows are enumerable for the gate."""
    assert set(REACTORS) >= {"PWR", "MSR", "Tokamak", "Helion"}
    for key in ("PWR", "MSR", "Tokamak", "Helion"):
        assert REACTORS[key].get("power")
        assert REACTORS[key].get("desc")

    assert "P_fus" in HELION_KPI_DISPLAY_BY_KEY and "Q_eng" in HELION_KPI_DISPLAY_BY_KEY
    assert len(HELION_KPI_DISPLAY_BY_KEY) >= 20
    for key, (disp, help_key) in HELION_KPI_DISPLAY_BY_KEY.items():
        assert key and disp and help_key
    assert callable(_kpi_values_by_key)

    pwr_rows = [r for _, rows in _pwr_limit_groups() for r in rows]
    hel_rows = [r for _, rows in _helion_limit_groups() for r in rows]
    assert len(pwr_rows) >= 8
    assert len(hel_rows) >= 6
    pwr_labels = {lab for lab, _ in pwr_rows}
    assert "DNBR Limit" in pwr_labels
    assert "k_eff Trip Setpoint" in pwr_labels
    assert "Fuel Melt" in pwr_labels
    for lab, val in pwr_rows + hel_rows:
        assert val.strip(), lab
        assert any(
            tok in val
            for tok in (
                "°C", "%", "pcm", "psia", "keV", " T", "T)", "cm³", "dpa",
                "—", "[-]", "model", "Not", "50/50", "Point",
            )
        ) or "Trip" in lab, f"{lab}: {val!r} missing unit/source token"
