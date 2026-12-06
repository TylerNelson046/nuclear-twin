# helion/physics/energy_balance.py — Two-species fusion power, neutron & tritium rates.
# 50/50 D-He3 mix: D-He3 cross-reaction + D-D self-reactions (both branches).
# Timescale: MICRO/MESO — per-pulse static point evaluation.
# Spec refs: Eqs II.1.1d (DHe3 power), II.2.3 (D-D side reactions), II.1.2c (bremsstrahlung).

from __future__ import annotations

import math

from helion.config import (
    E_DD_HE3N_J,
    E_DD_TP_J,
    E_DHE3_J,
    HELION_Z_EFF_0,
    KEV_TO_J,
    MERGE_K_SPEED,
    MERGE_TAU_OFFSET_MS,
)
from helion.physics.losses import p_bremsstrahlung
from helion.physics.reactivity import (
    bosch_hale_sigma_v,
    bosch_hale_sigma_v_dd_he3n,
    bosch_hale_sigma_v_dd_tp,
)

# Electron-to-ion density ratio for a quasi-neutral 50/50 D (Z=1) / He-3 (Z=2) mix.
# n_e = n_D·Z_D + n_He3·Z_He3 = (n/2)·1 + (n/2)·2 = 3n/2
_N_E_RATIO: float = 1.5


# ── 3C.1 ──────────────────────────────────────────────────────────────────────

def fusion_power_density(n: float, Ti_keV: float) -> float:
    """
    Combined volumetric fusion power density for 50/50 D-He3 mix. 3C.1

    P_fus = P_DHe3 + P_DD_tp + P_DD_he3n  [W/cm³]

    D-He3 cross-reaction (distinguishable species — no 1/2 factor):
        P_DHe3 = n_D · n_He3 · ⟨σv⟩_DHe3 · E_DHe3

    D-D self-reactions (identical species — 1/2 factor prevents double-counting):
        P_DD_tp   = (1/2) · n_D² · ⟨σv⟩_DD_tp   · E_DD_tp
        P_DD_he3n = (1/2) · n_D² · ⟨σv⟩_DD_he3n · E_DD_he3n

    Args:
        n:      total ion number density n_D + n_He3 [cm⁻³]
        Ti_keV: ion temperature [keV]

    Returns:
        p_fus: combined fusion power density [W/cm³]
    """
    n_D = 0.5 * n      # 50/50 mix, Assumption A6
    n_He3 = 0.5 * n

    p_dhe3   = n_D * n_He3 * bosch_hale_sigma_v(Ti_keV) * E_DHE3_J
    p_dd_tp   = 0.5 * n_D * n_D * bosch_hale_sigma_v_dd_tp(Ti_keV)   * E_DD_TP_J
    p_dd_he3n = 0.5 * n_D * n_D * bosch_hale_sigma_v_dd_he3n(Ti_keV) * E_DD_HE3N_J

    return p_dhe3 + p_dd_tp + p_dd_he3n


# ── 3C.2 ──────────────────────────────────────────────────────────────────────

def dd_products(n: float, Ti_keV: float) -> tuple[float, float]:
    """
    D-D volumetric reaction product rates for 50/50 D-He3 mix. 3C.2

    D+D→³He+n branch produces one neutron per reaction.
    D+D→T+p   branch produces one triton per reaction.
    Both branches have equal probability (charge symmetry, A6).

    Reaction rate for identical D ions with 1/2 de-duplication:
        rate_branch = (1/2) · n_D² · ⟨σv⟩_branch

    Args:
        n:      total ion number density [cm⁻³]
        Ti_keV: ion temperature [keV]

    Returns:
        neutron_rate: D+D→³He+n rate density [neutrons·cm⁻³·s⁻¹]
        tritium_rate: D+D→T+p   rate density [tritons·cm⁻³·s⁻¹]
    """
    n_D = 0.5 * n
    half_nD2 = 0.5 * n_D * n_D
    neutron_rate = half_nD2 * bosch_hale_sigma_v_dd_he3n(Ti_keV)
    tritium_rate = half_nD2 * bosch_hale_sigma_v_dd_tp(Ti_keV)
    return neutron_rate, tritium_rate


