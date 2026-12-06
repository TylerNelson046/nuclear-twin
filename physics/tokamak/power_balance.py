# physics/tokamak/power_balance.py — Full 0D operating-point diagnostics [T-12]..[T-15].
# Spec ref: TokamakSpec.md [T-12] (Q), [T-13] (ignition margin), [T-14] (triple product),
#           [T-15] (dW/dt, dn_He/dt). Ties together geometry/limits/fusion/confinement/losses.
# Given a state (W, n_He) + drivers everything below is EXPLICIT (no fixed point) because T
# follows from W directly; the tau_E(P_heat) self-consistency only appears in the steady-state
# root solve (solvers/tokamak_short.solve_operating_point).

from __future__ import annotations

from dataclasses import dataclass

from config import RHO_STAR_HE_TOK
from physics.tokamak import confinement, fusion, geometry, limits, losses
from physics.tokamak.machines import Machine

# Sentinel returned for Q when P_aux -> 0 (ignition; Q formally infinite). INV-T9.
Q_IGNITED_SENTINEL: float = 1.0e9
_P_AUX_FLOOR_W: float = 1.0e3   # 1 kW: below this P_aux is treated as "ignition" for Q


@dataclass(frozen=True)
class TokamakDiagnostics:
    """Complete 0D operating-point diagnostic bundle. Spec [T-1]..[T-15]."""

    # geometry / composition
    volume: float       # plasma volume [m^3]
    T_keV: float        # volume-averaged temperature [keV]
    n_e: float          # electron density [m^-3]
    n_DT: float         # D-T fuel density [m^-3]
    n_He: float         # helium-ash density [m^-3]
    n_i: float          # total ion density [m^-3]
    f_DT: float         # fuel fraction [-]
    Z_eff: float        # effective charge [-]
    # powers [W]
    P_aux: float        # auxiliary heating [W]
    P_fus: float        # fusion power [W]
    P_alpha: float      # alpha self-heating power [W]
    P_n: float          # neutron power [W]
    P_brem: float       # bremsstrahlung [W]
    P_loss: float       # transport loss [W]
    P_heat: float       # net heating power fed to tau_E scaling [W]
    R_fus: float        # volumetric reaction rate [m^-3 s^-1]
    # confinement / gain
    tau_E: float        # energy confinement time [s]
    Q: float            # fusion gain P_fus/P_aux [-] (Q_IGNITED_SENTINEL at ignition)
    f_ign: float        # ignition margin P_alpha/(P_loss+P_brem) [-]
    triple: float       # Lawson triple product n*T*tau_E [keV s m^-3]
    # limits
    beta: float         # toroidal beta [fraction]
    beta_N: float       # normalized beta [%.m.T/MA]
    f_beta: float       # fraction of Troyon limit [-]
    q95: float          # edge safety factor [-]
    n_G: float          # Greenwald density limit [m^-3]
    f_G: float          # Greenwald fraction [-]
    # rates (for the ODE)
    dW_dt: float        # thermal-energy rate [W]
    dnHe_dt: float      # helium-ash rate [m^-3 s^-1]


