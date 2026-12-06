# physics/tokamak/machines.py — Machine registry (ITER / SPARC geometry & anchors).
# Spec ref: TokamakSpec.md §3 (S1, S7) — per-machine reference design constants.
# A "machine" is just a named parameter set fed into the identical [T-n] equation set;
# COMPARE overlays both (INV-T10). All values come from config.TOK_MACHINES.

from __future__ import annotations

from dataclasses import dataclass

from config import (
    TOK_MACHINE_DEFAULT,
    TOK_MACHINE_ITER,
    TOK_MACHINE_SPARC,
    TOK_MACHINES,
)


@dataclass(frozen=True)
class Machine:
    """Immutable tokamak reference-design parameter set. Spec §3."""

    key: str            # registry key ("ITER" / "SPARC")
    label: str          # display label
    R0: float           # major radius [m]
    a: float            # minor radius [m]
    kappa: float        # elongation [-]
    delta: float        # triangularity [-]
    B0: float           # on-axis toroidal field [T]
    Ip: float           # plasma current [MA]
    P_aux_ref: float    # nominal auxiliary heating [MW]
    A_wall: float       # first-wall area [m^2]
    t_blanket: float    # blanket+shield standoff to TF coil [m]
    Q_ref: float        # target fusion gain [-]
    P_fus_ref: float    # target fusion power [MW]
    tauE_ref: float     # reference confinement time [s]
    f_prof: float       # profile-peaking factor [-] [CAL]
    fG_ref: float       # reference Greenwald fraction (default density slider) [-]
    Zeff_ref: float     # reference effective charge (default impurity slider) [-]

    @property
    def epsilon(self) -> float:
        """Inverse aspect ratio a / R0 [-]. Spec [T-8]."""
        return self.a / self.R0


def get_machine(key: str = TOK_MACHINE_DEFAULT) -> Machine:
    """
    Look up a machine parameter set by registry key. Spec §3.

    Args:
        key: 'ITER' or 'SPARC' (COMPARE is a UI concept, resolve to a concrete machine first)
    Returns:
        Machine dataclass with all reference-design constants.
    """
    if key not in TOK_MACHINES:
        raise KeyError(f"Unknown tokamak machine '{key}'; known: {list(TOK_MACHINES)}")
    m = TOK_MACHINES[key]
    return Machine(
        key=key,
        label=m["label"],
        R0=m["R0"],
        a=m["a"],
        kappa=m["kappa"],
        delta=m["delta"],
        B0=m["B0"],
        Ip=m["Ip"],
        P_aux_ref=m["P_aux_ref"],
        A_wall=m["A_wall"],
        t_blanket=m["t_blanket"],
        Q_ref=m["Q_ref"],
        P_fus_ref=m["P_fus_ref"],
        tauE_ref=m["tauE_ref"],
        f_prof=m["f_prof"],
        fG_ref=m["fG_ref"],
        Zeff_ref=m["Zeff_ref"],
    )


ITER: Machine = get_machine(TOK_MACHINE_ITER)
SPARC: Machine = get_machine(TOK_MACHINE_SPARC)