# ── 3C.3 ──────────────────────────────────────────────────────────────────────

def pfus_pbrem_ratio(
    n: float,
    Ti_keV: float,
    Z_eff: float = HELION_Z_EFF_0,
) -> float:
    """
    Fusion-to-bremsstrahlung power density ratio (ignition diagnostic). 3C.3

    Q_ign = P_fus / P_brem  (must exceed 1 for bremsstrahlung-limited burn).

    Bremsstrahlung evaluated at electron density n_e = (3/2)·n_i (50/50 D/He3
    quasi-neutrality) and electron temperature Te = Ti (single-T assumption A1).
    Volume cancels — this is a ratio of power densities.

    Args:
        n:      total ion number density [cm⁻³]
        Ti_keV: ion temperature (= Te assumed) [keV]
        Z_eff:  effective ion charge [dimensionless] — defaults to 50/50 D-He3 value

    Returns:
        ratio: P_fus / P_brem [dimensionless]
    """
    n_e = _N_E_RATIO * n
    p_fus  = fusion_power_density(n, Ti_keV)
    p_brem = p_bremsstrahlung(n_e, Ti_keV, Z_eff)
    if p_brem == 0.0:
        return float("inf")
    return p_fus / p_brem


# ── 3D.1 ──────────────────────────────────────────────────────────────────────

def static_round_trip(
    T_pre_keV: float,
    T_post_keV: float,
    burn_s: float,
    n_pre_cm3: float,
    volume_cm3: float,
    Z_eff: float,
    eta_DEC: float,
) -> tuple[float, float]:
    """
    Static FRC energy round-trip: capacitor → compression → fusion burn → electricity.

    Round-trip chain (Eqs II.1.4, II.1.2a, II.2.4a-c):
      E_cap  = W_post − W_pre        (adiabatic compression work = capacitor input)
      E_fus  = n_D · n_He3 · ⟨σv⟩ · V · burn_s · E_DHe3   (3C.1 integrated over burn window)
      Q_sci  = E_fus / E_cap         (scientific Q — pure fusion gain)
      E_elec = E_fus · η_DEC − E_cap (Eq II.2.4b with E_heating = E_cap)
      Q_wall = E_elec / E_cap        (wall-plug Q — Eq II.2.4c)

    Bremsstrahlung is tracked in energy_ledger(); not subtracted here (η_DEC absorbs losses).
    Fusion evaluated at static post-compression conditions (T_post, n_post).

    Args:
        T_pre_keV:   pre-compression ion temperature [keV]
        T_post_keV:  target burn temperature after compression [keV]
        burn_s:      compression-hold duration (burn window) [s]
        n_pre_cm3:   pre-compression total ion density [cm⁻³]
        volume_cm3:  plasma volume [cm³]
        Z_eff:       effective ion charge [dimensionless]
        eta_DEC:     direct energy conversion efficiency [dimensionless]
                     ⚠ Helion's real value is proprietary — always user-supplied (A11)

    Returns:
        Q_sci:  scientific Q = E_fus / E_cap [dimensionless]
        Q_wall: wall-plug Q = (E_fus × η_DEC − E_cap) / E_cap [dimensionless] (Eq II.2.4c)
    """
    # Adiabatic compression (Eq II.1.4a-b)
    epsilon: float = (T_post_keV / T_pre_keV) ** 1.5
    n_post: float = n_pre_cm3 * epsilon

    # Plasma thermal energy before and after compression (Eq II.1.2a)
    W_pre: float  = 1.5 * n_pre_cm3 * KEV_TO_J * T_pre_keV * volume_cm3   # [J]
    W_post: float = W_pre * epsilon ** (2.0 / 3.0)                          # [J]
    E_cap: float  = W_post - W_pre                                           # [J]

    if E_cap <= 0.0:
        return float("inf"), float("nan")

    # Fusion energy per pulse (Eq II.2.4a, static at post-compression state)
    n_D: float   = 0.5 * n_post
    n_He3: float = 0.5 * n_post
    R_fus: float = n_D * n_He3 * bosch_hale_sigma_v(T_post_keV) * volume_cm3  # [reactions/s]
    N_fus: float = R_fus * burn_s                                               # [reactions]
    E_fus: float = N_fus * E_DHE3_J                                             # Eq II.2.4a [J]

    # Q values (Eq II.2.4b-c with E_heating = E_cap)
    Q_sci: float  = E_fus / E_cap
    E_elec: float = E_fus * eta_DEC - E_cap   # Eq II.2.4b [J]
    Q_wall: float = E_elec / E_cap             # Eq II.2.4c

    return Q_sci, Q_wall


