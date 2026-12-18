"""Fusion power density and product accounting.

Implements FaithfulHelionSpec.md §3.8 ([H-13], [H-14]).

Two-layer fusion power (Step 10 calibration):
    Layer A — ``fusion_power_density(..., calibrated=False)``: exact [H-13] Bosch-Hale
              branch sum; used by unit tests and raw-physics audits.
    Layer B — ``calibrated=True``: multiplies all power terms by
              ``config.HELION_PROFILE_FUSION`` (R1 Table 1, 0D→Cygnus MHD ≤11%).
              Applied only on integration/KPI paths via ``product_rates`` and
              ``power_snapshot``; never alters [H-12] reactivity kernels.

[H-13] Fusion power density — sum ALL active branches simultaneously:
    P_fus = n_D·n_He3·⟨σv⟩_DHe3·E_DHe3                 (aneutronic, all charged)
          + ½·n_D²·⟨σv⟩_DDn·E_DDn                      (n:2.45 MeV; ½ = identical reactants)
          + ½·n_D²·⟨σv⟩_DDp·E_DDp                      (all charged; ½ = identical reactants)
          + n_D·n_T·⟨σv⟩_DT·E_DT                       (secondary; active once n_T > 0)

    Charged vs neutron split (§3.8):
        P_neutron = ½·n_D²·⟨σv⟩_DDn·2.45 MeV  +  n_D·n_T·⟨σv⟩_DT·14.07 MeV
        P_charged = P_total − P_neutron   (exhaustive partition)

    Default ion/electron partition (§3.3): charged products → ions entirely;
    redistribution to electrons occurs via equipartition [H-9] in the energy ODEs.
    Hence P_fus_i = P_charged, P_fus_e = 0 from this module.

[H-14] Product accounting:
    dN_n_cum/dt    = [½·n_D²·⟨σv⟩_DDn  + n_D·n_T·⟨σv⟩_DT] · V     [s⁻¹]
    dn_T/dt        =  ½·n_D²·⟨σv⟩_DDp  − n_D·n_T·⟨σv⟩_DT           [m⁻³·s⁻¹]
    dN_T_cum/dt    =  ½·n_D²·⟨σv⟩_DDp · V                           [s⁻¹] (gross production)
    dN_He3_bred/dt =  ½·n_D²·⟨σv⟩_DDn · V                           [s⁻¹] (from DDn; diagnostic)
    dE_fus_cum/dt  =  P_total · V                                     [J/s = W total]
    (T→³He decay on 12-yr timescale: ignored on pulse timescale; the lifetime run that activated it was deleted in Phase F.)

State vector indices populated here:
    idx 2:  n_T            → += dn_T_dt        [m⁻³/s]
    idx 8:  E_fus_cum      → += dE_fus_cum_dt  [J/s]
    idx 9:  N_n_cum        → += dN_n_cum_dt    [s⁻¹]
    idx 10: N_T_cum        → += dN_T_cum_dt    [s⁻¹]
"""

from __future__ import annotations

from dataclasses import dataclass

import config as cfg
from physics.helion.reactivity import (
    sigma_v_dd_n_si,
    sigma_v_dd_p_si,
    sigma_v_dhe3_si,
    sigma_v_dt_si,
)


@dataclass(frozen=True)
class FusionPower:
    """[H-13] Fusion power density terms [W/m³]. All fields ≥ 0."""
    P_total:    float    # charged + neutron power [W/m³]
    P_charged:  float    # recoverable charged-particle power [W/m³]
    P_neutron:  float    # neutron power (carried out of plasma) [W/m³]
    P_fus_i:    float    # charged power assigned to ions [W/m³]  (= P_charged, §3.3)
    P_fus_e:    float    # charged power assigned to electrons [W/m³] (= 0, §3.3)
    # Branch breakdown for diagnostics
    P_dhe3:     float    # D-He3 branch [W/m³]
    P_ddn:      float    # ½·n_D²·σv_DDn·E_DDn branch [W/m³]
    P_ddp:      float    # ½·n_D²·σv_DDp·E_DDp branch [W/m³]
    P_dt:       float    # n_D·n_T·σv_DT·E_DT branch [W/m³]


@dataclass(frozen=True)
class ProductRates:
    """[H-14] Reaction product rates for ODE state-vector derivatives."""
    dE_fus_cum_dt:   float    # [J/s = W] total fusion power × V — state idx 8
    dN_n_cum_dt:     float    # [s⁻¹] cumulative neutron rate — state idx 9
    dN_T_cum_dt:     float    # [s⁻¹] gross T production rate — state idx 10
    dn_T_dt:         float    # [m⁻³·s⁻¹] net T density rate (production − burnup) — state idx 2
    dN_He3_bred_dt:  float    # [s⁻¹] bred ³He rate (DDn → ³He; diagnostic only)


