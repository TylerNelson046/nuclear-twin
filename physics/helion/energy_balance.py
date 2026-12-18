"""Two-temperature ion/electron energy balance ODE terms.

Implements FaithfulHelionSpec.md §3.3 ([H-7], [H-8]).
Step 3 activates equipartition [H-9]. Compression, transport, and fusion power densities
are accepted as arguments, defaulting to zero (wired in Steps 2/5/4+ respectively).

[H-7] Ion energy ODE (at constant density):
    d/dt [(3/2) n_i keV_J T_i] = P_comp_i − P_ei − P_trans_i + P_fus_i

[H-8] Electron energy ODE (at constant density):
    d/dt [(3/2) n_e keV_J T_e] = P_comp_e + P_ei − P_brem − P_trans_e + P_fus_e

Sign convention for P_ei: positive = energy flows from ions to electrons (T_i > T_e).
All power densities in [W/m³]; temperatures in [keV].
"""

from __future__ import annotations

import numpy as np
from scipy.integrate import solve_ivp

import config as cfg
from physics.helion.equilibrium import quasineutrality
from physics.helion.equipartition import equipartition_power


def ion_electron_energy_rates(
    T_i_keV: float,
    T_e_keV: float,
    n_D: float,
    n_He3: float,
    n_T: float,
    P_comp_i: float = 0.0,
    P_comp_e: float = 0.0,
    P_trans_i: float = 0.0,
    P_trans_e: float = 0.0,
    P_brem: float = 0.0,
    P_fus_i: float = 0.0,
    P_fus_e: float = 0.0,
    dn_i_dt: float = 0.0,
    dn_e_dt: float = 0.0,
    ti_te_ratio_override: float | None = None,
    equipartition_multiplier: float = 1.0,
) -> tuple[float, float]:
    """[H-7],[H-8] Ion and electron temperature rates including Step-3 equipartition.

    Full [H-7]/[H-8] with variable density:
        (3/2) keV_J (n dT/dt + T dn/dt) = P_comp − P_ei − P_trans + P_fus   (ions)
    The ``T·dn/dt`` enthalpy term prevents double-counting transport when
    ``dn/dt = −n/τ_N`` is active during burn ([H-11]).  Only the transport
    (confinement-loss) component of ``dn/dt`` is passed — reaction-driven
    density changes are already accounted for via ``P_fus``.

    When density is held constant (``dn_*_dt = 0``), reduces to the Step-2/3 form.

    L3 assumption injection (``ti_te_ratio_override``) — HelionTwoModeSpec.md §6:
        [H-9] is the *only* term that couples T_i and T_e; the physical ``P_ei`` it
        produces drives the ratio R = T_i/T_e toward 1, and at burn density its
        timescale τ_eq ~ µs ≪ t_hold (~4×10⁻⁵ s), so any seeded high ratio is
        re-collapsed to ~2.7 within a single hold (the Lackner/R7 point reproduced
        by this 0D model; see equipartition.py). Feeding a ratio *back into* [H-9]
        therefore cannot hold it — the override must act AT this coupling term.
        When active, ``P_ei`` is replaced by the value ``P_ei_hold`` that enforces
        d(T_i/T_e)/dt = 0, freezing the ratio at whatever the state currently carries
        (the dialed value, established by an energy-conserving repartition at burn
        entry — see ``repartition_ti_te``). This is an explicit ASSUMPTION the 0D
        physics cannot itself produce — the Kirtley & Milroy sustained-ratio premise
        (S6) that Lackner contests (S5) — NOT a model output or prediction.
        Energy is conserved exactly: ``P_ei`` enters antisymmetrically (−P_ei to ions,
        +P_ei to electrons), so for ANY value (physical or held) its net contribution
        to total thermal energy is zero — the override sets the split only, it injects
        no energy. The total still evolves under P_comp/P_trans/P_brem/P_fus alone.

    Args:
        T_i_keV:  ion temperature [keV]
        T_e_keV:  electron temperature [keV]
        n_D:      deuterium number density [m⁻³]
        n_He3:    helium-3 number density [m⁻³]
        n_T:      tritium number density [m⁻³]
        P_comp_i: adiabatic compression power density → ions [W/m³]
        P_comp_e: adiabatic compression power density → electrons [W/m³]
        P_trans_i: transport energy-loss density, ions [W/m³] (positive = loss)
        P_trans_e: transport energy-loss density, electrons [W/m³] (positive = loss)
        P_brem:   bremsstrahlung power density (electron channel only) [W/m³]
        P_fus_i:  fusion power density deposited to ions [W/m³]
        P_fus_e:  fusion power density deposited to electrons [W/m³]
        dn_i_dt:  total ion density time derivative Σ dn_j/dt [m⁻³/s]
        dn_e_dt:  electron density time derivative [m⁻³/s]
        ti_te_ratio_override: L3 assumption — if not None, replace physical [H-9]
            ``P_ei`` with the ratio-holding value (see above). None → classical [H-9].
        equipartition_multiplier: Phase G.5 single factor on classical [H-9] P_ei [—].
            Default 1.0 ≡ classical (bit-identical). Ignored when the L3 hold override
            is active (that path replaces P_ei entirely).
    Returns:
        (dT_i_dt [keV/s], dT_e_dt [keV/s])
    """
    n_i = n_D + n_He3 + n_T
    n_e = quasineutrality(n_D, n_He3, n_T)
    kev_j = cfg.HELION_KEV_J
    enthalpy_i = 1.5 * kev_j * T_i_keV * dn_i_dt
    enthalpy_e = 1.5 * kev_j * T_e_keV * dn_e_dt
    n_i_safe = max(n_i, 1.0)
    n_e_safe = max(n_e, 1.0)

    if ti_te_ratio_override is None:
        P_ei = equipartition_power(n_D, n_He3, n_T, T_i_keV, T_e_keV)
        P_ei = float(equipartition_multiplier) * P_ei
    else:
        # [H-9] override (L3, S5/S6): solve P_ei_hold so d(T_i/T_e)/dt = 0.
        # numerators of the two rate eqns excluding the ∓P_ei coupling term:
        Q_i = P_comp_i - P_trans_i + P_fus_i - enthalpy_i
        Q_e = P_comp_e - P_brem - P_trans_e + P_fus_e - enthalpy_e
        A = n_i_safe * T_i_keV
        B = n_e_safe * T_e_keV
        denom = A + B
        P_ei = (B * Q_i - A * Q_e) / denom if denom > 0.0 else 0.0

    dT_i_dt = (P_comp_i - P_ei - P_trans_i + P_fus_i - enthalpy_i) / (1.5 * n_i_safe * kev_j)
    dT_e_dt = (P_comp_e + P_ei - P_brem - P_trans_e + P_fus_e - enthalpy_e) / (1.5 * n_e_safe * kev_j)

    return float(dT_i_dt), float(dT_e_dt)