# ── 3D.2 ──────────────────────────────────────────────────────────────────────

def burnup_fraction(
    T_post_keV: float,
    n_post_cm3: float,
    volume_cm3: float,
    burn_s: float,
) -> float:
    """
    Fraction of He-3 (and D) fuel consumed during one burn window. Derived from Eq II.2.1a-b.

    For 50/50 mix, each D-He3 reaction consumes one He-3:
        f_burn = ΔN_He3 / N_He3_peak
               = (n_D · n_He3 · ⟨σv⟩ · V · burn_s) / (n_He3 · V)
               = n_D · ⟨σv⟩ · burn_s

    Args:
        T_post_keV:  burn (post-compression) temperature [keV]
        n_post_cm3:  post-compression total ion density [cm⁻³]
        volume_cm3:  plasma volume [cm³]
        burn_s:      burn window duration [s]

    Returns:
        f_burn: burn-up fraction [dimensionless, 0–1]
    """
    n_D: float    = 0.5 * n_post_cm3
    n_He3: float  = 0.5 * n_post_cm3
    N_He3: float  = n_He3 * volume_cm3                                      # [atoms]
    R_fus: float  = n_D * n_He3 * bosch_hale_sigma_v(T_post_keV) * volume_cm3  # [reactions/s]
    delta_N: float = R_fus * burn_s                                          # [atoms consumed]
    if N_He3 <= 0.0:
        return 0.0
    return delta_N / N_He3


# ── 3D.3 ──────────────────────────────────────────────────────────────────────

def energy_ledger(
    T_pre_keV: float,
    T_post_keV: float,
    burn_s: float,
    n_pre_cm3: float,
    volume_cm3: float,
    Z_eff: float,
    eta_DEC: float,
) -> dict[str, float]:
    """
    Full per-pulse energy accounting ledger. Eqs II.1.2a, II.1.4, II.2.4a-c

    Tracks the complete energy chain:
      capacitor input (E_cap) → compressed plasma (W_post) → fusion gain (E_fus)
      → bremsstrahlung loss (E_brem) → plasma at end of burn (W_burn)
      → adiabatic expansion work (E_expansion) → recovered electricity (E_elec)

    Expansion energy: plasma at W_burn expands adiabatically back to original volume.
      W_after = W_burn · ε^(−2/3)
      E_expansion = W_burn − W_after = W_burn · (1 − ε^(−2/3))

    Args:
        T_pre_keV:   pre-compression ion temperature [keV]
        T_post_keV:  post-compression burn temperature [keV]
        burn_s:      burn window duration [s]
        n_pre_cm3:   pre-compression ion density [cm⁻³]
        volume_cm3:  plasma volume [cm³]
        Z_eff:       effective ion charge [dimensionless]
        eta_DEC:     direct conversion efficiency [dimensionless] (user-supplied, A11)

    Returns:
        dict with labeled energy values [J] for direct table display:
        W_pre, E_cap, W_post, E_fus, E_brem, W_burn, E_expansion, E_elec
    """
    epsilon: float  = (T_post_keV / T_pre_keV) ** 1.5
    n_post: float   = n_pre_cm3 * epsilon

    W_pre: float  = 1.5 * n_pre_cm3 * KEV_TO_J * T_pre_keV * volume_cm3   # [J]
    W_post: float = W_pre * epsilon ** (2.0 / 3.0)                          # [J]
    E_cap: float  = W_post - W_pre                                           # [J]

    n_D: float   = 0.5 * n_post
    n_He3: float = 0.5 * n_post
    R_fus: float = n_D * n_He3 * bosch_hale_sigma_v(T_post_keV) * volume_cm3  # [reactions/s]
    E_fus: float = R_fus * burn_s * E_DHE3_J                                    # Eq II.2.4a [J]

    n_e_post: float = _N_E_RATIO * n_post
    E_brem: float   = p_bremsstrahlung(n_e_post, T_post_keV, Z_eff) * volume_cm3 * burn_s  # [J]

    W_burn: float = W_post + E_fus - E_brem                                 # static burn [J]
    # Adiabatic expansion back to pre-compression volume (Eq II.1.4c reversed)
    E_expansion: float = W_burn * (1.0 - epsilon ** (-2.0 / 3.0))          # [J]
    E_elec: float      = eta_DEC * E_expansion                              # [J]

    return {
        "W_pre [J]":       W_pre,
        "E_cap [J]":       E_cap,
        "W_post [J]":      W_post,
        "E_fus [J]":       E_fus,
        "E_brem [J]":      E_brem,
        "W_burn [J]":      W_burn,
        "E_expansion [J]": E_expansion,
        "E_elec [J]":      E_elec,
    }


