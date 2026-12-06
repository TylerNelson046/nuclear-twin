"""Helion FRC physics core — FaithfulHelionSpec.md implementation.

Pure physics layer: numpy in, numpy out. No UI or orchestrator imports.
State-vector layout and equation ownership are fixed per §2a; see ``state`` module.
"""

from physics.helion import (
    breeding,
    calibration,
    compression,
    dispute,
    energy_balance,
    equipartition,
    equilibrium,
    fusion_power,
    gain,
    lifetime,
    multi_pulse,
    radiation,
    reactivity,
    single_pulse,
    stability,
    state,
    timescales,
    transport,
)

__all__ = [
    "breeding",
    "calibration",
    "compression",
    "dispute",
    "energy_balance",
    "equipartition",
    "equilibrium",
    "fusion_power",
    "gain",
    "lifetime",
    "multi_pulse",
    "radiation",
    "reactivity",
    "single_pulse",
    "stability",
    "state",
    "timescales",
    "transport",
]
