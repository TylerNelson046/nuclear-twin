"""Ion–electron energy equipartition (NRL Plasma Formulary).

Implements FaithfulHelionSpec.md §3.4 ([H-9]) and merge initial conditions (§2b, §4 Merge row).

[H-9] Energy equilibration rate (NRL R4, mixed cgs-eV units):
    ν_ε^{ie,α} = 1.8e-19 · √(m_e · m_α) · Z_α² · n_α · λ_ei
                 / (m_e · T_i + m_α · T_e)^(3/2)
    where masses are in g, T in eV, n in cm⁻³ → ν in s⁻¹.

Summed over all ion species (D + He3 [+ T when n_T > 0]) for the mixed plasma.

P_ei [W/m³] = (3/2) · n_e [m⁻³] · keV_J · (T_i [keV] − T_e [keV]) · ν [s⁻¹]

Implementation gotcha (per spec §3.4): the formula is NRL mixed cgs-eV — masses must
be converted from SI kg to g (×1e3); densities from m⁻³ to cm⁻³ (÷1e6); T from keV
to eV (×1e3) before evaluating the rate. The SI P_ei formula then uses m⁻³ and keV_J.

Physical role: at pre-compression FRC densities (n_i ~ 10¹⁹–10²¹ m⁻³) the equipartition
time τ_eq = 1/ν ~ 1–100 ms, far longer than the µs–ms compression pulse. This is why
T_i/T_e stays high (~10) during fast compression — contested by R7/Lackner; surface
T_i/T_e as a live diagnostic and never hard-code the ratio.

Correction (2026-06) — density-scoped, NOT valid at burn: this formula is unchanged and
correct, but ν ∝ n_i, so the "1–100 ms ≫ pulse" statement above holds only at the
pre-compression densities quoted. At the compressed BURN density the model burns at
(n_e ~ 10²³ m⁻³) the same [H-9] gives τ_eq ~ µs < t_hold (~4×10⁻⁵ s), so any seeded high
ratio collapses within one burn hold (seeding the §8 Trenta 8 keV/1 keV state and holding
burn relaxes it to ~2.75 in the 0D model). Sustaining the load-bearing 8–10:1 ratio needs
a mechanism outside this 0D framework's scope (continuous ion heating, sub-τ_eq burn, or
anomalous electron transport). This reproduces the contested R7/Lackner point — a 0D-model
limitation, NOT a claim about real-device viability. See FaithfulHelionSpec.md §3.4.
"""

from __future__ import annotations

import math

import config as cfg
from physics.helion.equilibrium import quasineutrality


def coulomb_log_ei(n_e_m3: float, T_e_keV: float) -> float:
    """[H-9] Electron-ion Coulomb logarithm (NRL Formulary, R4).

    λ_ei = 24 − ln(√(n_e [cm⁻³]) / T_e [eV])   (valid for T_e ≳ 10 eV)
    Clamped to [2, 30] to avoid unphysical values at extreme conditions.

    Args:
        n_e_m3:   electron number density [m⁻³]
        T_e_keV:  electron temperature [keV]
    Returns:
        λ_ei [dimensionless]
    """
    n_e_cm3 = n_e_m3 / 1.0e6
    T_e_eV = T_e_keV * 1.0e3
    # Degenerate limits of a decayed plasma (n_e → 0 or T_e → 0, e.g. a burn hold ≫ τ_E)
    # send the log argument to 0 or ∞; return the corresponding clamp bound rather than
    # evaluate log(0). Physically moot — equipartition_rate carries an n_i factor and
    # vanishes as the plasma depletes, regardless of λ_ei.
    if n_e_cm3 <= 0.0:
        return 30.0
    if T_e_eV <= 0.0:
        return 2.0
    lam = 24.0 - math.log(math.sqrt(n_e_cm3) / T_e_eV)
    return float(max(2.0, min(30.0, lam)))


def _rate_single_species(
    m_i_g: float,
    Z_i: int,
    n_i_cm3: float,
    lam_ei: float,
    T_i_eV: float,
    T_e_eV: float,
) -> float:
    """Single-species contribution to ν_ε^{ie} [H-9] in NRL mixed cgs-eV units.

    Args:
        m_i_g:    ion mass [g]
        Z_i:      ion charge number [dimensionless]
        n_i_cm3:  ion number density [cm⁻³]
        lam_ei:   Coulomb logarithm [dimensionless]
        T_i_eV:   ion temperature [eV]
        T_e_eV:   electron temperature [eV]
    Returns:
        Rate contribution [s⁻¹]
    """
    m_e_g = cfg.HELION_M_E * 1.0e3   # kg → g
    num = (cfg.HELION_NRL_EPS_IE
           * math.sqrt(m_e_g * m_i_g)
           * float(Z_i) ** 2
           * n_i_cm3
           * lam_ei)
    denom = (m_e_g * T_i_eV + m_i_g * T_e_eV) ** 1.5
    return num / denom


