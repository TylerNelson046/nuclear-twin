# helion/app/kpi_registry.py — Sole source of truth for Helion KPI names and units.
# Single → MultiPulse ⊃ Single → Lifetime ⊃ MultiPulse. Shell values until solvers wire in.

from __future__ import annotations

# ── Single Pulse (12) ─────────────────────────────────────────────────────────

SINGLE_PULSE_KPIS: list[tuple[str, str]] = [
    ("Wall-plug Q", "—"),
    ("Scientific Q", "—"),
    ("Pfus / Pbrem ratio", "—"),
    ("Peak T", "keV"),
    ("Peak n", "cm⁻³"),
    ("Peak B (β=1)", "T"),
    ("Peak β", "—"),
    ("Triple product", "keV·s·cm⁻³"),
    ("Burnup fraction", "%"),
    ("Merge efficiency", "%"),
    ("Neutron yield", "—"),
    ("Tritium production", "atoms"),
]

# ── MultiPulse-only (7) — appended to Single Pulse ────────────────────────────

_MULTIPULSE_ONLY_KPIS: list[tuple[str, str]] = [
    ("Net electrical power", "MW"),
    ("Recirculating power fraction", "%"),
    ("Gross vs net power", "MW"),
    ("Per-pulse Q distribution", "—"),
    ("Cumulative neutron yield", "—"),
    ("Tritium produced", "atoms"),
    ("He-3 consumption rate", "g/s"),
]

MULTIPULSE_KPIS: list[tuple[str, str]] = SINGLE_PULSE_KPIS + _MULTIPULSE_ONLY_KPIS

# ── Lifetime-only (8) — appended to MultiPulse ────────────────────────────────

_LIFETIME_ONLY_KPIS: list[tuple[str, str]] = [
    ("Lifetime energy delivered", "GJ"),
    ("Capacity factor", "%"),
    ("LCOE", "$/MWh"),
    ("Cumulative neutron fluence", "n/cm²"),
    ("First-wall DPA", "—"),
    ("Cumulative He-3 consumed", "mg"),
    ("Component remaining life vs rated", "%"),
    ("Total pulses", "—"),
]

LIFETIME_KPIS: list[tuple[str, str]] = MULTIPULSE_KPIS + _LIFETIME_ONLY_KPIS

# ── Counts (hierarchical: each mode extends the prior) ───────────────────────

EXPECTED_SINGLE_PULSE_KPIS = len(SINGLE_PULSE_KPIS)
EXPECTED_MULTIPULSE_KPIS = len(MULTIPULSE_KPIS)
EXPECTED_LIFETIME_KPIS = len(LIFETIME_KPIS)

assert EXPECTED_SINGLE_PULSE_KPIS == 12
assert EXPECTED_MULTIPULSE_KPIS == 19
assert EXPECTED_LIFETIME_KPIS == 27
assert MULTIPULSE_KPIS[: len(SINGLE_PULSE_KPIS)] == SINGLE_PULSE_KPIS
assert LIFETIME_KPIS[: len(MULTIPULSE_KPIS)] == MULTIPULSE_KPIS