def diagnostics(
    machine: Machine,
    W: float,
    n_He: float,
    *,
    n_e: float,
    Z_eff: float,
    P_aux_MW: float,
    H98: float = 1.0,
) -> TokamakDiagnostics:
    """
    Full explicit 0D diagnostics for a state (W, n_He) and drivers. Spec [T-1]..[T-15].

    Args:
        machine:  reference-design parameter set
        W:        plasma thermal energy [J] (state)
        n_He:     helium-ash density [m^-3] (state)
        n_e:      electron density [m^-3] (driver, from Greenwald fraction)
        Z_eff:    effective charge [-] (driver)
        P_aux_MW: auxiliary heating [MW] (driver)
        H98:      H-mode confinement multiplier [-] (driver)
    Returns:
        TokamakDiagnostics bundle (all derived KPIs + ODE rates).
    """
    V = geometry.plasma_volume(machine)
    comp = losses.fuel_composition(n_e, n_He, Z_eff)
    T = geometry.temperature_from_W(W, n_e, comp.n_i, V)

    fus = fusion.fusion_power(comp.n_DT, T, V, f_prof=machine.f_prof)
    P_brem = losses.bremsstrahlung_power(n_e, T, Z_eff, V)

    P_aux_W = P_aux_MW * 1.0e6
    # Net heating power crossing the plasma (loss power) feeds the IPB98 scaling [T-8].
    P_heat_W = max(P_aux_W + fus.P_alpha - P_brem, 0.0)
    tau_E = confinement.confinement_time(machine, n_e, P_heat_W / 1.0e6, H98)
    P_loss = losses.transport_loss(W, tau_E)

    # Fusion gain Q [T-12]; ignition sentinel when P_aux -> 0 (INV-T9).
    Q = fus.P_fus / P_aux_W if P_aux_W > _P_AUX_FLOOR_W else Q_IGNITED_SENTINEL
    denom_ign = P_loss + P_brem
    f_ign = fus.P_alpha / denom_ign if denom_ign > 0.0 else 0.0
    triple = n_e * T * tau_E

    beta = limits.beta_toroidal(n_e, comp.n_i, T, machine.B0)
    beta_N = limits.beta_normalized(machine, beta)
    f_beta = limits.beta_fraction(machine, beta)
    q95 = limits.safety_factor_q95(machine)
    n_G = limits.greenwald_density(machine)
    f_G = n_e / n_G if n_G > 0.0 else 0.0

    # Short-scale ODE rates [T-15]
    dW_dt = P_aux_W + fus.P_alpha - P_brem - P_loss
    tau_He = RHO_STAR_HE_TOK * tau_E
    dnHe_dt = fus.R_fus - (n_He / tau_He if tau_He > 0.0 else 0.0)

    return TokamakDiagnostics(
        volume=V, T_keV=T, n_e=n_e, n_DT=comp.n_DT, n_He=n_He, n_i=comp.n_i,
        f_DT=comp.f_DT, Z_eff=Z_eff,
        P_aux=P_aux_W, P_fus=fus.P_fus, P_alpha=fus.P_alpha, P_n=fus.P_n,
        P_brem=P_brem, P_loss=P_loss, P_heat=P_heat_W, R_fus=fus.R_fus,
        tau_E=tau_E, Q=Q, f_ign=f_ign, triple=triple,
        beta=beta, beta_N=beta_N, f_beta=f_beta, q95=q95, n_G=n_G, f_G=f_G,
        dW_dt=dW_dt, dnHe_dt=dnHe_dt,
    )


@dataclass(frozen=True)
class PopconPoint:
    """Steady-state auxiliary-power requirement at one (n_e, T) grid cell. Spec [T-12]."""

    P_aux: float    # auxiliary heating required to hold this (n,T) at steady state [W]
    Q: float        # resulting fusion gain P_fus/P_aux [-] (sentinel if ignited)
    P_fus: float    # fusion power [W]
    ignited: bool   # True if alpha heating alone sustains the point (P_aux <= 0)


def required_aux_power(
    machine: Machine,
    n_e: float,
    T_keV: float,
    *,
    Z_eff: float,
    n_He: float = 0.0,
    H98: float = 1.0,
    iters: int = 60,
) -> PopconPoint:
    """
    Auxiliary power required to hold a given (n_e, T) at steady state — the POPCON kernel.

    Inverts the power balance [T-15] at fixed (n_e, T): at steady state P_loss = P_heat, and
    tau_E = f(P_heat), so tau_E is found by fixed-point iteration on P_loss = W/tau_E. Then
    P_aux = P_loss + P_brem - P_alpha (ignited where this is <= 0). Q = P_fus / P_aux.

    Args:
        machine: reference-design parameter set
        n_e:     electron density [m^-3]
        T_keV:   temperature [keV]
        Z_eff:   effective charge [-]
        n_He:    helium-ash density [m^-3] (default 0)
        H98:     H-mode confinement multiplier [-]
        iters:   fixed-point iterations for tau_E
    Returns:
        PopconPoint (P_aux, Q, P_fus, ignited).
    """
    V = geometry.plasma_volume(machine)
    comp = losses.fuel_composition(n_e, n_He, Z_eff)
    W = geometry.W_from_temperature(T_keV, n_e, comp.n_i, V)
    fus = fusion.fusion_power(comp.n_DT, T_keV, V, f_prof=machine.f_prof)
    P_brem = losses.bremsstrahlung_power(n_e, T_keV, Z_eff, V)

    # Fixed point: P_loss = W / tau_E,  tau_E = f(P_loss).  Contraction (exponent -0.69).
    P_loss = max(fus.P_alpha, 1.0e5)
    for _ in range(iters):
        tau_E = confinement.confinement_time(machine, n_e, P_loss / 1.0e6, H98)
        P_loss = W / tau_E

    P_aux = P_loss + P_brem - fus.P_alpha
    ignited = P_aux <= 0.0
    Q = fus.P_fus / P_aux if P_aux > _P_AUX_FLOOR_W else Q_IGNITED_SENTINEL
    return PopconPoint(P_aux=P_aux, Q=Q, P_fus=fus.P_fus, ignited=ignited)