def _branch_rate_densities(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
) -> tuple[float, float, float, float]:
    """[H-13] Reaction rate densities per branch [m⁻³·s⁻¹].

    Returns: (R_DHe3, R_DDn, R_DDp, R_DT)
    The ½ factors on D-D terms account for identical-reactant double-counting (§3.8).
    D-T branch is zero (no call to B-H) when n_T = 0.
    """
    if T_i_keV <= 0.0:
        return 0.0, 0.0, 0.0, 0.0
    sv_DHe3 = sigma_v_dhe3_si(T_i_keV)
    sv_DDn  = sigma_v_dd_n_si(T_i_keV)
    sv_DDp  = sigma_v_dd_p_si(T_i_keV)

    R_DHe3 = n_D * n_He3 * sv_DHe3
    R_DDn  = 0.5 * n_D ** 2 * sv_DDn    # ½: D–D identical reactants
    R_DDp  = 0.5 * n_D ** 2 * sv_DDp    # ½: D–D identical reactants
    R_DT   = n_D * n_T * sigma_v_dt_si(T_i_keV) if n_T > 0.0 else 0.0

    return R_DHe3, R_DDn, R_DDp, R_DT


def fusion_power_density(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
    *,
    calibrated: bool = False,
) -> FusionPower:
    """[H-13] Fusion power density summed over all active branches. FaithfulHelionSpec.md §3.8.

    Energies converted from config MeV values via HELION_MEV_J.
    Neutron power = DDn·(2.45 MeV) + DT·(14.07 MeV).
    Charged power = P_total − P_neutron (exhaustive; D-He3 and DDp are fully charged).
    All charged power → ions (P_fus_i = P_charged); electrons receive it via [H-9].

    Args:
        n_D:     deuterium number density [m⁻³]
        n_He3:   helium-3 number density [m⁻³]
        n_T:     tritium number density [m⁻³]
        T_i_keV: ion temperature [keV]
        calibrated: if True, apply Step 10 ``HELION_PROFILE_FUSION`` (0D→Cygnus MHD)
    Returns:
        FusionPower dataclass with all power terms [W/m³]
    """
    mev_j = cfg.HELION_MEV_J
    R_DHe3, R_DDn, R_DDp, R_DT = _branch_rate_densities(n_D, n_He3, n_T, T_i_keV)

    # Per-branch total power [W/m³] = reaction_rate [m⁻³/s] × reaction_energy [J]
    P_dhe3 = R_DHe3 * cfg.HELION_E_DHE3_MEV * mev_j
    P_ddn  = R_DDn  * cfg.HELION_E_DDN_MEV  * mev_j
    P_ddp  = R_DDp  * cfg.HELION_E_DDP_MEV  * mev_j
    P_dt   = R_DT   * cfg.HELION_E_DT_MEV   * mev_j

    P_total = P_dhe3 + P_ddn + P_ddp + P_dt

    # Neutron power: only DDn and DT carry neutrons (§3.8)
    P_neutron = (R_DDn * cfg.HELION_E_DDN_N_MEV * mev_j
                 + R_DT * cfg.HELION_E_DT_N_MEV  * mev_j)

    P_charged = P_total - P_neutron

    if calibrated:
        pf = cfg.HELION_PROFILE_FUSION
        P_total *= pf
        P_charged *= pf
        P_neutron *= pf
        P_dhe3 *= pf
        P_ddn *= pf
        P_ddp *= pf
        P_dt *= pf

    return FusionPower(
        P_total=P_total,
        P_charged=P_charged,
        P_neutron=P_neutron,
        P_fus_i=P_charged,   # all charged → ions (§3.3 default)
        P_fus_e=0.0,
        P_dhe3=P_dhe3,
        P_ddn=P_ddn,
        P_ddp=P_ddp,
        P_dt=P_dt,
    )


def product_rates(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
    V: float,
) -> ProductRates:
    """[H-14] Reaction product rates for the ODE state-vector. FaithfulHelionSpec.md §3.8.

    V is the separatrix volume [m³] at the current time step (π·r_s²·l_s).

    dn_T_dt tracks NET tritium density (production − burnup) and drives state idx 2.
    dN_T_cum_dt tracks GROSS tritium production (never negative) for state idx 10.
    dN_He3_bred_dt is a diagnostic (³He from DDn channel); T→³He decay is negligible
    on pulse timescale (12-yr half-life) and is not simulated (the Mode C lifetime run was deleted in Phase F; §3.8 note).

    Args:
        n_D:     deuterium number density [m⁻³]
        n_He3:   helium-3 number density [m⁻³]
        n_T:     tritium number density [m⁻³]
        T_i_keV: ion temperature [keV]
        V:       separatrix volume [m³]
    Returns:
        ProductRates dataclass
    """
    R_DHe3, R_DDn, R_DDp, R_DT = _branch_rate_densities(n_D, n_He3, n_T, T_i_keV)
    fp = fusion_power_density(n_D, n_He3, n_T, T_i_keV, calibrated=True)

    return ProductRates(
        dE_fus_cum_dt  = fp.P_total * V,
        dN_n_cum_dt    = (R_DDn + R_DT) * V,
        dN_T_cum_dt    = R_DDp * V,                # gross production only (monotone)
        dn_T_dt        = R_DDp - R_DT,             # net density rate (can go negative)
        dN_He3_bred_dt = R_DDn * V,
    )