def equipartition_rate(
    n_D: float,
    n_He3: float,
    n_T: float,
    n_e: float,
    T_i_keV: float,
    T_e_keV: float,
) -> float:
    """[H-9] Total energy equilibration rate ν_ε^{ie} summed over ion species [s⁻¹].

    NRL Plasma Formulary (R4) formula in mixed cgs-eV units, summed over D, He3, and T
    (T contribution is negligible until n_T is significant; included for completeness).

    Args:
        n_D:      deuterium number density [m⁻³]
        n_He3:    helium-3 number density [m⁻³]
        n_T:      tritium number density [m⁻³]
        n_e:      electron number density [m⁻³] (used for Coulomb log)
        T_i_keV:  ion temperature [keV]
        T_e_keV:  electron temperature [keV]
    Returns:
        ν_ε^{ie} [s⁻¹]
    """
    lam = coulomb_log_ei(n_e, T_e_keV)
    T_i_eV = T_i_keV * 1.0e3
    T_e_eV = T_e_keV * 1.0e3

    m_D_g   = cfg.HELION_M_D   * 1.0e3   # kg → g
    m_He3_g = cfg.HELION_M_HE3 * 1.0e3
    m_T_g   = cfg.HELION_M_T   * 1.0e3

    nu = _rate_single_species(m_D_g,   cfg.HELION_Z_D,   n_D   / 1.0e6, lam, T_i_eV, T_e_eV)
    nu += _rate_single_species(m_He3_g, cfg.HELION_Z_HE3, n_He3 / 1.0e6, lam, T_i_eV, T_e_eV)
    if n_T > 0.0:
        nu += _rate_single_species(m_T_g, cfg.HELION_Z_T, n_T / 1.0e6, lam, T_i_eV, T_e_eV)
    return nu


def equipartition_power(
    n_D: float,
    n_He3: float,
    n_T: float,
    T_i_keV: float,
    T_e_keV: float,
) -> float:
    """[H-9] Ion→electron equipartition power density P_ei [W/m³].

    P_ei = (3/2) · n_e · keV_J · (T_i − T_e) · ν_ε^{ie}

    Sign convention: positive P_ei means energy flows from ions to electrons
    (T_i > T_e in FRC operation). When T_i < T_e, P_ei < 0 (reverse flow).

    Args:
        n_D:      deuterium number density [m⁻³]
        n_He3:    helium-3 number density [m⁻³]
        n_T:      tritium number density [m⁻³]
        T_i_keV:  ion temperature [keV]
        T_e_keV:  electron temperature [keV]
    Returns:
        P_ei [W/m³]
    """
    n_e = quasineutrality(n_D, n_He3, n_T)
    nu = equipartition_rate(n_D, n_He3, n_T, n_e, T_i_keV, T_e_keV)
    return 1.5 * n_e * cfg.HELION_KEV_J * (T_i_keV - T_e_keV) * nu


def merge_initial_temperatures(
    v_merge: float,
    f_merge: float,
    T_preheat_keV: float | None = None,
) -> tuple[float, float]:
    """[H-9] Merge initial conditions — FaithfulHelionSpec.md §4 (Merge row), §2b.

    Merge kinetic energy thermalizes to ions only:
        kT_i,0 = f_merge · (1/3) · m_i · v_merge² / keV_J
    Electrons receive no merge heating; T_e,0 = T_preheat (§2d fixed device parameter).
    f_merge ∈ (0, 1] scales ion merge heating per §2b/§7 (0D asymmetric-firing caveat).

    Args:
        v_merge:        merge velocity [m/s]
        f_merge:        merge efficiency factor [dimensionless], ∈ (0, 1]
        T_preheat_keV:  preheat electron temperature [keV] (default: HELION_T_PREHEAT)
    Returns:
        (T_i_0_keV, T_e_0_keV): post-merge ion and electron temperatures [keV]
    """
    if T_preheat_keV is None:
        T_preheat_keV = float(cfg.HELION_T_PREHEAT)
    T_i_0 = float(
        f_merge * (1.0 / 3.0) * cfg.HELION_M_I_MERGE * v_merge ** 2 / cfg.HELION_KEV_J
    )
    return T_i_0, float(T_preheat_keV)
