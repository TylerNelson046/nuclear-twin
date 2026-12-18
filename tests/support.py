"""Test-support helpers (moved out of production in Phase F: no app code path calls them).

Thin conveniences used only by tests; they wrap real production APIs and add no physics.
"""

from __future__ import annotations

from solvers.helion_modes import PROFILE_KEYS, PROFILES, ModeProfile
from solvers.short_scale import RhoExtFunc
from solvers.tokamak_short import TokamakDrivers
from physics.tokamak.machines import get_machine
from physics.helion.presets import get_preset
from sim_runner import SinglePulseRunResult, run_mode_a


def pcm(rho: float) -> float:
    """Convert reactivity from dimensionless Δk/k to pcm (display only)."""
    return rho * 1e5


def run_preset(key: str) -> SinglePulseRunResult:
    """Run a named Helion scenario preset end to end."""
    return run_mode_a(preset=get_preset(key))


def get_profile(key: str) -> ModeProfile:
    """Return a Helion fidelity profile by key."""
    try:
        return PROFILES[key]
    except KeyError as exc:
        raise KeyError(f"Unknown ModeProfile {key!r}; known: {', '.join(PROFILE_KEYS)}") from exc


def make_rod_step(t_step_s: float, delta_rho: float) -> RhoExtFunc:
    """External-reactivity schedule for a single rod step: Δρ [Δk/k] for t >= t_step_s [s], else 0."""
    return lambda t: delta_rho if t >= t_step_s else 0.0


def reference_drivers(machine_key: str) -> TokamakDrivers:
    """Reference-point Tokamak drivers for a machine (default slider positions)."""
    m = get_machine(machine_key)
    return TokamakDrivers(machine=m, f_G=m.fG_ref, Z_eff=m.Zeff_ref, P_aux_MW=m.P_aux_ref, H98=1.0)


def all_labels(reactor: str) -> list[str]:
    """Every spec label catalogued for a reactor, in display order."""
    from ui.equations_guide import REACTOR_EQUATIONS

    return [doc.label for _, entries in REACTOR_EQUATIONS[reactor] for doc in entries]
