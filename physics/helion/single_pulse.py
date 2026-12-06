"""Full single-pulse ODE assembly and phase term-activity map.

Implements FaithfulHelionSpec.md §3.3 ([H-7],[H-8]), §4 (Phase Map), and §9 Step 6.

Combines equilibrium [H-1..4], compression [H-5,6], energy balance [H-7,8],
equipartition [H-9], bremsstrahlung [H-10], transport [H-11], fusion [H-13,14]
into one ``dy/dt`` over the §2a 11-element state vector.  Integrates with
``solve_ivp``, ``method='Radau'``.

§4 phase collapse (distinct term-set audit):
    Formation, Acceleration, Merge — no distinct ODE term set; they set initial
    conditions only (bias field, v_merge, merge heating).  Collapsed to UI labels.

    Compression — physical: P_comp + [H-5..9] with dB_w/dt > 0.
    Burn        — physical: [H-7..11,13,14] with B_w held (P_comp = 0).
    Expansion   — physical: P_comp + [H-7..11] with dB_w/dt < 0.

    Recovery — [H-15] coil-energy accounting is Step 7 (gain.py); no distinct ODE
    terms beyond Expansion.  Collapsed to a UI label until [H-15] is wired.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

import config as cfg
from physics.helion.energy_balance import ion_electron_energy_rates, repartition_ti_te
from physics.helion.equilibrium import (
    avg_beta,
    h4_closed_temperatures,
    pressure_balance_residual,
    quasineutrality,
    separatrix_from_null,
)
from physics.helion.equipartition import merge_initial_temperatures
from physics.helion.fusion_power import (
    FusionPower,
    ProductRates,
    fusion_power_density,
    product_rates,
)
from physics.helion.radiation import bremsstrahlung_power
from physics.helion.state import (
    IDX_E_FUS_CUM,
    IDX_L_S,
    IDX_N_D,
    IDX_N_HE3,
    IDX_N_N_CUM,
    IDX_N_T,
    IDX_N_T_CUM,
    IDX_PSI_P,
    IDX_R_S,
    IDX_T_E,
    IDX_T_I,
    STATE_LEN,
    pack,
    unpack,
)
from physics.helion.transport import confinement_time, density_loss_rate, transport_power


class PulsePhaseId(str, Enum):
    """Runtime pulse segments with distinct ODE term sets."""

    COMPRESSION = "compression"
    BURN = "burn"
    EXPANSION = "expansion"


# §4 / [H-9] T_i–T_e closure selector — an engine PARAMETER, NOT a forked codepath.
# It only resolves which override VALUE feeds the single existing integration path:
#   None     — legacy passthrough: honor ``ti_te_ratio_override`` exactly as before
#              (the established L3 path; default → today's behavior is unchanged).
#   "seeded" — T_i,0 from v_merge·f_merge (set in :func:`initial_state` via [H-9]
#              ``merge_initial_temperatures``), then evolved by classical [H-9]
#              equipartition; the dial is INERT (override forced None). With the
#              parasitic inactive this is byte-identical to a Faithful run (gate 1).
#   "held"   — pin T_i/T_e to ``ti_te_ratio_override`` via the NAMED injected term
#              (``repartition_ti_te`` + the [H-9] override): a beyond-0D sustainment
#              ASSUMPTION (Lackner-contested; S5/S6, HelionTwoModeSpec.md §7), the same
#              honesty class as the proprietary η_DEC — never a model output.
# Computation for a given resolved override is identical across modes (single engine).
TIE_TE_MODES: tuple[str | None, ...] = (None, "seeded", "held")


@dataclass(frozen=True)
class CollapsedPhaseLabel:
    """§4 phase with no distinct ODE term set — UI label only."""

    name: str
    role: str
    collapsed_into: str


# §4 term-activity map — filled per Step 6 gate requirement.
PHYSICAL_PHASE_TERMS: dict[PulsePhaseId, dict] = {
    PulsePhaseId.COMPRESSION: {
        "active_H": ["H-1", "H-2", "H-3", "H-4", "H-5", "H-6", "H-7", "H-8", "H-9"],
        "driver": "dB_w/dt > 0 — linear ramp to B_w_peak",
        "sets": "T ∝ B_w^(4/5) via P_comp; geometry from ψ_p const",
        "distinct": True,
    },
    PulsePhaseId.BURN: {
        "active_H": ["H-1", "H-4", "H-7", "H-8", "H-9", "H-10", "H-11", "H-13", "H-14"],
        "driver": "B_w held at peak for t_hold",
        "sets": "E_fus_cum, N_n_cum, N_T_cum; fusion-heated plateau",
        "distinct": True,
    },
    PulsePhaseId.EXPANSION: {
        "active_H": ["H-1", "H-2", "H-3", "H-4", "H-5", "H-6", "H-7", "H-8", "H-9", "H-10", "H-11"],
        "driver": "dB_w/dt < 0 — linear ramp B_w_peak → B_w_final",
        "sets": "adiabatic cooling / W_exp precursor (full [H-15] in Step 7)",
        "distinct": True,
    },
}

COLLAPSED_PHASE_LABELS: tuple[CollapsedPhaseLabel, ...] = (
    CollapsedPhaseLabel(
        "formation",
        "[H-1..4] equilibrium — bias field sets n_0, ψ_p",
        "initial_state()",
    ),
    CollapsedPhaseLabel(
        "acceleration",
        "translation KE → v_merge driver input",
        "merge_initial_temperatures() via v_merge",
    ),
    CollapsedPhaseLabel(
        "merge",
        "supersonic merge heating sets T_i,0; T_e,0 = T_preheat",
        "merge_initial_temperatures()",
    ),
    CollapsedPhaseLabel(
        "recovery",
        "[H-15] flux-change coil recovery — accounting only, no extra ODE terms",
        "expansion + gain.py (Step 7)",
    ),
)


@dataclass
class PulseSchedule:
    """Piecewise-linear B_w(t) through compression → burn hold → expansion.

    Collapsed UI-label phases (formation, acceleration, merge) are applied only
    when building the initial state; they do not appear on the integration timeline.
    """

    B_w_0: float
    B_w_peak: float
    B_w_final: float
    t_compress: float
    t_hold: float
    t_expand: float
    t_quench: float | None = None
    t_quench_ramp: float = 0.0

    @property
    def has_quench(self) -> bool:
        return self.t_quench is not None and self.t_quench_ramp > 0.0

    @property
    def t_end(self) -> float:
        if self.has_quench:
            return float(self.t_quench) + self.t_quench_ramp + self.t_expand
        return self.t_compress + self.t_hold + self.t_expand

    @property
    def t_burn_start(self) -> float:
        return self.t_compress

    @property
    def t_burn_end(self) -> float:
        if self.has_quench:
            return float(self.t_quench)
        return self.t_compress + self.t_hold

    @property
    def t_expand_start(self) -> float:
        if self.has_quench:
            return float(self.t_quench) + self.t_quench_ramp
        return self.t_compress + self.t_hold

    def _B_pre_quench(self, t: float) -> float:
        """Field strength along the pre-quench compress/hold leg."""
        if self.t_compress > 0.0 and t <= self.t_compress:
            frac = min(float(t) / self.t_compress, 1.0)
            return self.B_w_0 + frac * (self.B_w_peak - self.B_w_0)
        return self.B_w_peak

    def phase_at(self, t: float) -> PulsePhaseId:
        if self.has_quench:
            tq = float(self.t_quench)
            if self.t_compress > 0.0 and t < min(self.t_compress, tq):
                return PulsePhaseId.COMPRESSION
            if t < tq:
                return PulsePhaseId.BURN
            return PulsePhaseId.EXPANSION
        if self.t_compress > 0.0 and t < self.t_burn_start:
            return PulsePhaseId.COMPRESSION
        if self.t_expand > 0.0 and t >= self.t_expand_start:
            return PulsePhaseId.EXPANSION
        return PulsePhaseId.BURN

    def B_w(self, t: float) -> float:
        t = float(t)
        if self.has_quench:
            tq = float(self.t_quench)
            if t < tq:
                return self._B_pre_quench(t)
            if t < tq + self.t_quench_ramp:
                frac = (t - tq) / self.t_quench_ramp if self.t_quench_ramp > 0.0 else 1.0
                B_q = self._B_pre_quench(tq)
                return B_q + frac * (self.B_w_final - B_q)
            return self.B_w_final
        if t <= self.t_compress:
            frac = t / self.t_compress if self.t_compress > 0.0 else 1.0
            return self.B_w_0 + frac * (self.B_w_peak - self.B_w_0)
        if t <= self.t_expand_start:
            return self.B_w_peak
        t_exp = t - self.t_expand_start
        if self.t_expand <= 0.0:
            return self.B_w_final
        frac = min(t_exp / self.t_expand, 1.0)
        return self.B_w_peak + frac * (self.B_w_final - self.B_w_peak)

    def dB_w_dt(self, t: float) -> float:
        t = float(t)
        if self.has_quench:
            tq = float(self.t_quench)
            if self.t_compress > 0.0 and t < min(self.t_compress, tq):
                return (self.B_w_peak - self.B_w_0) / self.t_compress
            if t < tq:
                return 0.0
            if t < tq + self.t_quench_ramp and self.t_quench_ramp > 0.0:
                B_q = self._B_pre_quench(tq)
                return (self.B_w_final - B_q) / self.t_quench_ramp
            return 0.0
        if self.t_compress > 0.0 and t < self.t_compress:
            return (self.B_w_peak - self.B_w_0) / self.t_compress
        if t < self.t_expand_start:
            return 0.0
        if self.t_expand > 0.0 and t < self.t_expand_start + self.t_expand:
            return (self.B_w_final - self.B_w_peak) / self.t_expand
        return 0.0


@dataclass
class PowerSnapshot:
    """Instantaneous power-density ledger [W/m³] for energy-balance auditing."""

    P_comp_i: float = 0.0
    P_comp_e: float = 0.0
    P_ei: float = 0.0
    P_brem: float = 0.0
    P_trans_i: float = 0.0
    P_trans_e: float = 0.0
    P_fus_i: float = 0.0
    P_fus_e: float = 0.0
    P_fus_total: float = 0.0
    P_fus_charged: float = 0.0    # [W/m³] recoverable charged-particle fusion power (§3.8)
    P_fus_neutron: float = 0.0    # [W/m³] neutron fusion power carried out of plasma (§3.8)
    dV_dt: float = 0.0
    phase: PulsePhaseId = PulsePhaseId.BURN


@dataclass
class EnergyLedger:
    """Whole-pulse integrated energy balance [J]."""

    W_comp_in: float
    W_comp_out: float
    E_fus: float
    E_brem: float
    E_trans_i: float
    E_trans_e: float
    E_ei_net_to_e: float
    delta_U_i: float
    delta_U_e: float
    residual: float
    relative_residual: float


def separatrix_radius(psi_p: float, B_w: float) -> float:
    """[H-3],[H-5] r_s from conserved ψ_p and instantaneous B_w."""
    r_o = float(np.sqrt(psi_p / (np.pi * B_w)))
    return separatrix_from_null(r_o)


def plasma_volume(r_s: float, l_s: float) -> float:
    """Separatrix-cylinder volume [m³]."""
    return float(np.pi * r_s ** 2 * l_s)


def _ion_thermal_weight(n_D: float, n_He3: float, n_T: float) -> float:
    """[H-4] n_i + n_e for 50/50 D:He³ (n_e/n_i = 1.5 when n_T = 0)."""
    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    return float(n_i + n_e)


def magnetic_pressure(B_w: float, r_s: float, r_w: float) -> float:
    """[H-4] ⟨β⟩·B_w²/(2μ₀) [Pa]."""
    beta = avg_beta(r_s, r_w)
    return float(beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0))


def elongation_length(r_s: float, elongation: float) -> float:
    """Separatrix length from elongation E = l_s/(2·r_s)."""
    return float(elongation * 2.0 * r_s)


def synchronize_geometry(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
    T_e: float,
    B_w: float,
    r_s: float,
    l_s: float,
    r_w: float,
) -> tuple[float, float, float]:
    """[H-4] Return (V, l_s, residual) with l_s adjusted toward pressure balance.

    Volume is V = π·r_s²·l_s.  When plasma and magnetic pressures disagree, l_s is
    nudged (volume scales at fixed r_s) — a 0D stand-in for profile adjustment.
    """
    V = plasma_volume(r_s, l_s)
    p_plasma = thermal_pressure(n_D, n_He3, n_T, T_i, T_e)
    p_mag = magnetic_pressure(B_w, r_s, r_w)
    residual = p_mag - p_plasma
    if p_plasma > 0.0 and r_s > 0.0:
        V_eq = p_mag / p_plasma * V
        l_s = V_eq / (np.pi * r_s ** 2)
        V = V_eq
    return float(V), float(l_s), float(residual)


def thermal_pressure(n_D: float, n_He3: float, n_T: float, T_i: float, T_e: float) -> float:
    """[H-4] Volume-averaged plasma pressure [Pa]."""
    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    return float((n_i * T_i + n_e * T_e) * cfg.HELION_KEV_J)


def density_from_inventory(N: float, V: float) -> float:
    """Number density from conserved particle inventory [m⁻³]."""
    return float(N / V) if V > 0.0 else 0.0


def volume_from_pressure_balance(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
    T_e: float,
    B_w: float,
    r_s: float,
    r_w: float,
    V_ref: float,
) -> float:
    """[H-4] V from ⟨β⟩·B_w²/(2μ₀) = plasma pressure (scales from V_ref)."""
    p_plasma = thermal_pressure(n_D, n_He3, n_T, T_i, T_e)
    if p_plasma <= 0.0:
        raise ValueError("[H-4] non-positive plasma pressure in volume solve")
    p_mag = magnetic_pressure(B_w, r_s, r_w)
    return float(V_ref * p_mag / p_plasma)


@dataclass
class ParticleInventory:
    """Conserved species inventories [count] — fixed at pulse start."""

    N_D: float
    N_He3: float
    N_T: float

    @classmethod
    def from_state(cls, y: NDArray[np.float64]) -> ParticleInventory:
        st = unpack(y)
        V = plasma_volume(st["r_s"], st["l_s"])
        return cls(
            N_D=st["n_D"] * V,
            N_He3=st["n_He3"] * V,
            N_T=st["n_T"] * V,
        )


def densities_from_inventory(
    inventory: ParticleInventory,
    V: float,
) -> tuple[float, float, float]:
    """Species densities from conserved inventories and volume [m⁻³]."""
    return (
        density_from_inventory(inventory.N_D, V),
        density_from_inventory(inventory.N_He3, V),
        density_from_inventory(inventory.N_T, V),
    )


def compression_volume(
    V_0: float,
    B_w: float,
    B_w_0: float,
) -> float:
    """[H-5],[H-6] V ∝ B_w^(-6/5) during adiabatic compression (ψ_p, N const)."""
    if B_w_0 <= 0.0:
        return V_0
    return float(V_0 * (B_w / B_w_0) ** (-6.0 / 5.0))


def compression_heating_rates(
    T_i: float,
    T_e: float,
    psi_p: float,
    B_w: float,
    dB_w_dt: float,
    r_w: float,
    V: float,
) -> tuple[float, float, float]:
    """[H-5],[H-6] Adiabatic compression temperature rates and implied dV/dt.

    Uses the Spencer FRC exponent form (single-T derivation applied per species
  when T_i/T_e is frozen on the compression timescale — Step 3 gate).

    Returns:
        (dT_i/dt [keV/s], dT_e/dt [keV/s], dV/dt [m³/s])
    """
    if abs(dB_w_dt) < 1.0e-30:
        return 0.0, 0.0, 0.0

    r_s = separatrix_radius(psi_p, B_w)
    xs2 = 2.0 * psi_p / (np.pi * r_w ** 2 * B_w)
    beta = 1.0 - 0.5 * xs2
    coeff = (2.0 / 5.0) * (2.0 - 0.5 * xs2) / (beta * B_w) * dB_w_dt
    dT_i_dt = coeff * T_i
    dT_e_dt = coeff * T_e
    dV_dt = -(6.0 / 5.0) * V / B_w * dB_w_dt if V > 0.0 else 0.0
    return float(dT_i_dt), float(dT_e_dt), float(dV_dt)


def compression_power_densities(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
    T_e: float,
    V: float,
    dV_dt: float,
) -> tuple[float, float]:
    """[H-7],[H-8] P_comp,α = −p_α · (dV/dt) / V per species [W/m³]."""
    if abs(dV_dt) < 1.0e-30 or V <= 0.0:
        return 0.0, 0.0
    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    p_i = n_i * cfg.HELION_KEV_J * T_i
    p_e = n_e * cfg.HELION_KEV_J * T_e
    P_comp_i = -p_i * dV_dt / V
    P_comp_e = -p_e * dV_dt / V
    return float(P_comp_i), float(P_comp_e)


_ZERO_FUSION = FusionPower(
    P_total=0.0,
    P_charged=0.0,
    P_neutron=0.0,
    P_fus_i=0.0,
    P_fus_e=0.0,
    P_dhe3=0.0,
    P_ddn=0.0,
    P_ddp=0.0,
    P_dt=0.0,
)

_ZERO_PRODUCTS = ProductRates(
    dE_fus_cum_dt=0.0,
    dN_n_cum_dt=0.0,
    dN_T_cum_dt=0.0,
    dn_T_dt=0.0,
    dN_He3_bred_dt=0.0,
)


def _h13_from_plasma_state(
    phase: PulsePhaseId,
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
    V: float,
) -> tuple[FusionPower, ProductRates]:
    """[H-13],[H-14] Fusion from §2a plasma state only; active during burn hold (§4).

    Uses live n_D, n_He3, n_T and ⟨σv⟩(T_i) from [H-12].  Compression work stays in
    P_comp ([H-7]/[H-8]); no dB_w/dt or dV/dt terms enter this path.
    """
    if phase != PulsePhaseId.BURN:
        return _ZERO_FUSION, _ZERO_PRODUCTS
    n_D = max(n_D, 0.0)
    n_He3 = max(n_He3, 0.0)
    n_T = max(n_T, 0.0)
    fp = fusion_power_density(n_D, n_He3, n_T, T_i, calibrated=True)
    prods = product_rates(n_D, n_He3, n_T, T_i, V)
    return fp, prods


def reaction_density_rates(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i: float,
) -> tuple[float, float, float]:
    """[H-13],[H-14] Species density source terms from fusion [m⁻³·s⁻¹]."""
    from physics.helion.fusion_power import _branch_rate_densities

    R_DHe3, R_DDn, R_DDp, R_DT = _branch_rate_densities(n_D, n_He3, n_T, T_i)
    dn_D = -R_DHe3 - R_DDn - R_DDp - R_DT
    dn_He3 = -R_DHe3 + R_DDn
    dn_T = R_DDp - R_DT
    return float(dn_D), float(dn_He3), float(dn_T)


def _temperature_ratio(T_i: float, T_e: float) -> float:
    """T_i/T_e with guard for vanishing or negative electron temperature."""
    return float(max(T_i, 1.0e-6) / max(T_e, 1.0e-6))


def h4_pressure_manifold_relative_error(
    n_i: float,
    n_e: float,
    T_i: float,
    T_e: float,
    B_w: float,
    r_s: float,
    r_w: float = cfg.HELION_R_W,
) -> float:
    """|[H-4] residual| / p_mag for a (n, T) pair — display-gate input.

    Compares raw [H-7]/[H-8] kinetic pressure to magnetic pressure ⟨β⟩·B_w²/(2μ₀).
    Near zero on the equilibrium manifold; grows when particle loss during a fixed-B
    burn hold drives the plasma off-manifold (Phase-8.5 diagnosis).

    Args:
        n_i:  total ion number density [m⁻³]
        n_e:  electron number density [m⁻³]
        T_i:  ion temperature [keV]
        T_e:  electron temperature [keV]
        B_w:  compression field [T]
        r_s:  separatrix radius [m]
        r_w:  wall/coil radius [m]
    Returns:
        |p_mag − p_kinetic| / p_mag [dimensionless]
    """
    r_s_eff = min(r_s, r_w * (1.0 - 1.0e-9))
    beta = avg_beta(r_s_eff, r_w)
    p_mag = beta * B_w ** 2 / (2.0 * cfg.HELION_MU_0)
    if p_mag <= 0.0:
        return float("inf")
    res = pressure_balance_residual(n_i, T_i, n_e, T_e, beta, B_w)
    return float(abs(res) / p_mag)


def project_h4_temperatures(
    y: NDArray[np.float64],
    B_w: float,
    r_w: float = cfg.HELION_R_W,
) -> NDArray[np.float64]:
    """[H-4] Project §2a temperatures onto the volume-averaged pressure manifold.

    Preserves T_i/T_e from the state; replaces T_i and T_e with the closed values
    that satisfy ⟨β⟩·B_w²/(2μ₀) = n̄_i·keV_J·T_i + n̄_e·keV_J·T_e.  Valid only while
    the integrated [H-7]/[H-8] state sits on that manifold (compression, burn-start).
    During a lossy fixed-B burn hold, transport and burnup drain particles at constant
    B_w; the closure holds p_mag fixed and back-solves T ∝ 1/n, inflating displayed
    T_i even though the plasma decompresses rather than heats (Phase-8.5 diagnosis).

    The ODE and σv kernel always use raw st["T_i"] — never this projection.  The
    display/KPI seam gates via :func:`display_state_for_kpi` (falls back to raw T_i
    when :data:`config.H4_PROJECTION_PRESSURE_TOL` is exceeded).
    """
    st = unpack(y)
    r_s = separatrix_radius(st["psi_p"], B_w)
    n_i = st["n_D"] + st["n_He3"] + st["n_T"]
    n_e = quasineutrality(st["n_D"], st["n_He3"], st["n_T"])
    T_ratio = _temperature_ratio(st["T_i"], st["T_e"])
    T_i, T_e = h4_closed_temperatures(n_i, n_e, T_ratio, B_w, r_s, r_w)
    return pack(
        n_D=st["n_D"],
        n_He3=st["n_He3"],
        n_T=st["n_T"],
        T_i=T_i,
        T_e=T_e,
        r_s=st["r_s"],
        l_s=st["l_s"],
        psi_p=st["psi_p"],
        E_fus_cum=st["E_fus_cum"],
        N_n_cum=st["N_n_cum"],
        N_T_cum=st["N_T_cum"],
    )


def display_state_for_kpi(
    y: NDArray[np.float64],
    B_w: float,
    r_w: float = cfg.HELION_R_W,
) -> NDArray[np.float64]:
    """Display/KPI state: gated [H-4] projection or raw [H-7]/[H-8] temperatures.

    When raw (T_i, T_e) satisfy [H-4] within
    :data:`config.H4_PROJECTION_PRESSURE_TOL`, returns the [H-4] closed projection
    (valid at compression end and burn-start, where raw and projected agree to ≲2%).
    When particle loss has driven the state off the pressure manifold during the
    fixed-B burn hold, returns the integrated state unchanged — raw T_i is what σv
    consumes and what the plasma actually reaches (Phase-8.5 diagnosis, verdict c).

    Does not affect the ODE integrator or fusion kernel.
    """
    st = unpack(y)
    n_i = st["n_D"] + st["n_He3"] + st["n_T"]
    n_e = quasineutrality(st["n_D"], st["n_He3"], st["n_T"])
    rel_err = h4_pressure_manifold_relative_error(
        n_i, n_e, st["T_i"], st["T_e"], B_w, st["r_s"], r_w,
    )
    if rel_err <= cfg.H4_PROJECTION_PRESSURE_TOL:
        return project_h4_temperatures(y, B_w, r_w)
    return np.asarray(y, dtype=np.float64).copy()


def power_snapshot(
    y: NDArray[np.float64],
    schedule: PulseSchedule,
    t: float,
    r_w: float = cfg.HELION_R_W,
    V_0: float | None = None,
    inventory: ParticleInventory | None = None,
) -> PowerSnapshot:
    """Instantaneous power ledger at state ``y`` and time ``t``."""
    st = unpack(y)
    B_w = schedule.B_w(t)
    dB_w_dt = schedule.dB_w_dt(t)
    phase = schedule.phase_at(t)

    if V_0 is not None and inventory is not None:
        if phase in (PulsePhaseId.COMPRESSION, PulsePhaseId.EXPANSION):
            V = compression_volume(V_0, B_w, schedule.B_w_0)
            n_D, n_He3, n_T = densities_from_inventory(inventory, V)
        elif phase == PulsePhaseId.BURN:
            V = compression_volume(V_0, B_w, schedule.B_w_0)
            n_D, n_He3, n_T = st["n_D"], st["n_He3"], st["n_T"]
        else:
            V = plasma_volume(st["r_s"], st["l_s"])
            n_D, n_He3, n_T = st["n_D"], st["n_He3"], st["n_T"]
    else:
        V = plasma_volume(st["r_s"], st["l_s"])
        n_D, n_He3, n_T = st["n_D"], st["n_He3"], st["n_T"]

    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    r_s = separatrix_radius(st["psi_p"], B_w)

    if phase in (PulsePhaseId.COMPRESSION, PulsePhaseId.EXPANSION):
        _, _, dV_dt = compression_heating_rates(
            st["T_i"], st["T_e"], st["psi_p"], B_w, dB_w_dt, r_w, V,
        )
        P_comp_i, P_comp_e = compression_power_densities(
            n_D, n_He3, n_T, st["T_i"], st["T_e"], V, dV_dt,
        )
    else:
        dV_dt = 0.0
        P_comp_i = P_comp_e = 0.0

    tau_E = confinement_time(r_s, st["T_i"], B_w)
    P_brem = bremsstrahlung_power(n_D, n_He3, n_T, st["T_e"])
    if phase == PulsePhaseId.BURN:
        P_trans_i = transport_power(n_i, st["T_i"], tau_E)
        P_trans_e = transport_power(n_e, st["T_e"], tau_E)
    else:
        P_trans_i = P_trans_e = 0.0
    fp, _ = _h13_from_plasma_state(
        phase, st["n_D"], st["n_He3"], st["n_T"], st["T_i"], V,
    )

    from physics.helion.equipartition import equipartition_power
    P_ei = equipartition_power(n_D, n_He3, n_T, st["T_i"], st["T_e"])

    return PowerSnapshot(
        P_comp_i=P_comp_i,
        P_comp_e=P_comp_e,
        P_ei=P_ei,
        P_brem=P_brem,
        P_trans_i=P_trans_i,
        P_trans_e=P_trans_e,
        P_fus_i=fp.P_fus_i,
        P_fus_e=fp.P_fus_e,
        P_fus_total=fp.P_total,
        P_fus_charged=fp.P_charged,
        P_fus_neutron=fp.P_neutron,
        dV_dt=dV_dt,
        phase=phase,
    )


def single_pulse_derivative(
    t: float,
    y: NDArray[np.float64],
    schedule: PulseSchedule,
    inventory: ParticleInventory,
    V_0: float,
    r_w: float = cfg.HELION_R_W,
    phase_override: PulsePhaseId | None = None,
    ti_te_ratio_override: float | None = None,
) -> NDArray[np.float64]:
    """[H-7],[H-8] Full §2a state derivative for one Helion FRC pulse.

    Args:
        t:         time [s]
        y:         state vector length 11 [§2a units]
        schedule:  piecewise B_w(t) driver
        inventory: species inventories conserved during adiabatic legs
        V_0:       initial separatrix volume [m³] (reference for compression scaling)
        r_w:       wall/coil radius [m]
        phase_override: force §4 phase (partitioned adiabatic legs avoid schedule
            boundary discontinuities at t_compress / t_expand_start)
        ti_te_ratio_override: L3 [H-9] assumption (S5/S6) — if not None, hold T_i/T_e
            during the BURN hold via the ratio-holding P_ei (see energy_balance.py);
            applied only on burn, where classical equipartition would re-collapse it.
    Returns:
        dy/dt [state units/s]
    """
    st = unpack(y)
    B_w = schedule.B_w(t)
    dB_w_dt = schedule.dB_w_dt(t)
    phase = phase_override if phase_override is not None else schedule.phase_at(t)

    T_ratio = _temperature_ratio(st["T_i"], st["T_e"])
    psi_p = st["psi_p"]
    r_s = separatrix_radius(psi_p, B_w)
    l_s = st["l_s"]

    # --- Adiabatic compression / expansion geometry [H-5] ---
    dpsi_p_dt = 0.0
    dr_s_dt = 0.0
    dl_s_dt = 0.0
    dV_dt = 0.0
    P_comp_i = P_comp_e = 0.0
    P_trans_i = P_trans_e = 0.0
    dn_i_trans_dt = 0.0
    dn_e_trans_dt = 0.0

    if phase in (PulsePhaseId.COMPRESSION, PulsePhaseId.EXPANSION):
        V = compression_volume(V_0, B_w, schedule.B_w_0)
        n_D_alg, n_He3_alg, n_T_alg = densities_from_inventory(inventory, V)
        r_s_alg = separatrix_radius(psi_p, B_w)
        l_s_alg = V / (np.pi * r_s_alg ** 2) if r_s_alg > 0.0 else l_s
        n_D, n_He3, n_T = n_D_alg, n_He3_alg, n_T_alg
        r_s = r_s_alg
        l_s = l_s_alg
        n_i = n_D + n_He3 + n_T
        n_e = quasineutrality(n_D, n_He3, n_T)
        T_i, T_e = h4_closed_temperatures(n_i, n_e, T_ratio, B_w, r_s, r_w)
        _, _, dV_dt = compression_heating_rates(
            T_i, T_e, psi_p, B_w, dB_w_dt, r_w, V,
        )
        P_comp_i, P_comp_e = compression_power_densities(
            n_D, n_He3, n_T, T_i, T_e, V, dV_dt,
        )
        tau_sync = max(schedule.t_compress, schedule.t_expand, 1.0e-6) / 50.0
        dn_D_dt = (n_D_alg - st["n_D"]) / tau_sync
        dn_He3_dt = (n_He3_alg - st["n_He3"]) / tau_sync
        dn_T_dt = (n_T_alg - st["n_T"]) / tau_sync
        dr_s_dt = (r_s_alg - st["r_s"]) / tau_sync
        dl_s_dt = (l_s_alg - st["l_s"]) / tau_sync
    else:
        # Burn: densities and temperatures from §2a state; [H-4] applied at output via projection
        V = compression_volume(V_0, B_w, schedule.B_w_0)
        n_D = max(st["n_D"], 0.0)
        n_He3 = max(st["n_He3"], 0.0)
        n_T = max(st["n_T"], 0.0)
        T_i, T_e = st["T_i"], st["T_e"]
        l_s = V / (np.pi * r_s ** 2) if r_s > 0.0 else l_s
        dl_s_dt = 0.0
        dr_s_dt = (separatrix_radius(psi_p, B_w) - st["r_s"]) / max(schedule.t_hold, 1.0e-8)
        n_i = n_D + n_He3 + n_T
        n_e = quasineutrality(n_D, n_He3, n_T)
        tau_N = confinement_time(r_s, T_i, B_w)
        dn_D_loss = density_loss_rate(n_D, tau_N)
        dn_He3_loss = density_loss_rate(n_He3, tau_N)
        dn_T_loss = density_loss_rate(n_T, tau_N)
        rd_D, rd_He3, rd_T = reaction_density_rates(n_D, n_He3, n_T, T_i)
        dn_D_dt = dn_D_loss + rd_D
        dn_He3_dt = dn_He3_loss + rd_He3
        dn_T_dt = dn_T_loss + rd_T
        P_trans_i = transport_power(n_i, T_i, tau_N)
        P_trans_e = transport_power(n_e, T_e, tau_N)
        dn_i_trans_dt = dn_D_loss + dn_He3_loss + dn_T_loss
        dn_e_trans_dt = dn_D_loss + 2.0 * dn_He3_loss + dn_T_loss

  # [H-10] inactive during fast compression (§4); active on burn hold and expansion
    P_brem = (
        bremsstrahlung_power(n_D, n_He3, n_T, T_e)
        if phase in (PulsePhaseId.BURN, PulsePhaseId.EXPANSION)
        else 0.0
    )
    fp, prods = _h13_from_plasma_state(phase, n_D, n_He3, n_T, T_i, V)

    dn_i_dt = dn_D_dt + dn_He3_dt + dn_T_dt
    dn_e_dt = dn_D_dt + 2.0 * dn_He3_dt + dn_T_dt  # [H-1]

    # --- Temperature ODEs [H-7],[H-8]; [H-4] closure via sync (adiabatic) / projection (burn KPI) ---
    # L3 [H-9] override holds T_i/T_e against classical collapse only on the burn hold
    # (where τ_eq ≪ t_hold); compression/expansion keep classical equipartition.
    ti_te_override = (
        ti_te_ratio_override if phase == PulsePhaseId.BURN else None
    )
    dT_i_dt, dT_e_dt = ion_electron_energy_rates(
        T_i,
        T_e,
        n_D,
        n_He3,
        n_T,
        P_comp_i=P_comp_i,
        P_comp_e=P_comp_e,
        P_trans_i=P_trans_i,
        P_trans_e=P_trans_e,
        P_brem=P_brem,
        P_fus_i=fp.P_fus_i,
        P_fus_e=fp.P_fus_e,
        dn_i_dt=dn_i_trans_dt if phase == PulsePhaseId.BURN else 0.0,
        dn_e_dt=dn_e_trans_dt if phase == PulsePhaseId.BURN else 0.0,
        ti_te_ratio_override=ti_te_override,
    )

    dydt = np.zeros(STATE_LEN, dtype=np.float64)
    dydt[IDX_N_D] = dn_D_dt
    dydt[IDX_N_HE3] = dn_He3_dt
    dydt[IDX_N_T] = dn_T_dt
    dydt[IDX_T_I] = dT_i_dt
    dydt[IDX_T_E] = dT_e_dt
    dydt[IDX_R_S] = dr_s_dt
    dydt[IDX_L_S] = dl_s_dt
    dydt[IDX_PSI_P] = dpsi_p_dt
    dydt[IDX_E_FUS_CUM] = prods.dE_fus_cum_dt
    dydt[IDX_N_N_CUM] = prods.dN_n_cum_dt
    dydt[IDX_N_T_CUM] = prods.dN_T_cum_dt
    return dydt


def initial_state(
    B_w_0: float,
    r_s_0: float,
    elongation: float,
    v_merge: float,
    f_merge: float = 1.0,
    fill_density: float = 1.0,
    r_w: float = cfg.HELION_R_W,
    T_preheat_keV: float | None = None,
) -> NDArray[np.float64]:
    """Build §2a initial state after collapsed formation/acceleration/merge phases.

    Formation [H-1..4]: equilibrium at bias field B_w_0; n_i from pressure balance.
    Merge (collapsed UI label): T_i,0 from v_merge via merge_initial_temperatures().

    Args:
        B_w_0:         initial compression/bias field [T]
        r_s_0:         initial separatrix radius [m]
        elongation:    l_s / (2·r_s) [—]
        v_merge:       merge velocity [m/s]
        f_merge:       merge symmetry efficiency [—]
        fill_density:  n₀ scale factor on formation inventories [—] (§2b)
        r_w:           wall radius [m]
        T_preheat_keV: electron preheat [keV]
    Returns:
        y0: packed §2a state vector
    """
    if T_preheat_keV is None:
        T_preheat_keV = float(cfg.HELION_T_PREHEAT)

    l_s_0 = elongation_length(r_s_0, elongation)
    r_o = r_s_0 / np.sqrt(2.0)
    psi_p = B_w_0 * np.pi * r_o ** 2

    # [H-9] §4 Merge row: ion KE thermalizes; electrons stay at T_preheat (no merge term).
    T_i_merge, T_e_merge = merge_initial_temperatures(v_merge, f_merge, T_preheat_keV)

    # [H-4] n̄_i from fill_density × pressure budget at merge temperatures (T not rescaled).
    p_mag = magnetic_pressure(B_w_0, r_s_0, r_w)
    thermal_weight = T_i_merge + 1.5 * T_e_merge  # 50/50 D:He³: n_e/n_i = 1.5
    n_i_0 = fill_density * p_mag / (cfg.HELION_KEV_J * thermal_weight)
    n_D = cfg.HELION_FUEL_MIX_D * n_i_0
    n_He3 = cfg.HELION_FUEL_MIX_HE3 * n_i_0
    n_T = 0.0

    return pack(
        n_D=float(n_D),
        n_He3=float(n_He3),
        n_T=n_T,
        T_i=T_i_merge,
        T_e=T_e_merge,
        r_s=r_s_0,
        l_s=l_s_0,
        psi_p=float(psi_p),
        E_fus_cum=0.0,
        N_n_cum=0.0,
        N_T_cum=0.0,
    )


# Indices integrated during adiabatic legs (geometry/density are algebraic [H-5])
_DYNAMIC_ADIABATIC: tuple[int, ...] = (
    IDX_T_I,
    IDX_T_E,
    IDX_E_FUS_CUM,
    IDX_N_N_CUM,
    IDX_N_T_CUM,
)


def sync_adiabatic_state(
    y_dynamic: NDArray[np.float64],
    t: float,
    schedule: PulseSchedule,
    inventory: ParticleInventory,
    V_0: float,
    psi_p: float,
) -> NDArray[np.float64]:
    """[H-5] Rebuild full §2a state during compression/expansion legs.

    n, r_s, l_s follow from conserved N, ψ_p, and B_w(t).  Temperatures are
    projected onto the [H-4] volume-averaged pressure manifold (preserving T_i/T_e
    from the integrated dynamic subset) before packing the §2a vector.
    """
    B_w = schedule.B_w(t)
    r_s = separatrix_radius(psi_p, B_w)
    V = compression_volume(V_0, B_w, schedule.B_w_0)
    n_D, n_He3, n_T = densities_from_inventory(inventory, V)
    l_s = V / (np.pi * r_s ** 2) if r_s > 0.0 else 0.0
    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    T_ratio = _temperature_ratio(float(y_dynamic[0]), float(y_dynamic[1]))
    T_i, T_e = h4_closed_temperatures(n_i, n_e, T_ratio, B_w, r_s)
    return pack(
        n_D=n_D,
        n_He3=n_He3,
        n_T=n_T,
        T_i=T_i,
        T_e=T_e,
        r_s=r_s,
        l_s=l_s,
        psi_p=psi_p,
        E_fus_cum=float(y_dynamic[2]),
        N_n_cum=float(y_dynamic[3]),
        N_T_cum=float(y_dynamic[4]),
    )


def _integrate_adiabatic_segment(
    y0: NDArray[np.float64],
    t0: float,
    t1: float,
    schedule: PulseSchedule,
    inventory: ParticleInventory,
    V_0: float,
    r_w: float,
    max_step: float,
    phase: PulsePhaseId,
):
    """Radau integration on the dynamic subset for one adiabatic leg."""
    psi_p = float(y0[IDX_PSI_P])
    y_dyn0 = y0[list(_DYNAMIC_ADIABATIC)]

    def rhs(t: float, y_dyn: NDArray[np.float64]) -> NDArray[np.float64]:
        y_full = sync_adiabatic_state(y_dyn, t, schedule, inventory, V_0, psi_p)
        return single_pulse_derivative(
            t, y_full, schedule, inventory, V_0, r_w, phase_override=phase,
        )[list(_DYNAMIC_ADIABATIC)]

    sol = solve_ivp(
        rhs,
        (t0, t1),
        y_dyn0,
        method="Radau",
        rtol=cfg.ODE_RTOL,
        atol=cfg.ODE_ATOL,
        max_step=max_step,
        dense_output=True,
    )
    if not sol.success:
        raise RuntimeError(f"[Step 6] Adiabatic leg failed: {sol.message}")
    y_end = sync_adiabatic_state(sol.y[:, -1], t1, schedule, inventory, V_0, psi_p)
    return sol, y_end


def _integrate_burn_segment(
    y0: NDArray[np.float64],
    t0: float,
    t1: float,
    schedule: PulseSchedule,
    inventory: ParticleInventory,
    V_0: float,
    r_w: float,
    max_step: float,
    ti_te_ratio_override: float | None = None,
):
    """Radau integration on the full §2a vector during the burn hold."""

    def rhs(t: float, y: NDArray[np.float64]) -> NDArray[np.float64]:
        return single_pulse_derivative(
            t, y, schedule, inventory, V_0, r_w,
            ti_te_ratio_override=ti_te_ratio_override,
        )

    sol = solve_ivp(
        rhs,
        (t0, t1),
        y0,
        method="Radau",
        rtol=cfg.ODE_RTOL,
        atol=cfg.ODE_ATOL,
        max_step=max_step,
        dense_output=True,
    )
    if not sol.success:
        raise RuntimeError(f"[Step 6] Burn leg failed: {sol.message}")
    return sol, sol.y[:, -1]


def burn_entry_confinement_time(
    y0: NDArray[np.float64],
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    inventory: ParticleInventory | None = None,
    V_0: float | None = None,
) -> float:
    """[H-11] Energy-confinement time τ_E at burn entry (end of compression) [s].

    FaithfulHelionSpec.md §2b (t_hold "bounded by τ_E") + §3.6 [H-11]. The burn-entry
    state is fixed by the adiabatic compression leg alone and does NOT depend on
    t_hold, so this is the well-defined runtime clamp target for the burn window. It
    matches the burn-peak τ_E surfaced in the KPI panel to within ~0.3% (peak fusion
    sits at burn entry). Returns +inf for degenerate states so the caller no-ops.

    Args:
        y0:        initial §2a state
        schedule:  B_w(t) piecewise schedule
        r_w:       wall/coil radius [m]
        inventory: conserved particle inventory (rebuilt from y0 if None)
        V_0:       initial separatrix volume [m³] (rebuilt from y0 if None)
    Returns:
        τ_E at burn entry [s]
    """
    if inventory is None:
        inventory = ParticleInventory.from_state(y0)
    if V_0 is None:
        st0 = unpack(y0)
        V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    if schedule.t_compress > 0.0:
        max_step = max(schedule.t_compress / 20.0, 1.0e-8)
        _, y_burn = _integrate_adiabatic_segment(
            y0, 0.0, schedule.t_compress, schedule, inventory, V_0, r_w,
            max_step, PulsePhaseId.COMPRESSION,
        )
        t_be = schedule.t_compress
    else:
        y_burn, t_be = y0, 0.0
    st = unpack(y_burn)
    return confinement_time(st["r_s"], st["T_i"], schedule.B_w(t_be))


def run_single_pulse(
    y0: NDArray[np.float64],
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    n_points: int = 500,
    ti_te_ratio_override: float | None = None,
    tie_te_mode: str | None = None,
):
    """Integrate the full single-pulse ODE with Radau. FaithfulHelionSpec.md Step 6.

    Uses partitioned integration: adiabatic compression/expansion legs integrate
    only (T_i, T_e, E_fus_cum, N_n_cum, N_T_cum) while n, r_s, l_s are rebuilt
    algebraically each step [H-5].  The burn hold integrates the full §2a vector.

    Args:
        y0:        initial §2a state
        schedule:  B_w(t) piecewise schedule
        r_w:       wall radius [m]
        n_points:  output time samples
        ti_te_ratio_override: L3 [H-9] assumption (S5/S6). None or ≤ TI_TE_RATIO_FLOOR
            → classical equipartition (Faithful Mode / Exploration-at-floor, override
            inactive). When > floor, the value is clamped to TI_TE_RATIO_CEILING and,
            at burn entry, T_i/T_e is repartitioned to it at fixed total thermal energy
            (``repartition_ti_te``) and held through the burn via the [H-9] override.
            This parameterizes the Lackner-contested ratio — an ASSUMPTION, not output.
        tie_te_mode: §4/[H-9] closure selector ∈ :data:`TIE_TE_MODES` (None/"seeded"/
            "held"). A PARAMETER, not a fork — it only resolves which override value
            feeds the path below. None = legacy passthrough (unchanged). "seeded" forces
            the dial inert (classical [H-9] from the merge-seeded T_i,0). "held" passes
            the dial through as the explicit beyond-0D sustainment assumption (S5/S6).
    Returns:
        scipy OdeResult with .t [s] and .y [11 × n_points]
    Raises:
        RuntimeError if integration fails
    """
    if tie_te_mode not in TIE_TE_MODES:
        raise ValueError(f"tie_te_mode {tie_te_mode!r} not in {TIE_TE_MODES}")
    # tie_te_mode resolves the effective override for the SINGLE integration path
    # (no fork): "seeded" forces the dial inert (classical [H-9] evolution); None and
    # "held" pass ti_te_ratio_override through unchanged. For a given effective value
    # the computation is identical — None is legacy passthrough, "held" is the same
    # value under the explicit §7 named-assumption framing.
    effective_override = None if tie_te_mode == "seeded" else ti_te_ratio_override
    # L3 activation: floor (and below) means override inactive — identical to Faithful.
    # Hypothetical held mode uses the wider HELION_HYP_TI_TE_RATIO band [1, 15].
    if tie_te_mode == "held":
        if effective_override is not None and float(effective_override) >= cfg.HELION_HYP_TI_TE_RATIO_LO:
            ti_te_active = min(float(effective_override), cfg.HELION_HYP_TI_TE_RATIO_HI)
        else:
            ti_te_active = None
    elif effective_override is not None and effective_override > cfg.TI_TE_RATIO_FLOOR:
        ti_te_active = min(float(effective_override), cfg.TI_TE_RATIO_CEILING)
    else:
        ti_te_active = None
    inventory = ParticleInventory.from_state(y0)
    st0 = unpack(y0)
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])

    # [H-11] τ_E is reported as a DIAGNOSTIC, not applied as a clamp (owner decision
    # 2026-07-06). The former FaithfulHelionSpec.md §2b "t_hold bounded by τ_E" hard
    # cutoff is removed: the burn-hold RHS already decays density and temperature at the
    # particle-loss rate τ_N ([H-11]; see the burn branch of _pulse_rhs), so the ODE
    # models the plasma leaking away on its own — the requested t_hold is integrated in
    # full and fusion tapers naturally as the plasma decays. The interactive slider is
    # bounded to a few τ_E (config.HELION_UI_T_HOLD_LO..HI, ~10–50 µs) so the honored
    # hold stays within a physically bounded overrun. τ_E (burn-entry confinement time)
    # is still surfaced on the run for the UI readout and Lawson diagnostics.
    t_hold_requested = float(schedule.t_hold)
    tau_E_clamp = burn_entry_confinement_time(y0, schedule, r_w, inventory, V_0)
    t_hold_clamped = False  # clamp removed; slider is always honored within its UI bounds

    t_end = schedule.t_end

    phase_durations: list[float] = []
    if schedule.t_compress > 0.0:
        phase_durations.append(schedule.t_compress)
    if schedule.t_burn_end > schedule.t_burn_start:
        phase_durations.append(schedule.t_burn_end - schedule.t_burn_start)
    if schedule.t_end > schedule.t_expand_start:
        phase_durations.append(schedule.t_end - schedule.t_expand_start)
    max_step = min(phase_durations) / 20.0 if phase_durations else 1.0e-5
    max_step = max(max_step, 1.0e-8)

    segments: list[tuple[float, float, PulsePhaseId]] = []
    if schedule.t_compress > 0.0:
        segments.append((0.0, schedule.t_compress, PulsePhaseId.COMPRESSION))
    if schedule.t_burn_end > schedule.t_burn_start:
        segments.append((schedule.t_burn_start, schedule.t_burn_end, PulsePhaseId.BURN))
    if schedule.t_end > schedule.t_expand_start:
        segments.append((schedule.t_expand_start, schedule.t_end, PulsePhaseId.EXPANSION))

    if not segments:
        segments.append((0.0, t_end, PulsePhaseId.BURN))

    y_curr = y0.copy()
    dense_sols = []

    for t0, t1, phase in segments:
        if t1 <= t0:
            continue
        if phase in (PulsePhaseId.COMPRESSION, PulsePhaseId.EXPANSION):
            sol_seg, y_curr = _integrate_adiabatic_segment(
                y_curr, t0, t1, schedule, inventory, V_0, r_w, max_step, phase,
            )
        else:
            # L3 [H-9] assumption injection: establish the dialed T_i/T_e at burn
            # entry by an energy-conserving repartition, then hold it through the burn.
            if ti_te_active is not None:
                st = unpack(y_curr)
                n_i = st["n_D"] + st["n_He3"] + st["n_T"]
                n_e = quasineutrality(st["n_D"], st["n_He3"], st["n_T"])
                T_i_new, T_e_new = repartition_ti_te(
                    n_i, n_e, st["T_i"], st["T_e"], ti_te_active,
                )
                y_curr = y_curr.copy()
                y_curr[IDX_T_I] = T_i_new
                y_curr[IDX_T_E] = T_e_new
            sol_seg, y_curr = _integrate_burn_segment(
                y_curr, t0, t1, schedule, inventory, V_0, r_w, max_step,
                ti_te_ratio_override=ti_te_active,
            )
        dense_sols.append((t0, t1, phase, sol_seg))

    if n_points <= 0:
        n_points = 2
    t_eval = np.linspace(0.0, t_end, n_points)
    y_eval = np.zeros((STATE_LEN, n_points), dtype=np.float64)
    psi_p = float(y0[IDX_PSI_P])

    for k, t in enumerate(t_eval):
        for t0, t1, phase, sol_seg in dense_sols:
            if t0 <= t <= t1 or (k == n_points - 1 and t1 == t_end):
                if t < t0 or t > t1:
                    continue
                if phase in (PulsePhaseId.COMPRESSION, PulsePhaseId.EXPANSION):
                    y_dyn = sol_seg.sol(t)
                    y_eval[:, k] = sync_adiabatic_state(
                        y_dyn, t, schedule, inventory, V_0, psi_p,
                    )
                else:
                    y_eval[:, k] = sol_seg.sol(t)
                break

    from types import SimpleNamespace
    return SimpleNamespace(
        t=t_eval, y=y_eval, success=True, message="partitioned Radau OK",
        schedule=schedule,                  # requested schedule (no τ_E clamp applied)
        t_hold_requested=t_hold_requested,  # requested burn window == honored t_hold [s]
        tau_E_clamp=float(tau_E_clamp),     # burn-entry τ_E — DIAGNOSTIC only (not applied)
        t_hold_clamped=bool(t_hold_clamped),  # always False (clamp removed)
    )


def species_thermal_energy(y: NDArray[np.float64]) -> tuple[float, float]:
    """Ion and electron thermal energy content [J] from state vector."""
    st = unpack(y)
    V = plasma_volume(st["r_s"], st["l_s"])
    n_i = st["n_D"] + st["n_He3"] + st["n_T"]
    n_e = quasineutrality(st["n_D"], st["n_He3"], st["n_T"])
    U_i = 1.5 * n_i * cfg.HELION_KEV_J * st["T_i"] * V
    U_e = 1.5 * n_e * cfg.HELION_KEV_J * st["T_e"] * V
    return float(U_i), float(U_e)


def compute_energy_ledger(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    y0: NDArray[np.float64] | None = None,
) -> EnergyLedger:
    """Whole-pulse energy balance from integrated power terms [J].

    Closes [H-7]/[H-8] with variable density during burn:
        W_comp,in − W_comp,out + E_fus,charged − E_brem − E_trans ≈ ΔU_i + ΔU_e
    Neutron fusion energy (P_neutron) is tracked in E_fus_cum but does not heat
    the plasma — only E_fus,charged enters the thermal balance.
    Equipartition P_ei exchanges energy between species and nets to zero over both.
    """
    t = sol.t
    y = sol.y
    if y0 is not None:
        inventory = ParticleInventory.from_state(y0)
        st0 = unpack(y0)
        V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    else:
        inventory = None
        V_0 = None

    U_i_0, U_e_0 = species_thermal_energy(y[:, 0])
    U_i_f, U_e_f = species_thermal_energy(y[:, -1])

    W_comp_in = W_comp_out = 0.0
    E_brem = E_trans_i = E_trans_e = 0.0
    E_fus_charged = 0.0
    E_ei_to_e = 0.0

    for k in range(len(t) - 1):
        dt = t[k + 1] - t[k]
        snap = power_snapshot(y[:, k], schedule, t[k], r_w, V_0, inventory)
        V = plasma_volume(float(y[IDX_R_S, k]), float(y[IDX_L_S, k]))
        dW = snap.P_comp_i * V * dt
        if dW > 0.0:
            W_comp_in += dW
        else:
            W_comp_out += abs(dW)
        dW_e = snap.P_comp_e * V * dt
        if dW_e > 0.0:
            W_comp_in += dW_e
        else:
            W_comp_out += abs(dW_e)
        E_brem += snap.P_brem * V * dt
        E_trans_i += snap.P_trans_i * V * dt
        E_trans_e += snap.P_trans_e * V * dt
        E_fus_charged += (snap.P_fus_i + snap.P_fus_e) * V * dt
        E_ei_to_e += snap.P_ei * V * dt

    E_fus = float(y[IDX_E_FUS_CUM, -1] - y[IDX_E_FUS_CUM, 0])
    delta_U_i = U_i_f - U_i_0
    delta_U_e = U_e_f - U_e_0

    lhs = W_comp_in - W_comp_out + E_fus_charged - E_brem - E_trans_i - E_trans_e
    rhs = delta_U_i + delta_U_e
    residual = lhs - rhs
    scale = max(abs(lhs), abs(rhs), 1.0)
    rel = abs(residual) / scale

    return EnergyLedger(
        W_comp_in=W_comp_in,
        W_comp_out=W_comp_out,
        E_fus=E_fus,
        E_brem=E_brem,
        E_trans_i=E_trans_i,
        E_trans_e=E_trans_e,
        E_ei_net_to_e=E_ei_to_e,
        delta_U_i=delta_U_i,
        delta_U_e=delta_U_e,
        residual=residual,
        relative_residual=rel,
    )


@dataclass(frozen=True)
class PulseTraces:
    """Per-sample diagnostic time series for one pulse (UI/KPI surfacing).

    Derived from the §2a trajectory + [H-9]/[H-13] power densities; carries NO new
    state. Power densities are [W/m³]; temperatures [keV]; E_fus_cum [J].
    P_fus_total = P_fus_charged + P_fus_neutron (exhaustive split, §3.8).
    """

    t: NDArray[np.float64]              # [s] time samples
    T_i: NDArray[np.float64]            # [keV] ion temperature
    T_e: NDArray[np.float64]            # [keV] electron temperature
    T_ratio: NDArray[np.float64]        # [—] T_i/T_e (the contested R7a/R7c ratio, §7)
    P_ei: NDArray[np.float64]           # [W/m³] [H-9] ion→electron equipartition power
    P_fus_total: NDArray[np.float64]    # [W/m³] [H-13] total fusion power density
    P_fus_charged: NDArray[np.float64]  # [W/m³] recoverable charged-particle power (§3.8)
    P_fus_neutron: NDArray[np.float64]  # [W/m³] neutron power carried out of plasma (§3.8)
    E_fus_cum: NDArray[np.float64]      # [J] cumulative fusion energy released [H-14]


def pulse_power_traces(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    y0: NDArray[np.float64] | None = None,
) -> PulseTraces:
    """Build per-sample T_i, T_e, T_i/T_e, P_ei, P_fus (charged/neutron split), E_fus.

    Re-uses :func:`power_snapshot` (same density reconstruction as the Step-6 energy
    ledger) so the emitted traces are consistent with the closing energy balance.

    Args:
        sol:      run result with ``.t`` [s] and ``.y`` [STATE_LEN × n]
        schedule: the run's B_w(t) schedule
        r_w:      wall radius [m]
        y0:       initial §2a state (enables variable-density reconstruction)
    Returns:
        PulseTraces with all series as float64 arrays
    """
    t = np.asarray(sol.t, dtype=np.float64)
    y = np.asarray(sol.y, dtype=np.float64)
    n = t.shape[0]

    if y0 is not None:
        inventory = ParticleInventory.from_state(y0)
        st0 = unpack(y0)
        V_0 = plasma_volume(st0["r_s"], st0["l_s"])
    else:
        inventory = None
        V_0 = None

    P_ei = np.zeros(n, dtype=np.float64)
    P_fus_total = np.zeros(n, dtype=np.float64)
    P_fus_charged = np.zeros(n, dtype=np.float64)
    P_fus_neutron = np.zeros(n, dtype=np.float64)
    for k in range(n):
        snap = power_snapshot(y[:, k], schedule, float(t[k]), r_w, V_0, inventory)
        P_ei[k] = snap.P_ei
        P_fus_total[k] = snap.P_fus_total
        P_fus_charged[k] = snap.P_fus_charged
        P_fus_neutron[k] = snap.P_fus_neutron

    T_i = y[IDX_T_I, :].copy()
    T_e = y[IDX_T_E, :].copy()
    T_ratio = np.array([_temperature_ratio(float(ti), float(te)) for ti, te in zip(T_i, T_e)])

    return PulseTraces(
        t=t,
        T_i=T_i,
        T_e=T_e,
        T_ratio=T_ratio,
        P_ei=P_ei,
        P_fus_total=P_fus_total,
        P_fus_charged=P_fus_charged,
        P_fus_neutron=P_fus_neutron,
        E_fus_cum=y[IDX_E_FUS_CUM, :].copy(),
    )


def trenta_reference_state(
    r_w: float = cfg.HELION_R_W,
    elongation: float = 2.0,
) -> NDArray[np.float64]:
    """§8 Trenta anchor as a burn-plateau state — [H-4] pressure-balanced.

    8 keV ion / 1 keV electron; 8 T; r_s ≈ 6 cm; n_i ≈ 8×10²² m⁻³;
    τ_E ≈ 4×10⁻⁵ s at these inputs (diagnostic; n_i solved from [H-4]).
    """
    B_w = 8.0
    r_s = 0.06
    T_i = 8.0
    T_e = 1.0
    p_mag = magnetic_pressure(B_w, r_s, r_w)
    n_i = p_mag / (cfg.HELION_KEV_J * (T_i + 1.5 * T_e))
    l_s = elongation_length(r_s, elongation)
    n_D = 0.5 * n_i
    n_He3 = 0.5 * n_i
    r_o = r_s / np.sqrt(2.0)
    psi_p = B_w * np.pi * r_o ** 2
    return pack(
        n_D=float(n_D),
        n_He3=float(n_He3),
        n_T=0.0,
        T_i=T_i,
        T_e=T_e,
        r_s=r_s,
        l_s=l_s,
        psi_p=float(psi_p),
        E_fus_cum=0.0,
        N_n_cum=0.0,
        N_T_cum=0.0,
    )