def repartition_ti_te(
    n_i: float, n_e: float, T_i_keV: float, T_e_keV: float, ratio: float,
) -> tuple[float, float]:
    """[H-9] L3 assumption injection — set T_i/T_e = ``ratio`` at fixed total energy.

    HelionTwoModeSpec.md §6 (S5/S6): establishes the dialed (Lackner-contested, Kirtley &
    Milroy-assumed) ion/electron temperature split that the 0D physics cannot itself
    produce. This is an ASSUMPTION, not a model output. The total thermal energy
    density U/(3/2 keV_J) = n_i·T_i + n_e·T_e is held invariant — only the split moves,
    so no energy is injected:
        T_e' = (n_i·T_i + n_e·T_e) / (n_i·ratio + n_e),   T_i' = ratio·T_e'
    Then n_i·T_i' + n_e·T_e' = n_i·T_i + n_e·T_e exactly. The ratio is held against
    classical re-collapse by the matching [H-9] override in ``ion_electron_energy_rates``.

    Args:
        n_i:      total ion number density [m⁻³]
        n_e:      electron number density [m⁻³]
        T_i_keV:  current ion temperature [keV]
        T_e_keV:  current electron temperature [keV]
        ratio:    dialed T_i/T_e assumption [—]
    Returns:
        (T_i' [keV], T_e' [keV]) — repartitioned at the same total thermal energy.
    """
    weighted = n_i * T_i_keV + n_e * T_e_keV
    denom = n_i * ratio + n_e
    T_e_new = weighted / denom if denom > 0.0 else T_e_keV
    return float(ratio * T_e_new), float(T_e_new)


def run_two_temp_relaxation(
    T_i_0: float,
    T_e_0: float,
    n_D: float,
    n_He3: float,
    n_T: float,
    t_end: float,
    n_points: int = 500,
) -> object:
    """[H-7],[H-8],[H-9] Integrate pure equipartition relaxation (no drive, no losses).

    Constant density; all power terms zero except P_ei. Used for the Step-3 gate test
    that confirms T_i and T_e relax toward each other on the equipartition timescale.

    Args:
        T_i_0:    initial ion temperature [keV]
        T_e_0:    initial electron temperature [keV]
        n_D:      deuterium number density [m⁻³] (held constant)
        n_He3:    helium-3 number density [m⁻³] (held constant)
        n_T:      tritium number density [m⁻³] (held constant)
        t_end:    integration end time [s]
        n_points: output time points
    Returns:
        OdeResult: .t [s], .y[0] = T_i [keV], .y[1] = T_e [keV]
    Raises:
        RuntimeError if Radau integration fails
    """
    def rhs(t: float, y: list) -> list:
        dT_i, dT_e = ion_electron_energy_rates(y[0], y[1], n_D, n_He3, n_T)
        return [dT_i, dT_e]

    t_eval = np.linspace(0.0, t_end, n_points)
    sol = solve_ivp(
        rhs,
        (0.0, t_end),
        [T_i_0, T_e_0],
        method="Radau",
        t_eval=t_eval,
        rtol=cfg.ODE_RTOL,
        atol=cfg.ODE_ATOL,
    )
    if not sol.success:
        raise RuntimeError(f"[H-7/H-8] Two-temp relaxation ODE failed: {sol.message}")
    return sol