# ── 3D.4 ──────────────────────────────────────────────────────────────────────

def merge_efficiency(
    T_pre_keV: float,
    T_post_keV: float,
    pulse_offset_ms: float,
) -> tuple[float, float, float]:
    """
    FRC merge efficiency: fraction of FRC kinetic energy converted to ion thermal energy.

    # APPROXIMATION: Spec does not define FRC kinetic-to-thermal conversion during merge.
    # Model is empirical; see CLAUDE.md §11 and SPEC physics validity table.

    Two independent components (kept distinct per task spec):

    η_speed — pulse-speed contribution:
        Higher T_pre / T_post → shorter compression path → more efficient thermalization.
        Model: η_speed = 1 − MERGE_K_SPEED · (1 − T_pre / T_post)   [APPROXIMATION]
        Range: (1 − MERGE_K_SPEED) at T_pre ≪ T_post → 1.0 at T_pre = T_post.

    η_offset — timing contribution:
        Timing misalignment between the two counter-propagating FRCs reduces overlap.
        Exponential decay: η_offset = exp(−|offset_ms| / MERGE_TAU_OFFSET_MS)   [APPROXIMATION]
        η_offset = 1.0 at zero offset; falls to 1/e at MERGE_TAU_OFFSET_MS.

    η_merge = η_speed × η_offset

    Args:
        T_pre_keV:       pre-compression temperature (pulse speed proxy) [keV]
        T_post_keV:      post-compression burn temperature [keV]
        pulse_offset_ms: FRC timing delay before active burn window [ms]

    Returns:
        eta_merge: total merge efficiency [dimensionless, 0–1]
        eta_speed: speed-driven component [dimensionless, 0–1]
        eta_offset: timing-driven component [dimensionless, 0–1]
    """
    # Speed contribution (APPROXIMATION)
    t_ratio: float  = min(T_pre_keV / T_post_keV, 1.0) if T_post_keV > 0.0 else 0.0
    eta_speed: float = max(0.0, 1.0 - MERGE_K_SPEED * (1.0 - t_ratio))

    # Timing contribution (APPROXIMATION)
    eta_offset: float = (
        math.exp(-abs(pulse_offset_ms) / MERGE_TAU_OFFSET_MS)
        if MERGE_TAU_OFFSET_MS > 0.0
        else (1.0 if pulse_offset_ms == 0.0 else 0.0)
    )

    return eta_speed * eta_offset, eta_speed, eta_offset
