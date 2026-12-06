"""Mode C closed-loop fuel cycle — [H-14] breeding, T decay, growing D-T branch.

Quasi-static bulk rates derived from a representative burn template (one Mode A
solve) with plasma n_T coupled to the machine tritium inventory N_T / V.

Pulse timescale: T→³He decay omitted (12.3 yr half-life ≫ µs–ms pulse).
Lifetime timescale: decay active; D-T secondary branch grows as bred T accumulates.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.breeding import he3_from_tritium_decay, tritium_decay_rate
from physics.helion.fusion_power import _branch_rate_densities, fusion_power_density
from physics.helion.single_pulse import PulsePhaseId, plasma_volume, unpack


@dataclass(frozen=True)
class PerPulseRates:
    """Quasi-static per-pulse bulk rates derived from one Mode A solve [H-14]."""

    r_dN_D: float
    r_dN_He3: float
    r_N_He3_bred: float
    r_N_T_prod: float
    r_N_T_dt_burn: float
    r_N_n: float
    r_E_fus: float


@dataclass(frozen=True)
class BurnTemplate:
    """Representative burn-peak plasma + integrated per-pulse baseline rates [H-14].

    ``baseline`` matches one Mode A pulse time integration (``per_pulse_bulk_depletion``)
    at zero bulk tritium.  Plasma fields scale the incremental D–T branch as ``N_T`` grows.
    """

    n_D: float          # [m⁻³] deuterium at burn peak
    n_He3: float        # [m⁻³] helium-3 at burn peak
    n_T_ref: float      # [m⁻³] in-plasma tritium at burn peak (baseline D–T channel)
    T_i_keV: float      # [keV] ion temperature at burn peak
    V: float            # [m³] separatrix volume at burn peak
    f_rep: float        # [Hz] repetition rate
    baseline: PerPulseRates  # integrated per-pulse rates at N_T_bulk = 0


@dataclass(frozen=True)
class FusionSplitDiagnostics:
    """Instantaneous fusion power and branch fractions at one bulk state."""

    P_fus_W: float
    P_neutron_W: float
    P_charged_W: float
    P_dt_W: float
    f_neutron: float
    f_charged: float
    f_dt: float


@dataclass(frozen=True)
class FuelCycleBalance:
    """Integrated production − burnup − decay closure at horizon end."""

    delta_N_D: float
    delta_N_He3: float
    delta_N_T: float
    N_T_prod_cum: float
    N_He3_bred_cum: float
    N_He3_from_decay_cum: float
    N_T_lost_decay_cum: float
    N_T_lost_dt_burn_cum: float
    N_D_burn_cum: float
    N_He3_burn_cum: float
    closed: bool
    max_rel_imbalance: float


def pulse_duty_factor(template: BurnTemplate) -> float:
    """[H-14] Burn-peak → time-averaged rate scale from one Mode A pulse integral.

    Incremental D–T channels use the same duty as the integrated DDn baseline so
    quasi-static Mode C totals match ``n_pulses × single-pulse`` accounting.
    """
    br = template.baseline
    fr = max(float(template.f_rep), 1e-30)
    _, R_DDn, _, R_DT_ref = _branch_rate_densities(
        template.n_D, template.n_He3, template.n_T_ref, template.T_i_keV,
    )
    peak_ddn = R_DDn * template.V
    if peak_ddn > 0.0:
        return br.r_N_He3_bred / (fr * peak_ddn)
    peak_n = (R_DDn + R_DT_ref) * template.V
    if peak_n > 0.0:
        return br.r_N_n / (fr * peak_n)
    return 0.0


def bulk_tritium_to_density(N_T_bulk: float, V: float) -> float:
    """Map machine tritium inventory [atoms] to effective plasma n_T [m⁻³].

    Uses ``HELION_BULK_V_EFF`` (machine recycle volume) so bred tritium ramps
    the D–T branch over multi-year horizons without pulse-scale runaway [H-14].
    """
    if V <= 0.0:
        return 0.0
    V_eff = max(float(cfg.HELION_BULK_V_EFF), V)
    return max(float(N_T_bulk), 0.0) / V_eff


def instant_bulk_rates(
    template: BurnTemplate,
    N_T_bulk: float,
    *,
    breeding_enabled: bool = True,
) -> PerPulseRates:
    """[H-14] Per-pulse bulk rates at current tritium inventory (D-T branch grows with N_T).

    Baseline rates come from the integrated representative pulse at ``N_T_bulk = 0``.
    Incremental D–T burn/neutrons/power scale with bulk tritium mapped to plasma ``n_T``.

    Decay terms are applied separately on the bulk inventory in ``lifetime._lifetime_rhs``.
    When ``breeding_enabled`` is False (L4 off), DD breeding / DT secondary channels are
    omitted — primary D–He³ depletion and fusion diagnostics remain.
    """
    br = template.baseline
    if not breeding_enabled:
        return PerPulseRates(
            r_dN_D=br.r_dN_D,
            r_dN_He3=br.r_dN_He3,
            r_N_He3_bred=0.0,
            r_N_T_prod=0.0,
            r_N_T_dt_burn=0.0,
            r_N_n=br.r_N_n,
            r_E_fus=br.r_E_fus,
        )

    n_T_bulk = bulk_tritium_to_density(N_T_bulk, template.V)
    n_T_eff = template.n_T_ref + n_T_bulk
    _, _, _, R_DT = _branch_rate_densities(
        template.n_D, template.n_He3, n_T_eff, template.T_i_keV,
    )
    _, _, _, R_DT_ref = _branch_rate_densities(
        template.n_D, template.n_He3, template.n_T_ref, template.T_i_keV,
    )
    d_dt_vol = max(R_DT - R_DT_ref, 0.0) * template.V
    duty = pulse_duty_factor(template)
    fr = template.f_rep

    if d_dt_vol <= 0.0:
        return PerPulseRates(
            r_dN_D=br.r_dN_D,
            r_dN_He3=br.r_dN_He3,
            r_N_He3_bred=br.r_N_He3_bred,
            r_N_T_prod=br.r_N_T_prod,
            r_N_T_dt_burn=br.r_N_T_dt_burn,
            r_N_n=br.r_N_n,
            r_E_fus=br.r_E_fus,
        )

    incr = fr * d_dt_vol * duty
    fp = fusion_power_density(
        template.n_D, template.n_He3, n_T_eff, template.T_i_keV, calibrated=True,
    )
    fp_ref = fusion_power_density(
        template.n_D, template.n_He3, template.n_T_ref, template.T_i_keV, calibrated=True,
    )
    d_e = max(fp.P_total - fp_ref.P_total, 0.0) * template.V * duty

    return PerPulseRates(
        r_dN_D=br.r_dN_D + incr,
        r_dN_He3=br.r_dN_He3,
        r_N_He3_bred=br.r_N_He3_bred,
        r_N_T_prod=br.r_N_T_prod,
        r_N_T_dt_burn=br.r_N_T_dt_burn + incr,
        r_N_n=br.r_N_n + incr,
        r_E_fus=br.r_E_fus + fr * d_e,
    )


def fusion_split_at_bulk(
    template: BurnTemplate,
    N_T_bulk: float,
    *,
    breeding_enabled: bool = True,
) -> FusionSplitDiagnostics:
    """Fusion power and neutron/charged/D-T fractions at one bulk tritium level."""
    rates = instant_bulk_rates(template, N_T_bulk, breeding_enabled=breeding_enabled)
    n_T_bulk = bulk_tritium_to_density(N_T_bulk, template.V)
    n_T_eff = template.n_T_ref + n_T_bulk
    fp = fusion_power_density(
        template.n_D, template.n_He3, n_T_eff, template.T_i_keV, calibrated=True,
    )
    p_fus = rates.r_E_fus
    if fp.P_total > 0.0:
        f_n = fp.P_neutron / fp.P_total
        f_c = fp.P_charged / fp.P_total
        f_dt = fp.P_dt / fp.P_total
        p_n = p_fus * f_n
        p_c = p_fus * f_c
        p_dt = p_fus * f_dt
    else:
        f_n = f_c = f_dt = 0.0
        p_n = p_c = p_dt = 0.0
    return FusionSplitDiagnostics(
        P_fus_W=p_fus,
        P_neutron_W=p_n,
        P_charged_W=p_c,
        P_dt_W=p_dt,
        f_neutron=f_n,
        f_charged=f_c,
        f_dt=f_dt,
    )


def derive_burn_template_from_pulse(
    sol_t: NDArray[np.float64],
    sol_y: NDArray[np.float64],
    schedule,
    f_rep: float,
) -> BurnTemplate:
    """Extract burn-peak template and integrated baseline rates from one §2a pulse."""
    best_k = 0
    best_pfus = -1.0
    from physics.helion.multi_pulse import per_pulse_bulk_depletion
    from physics.helion.single_pulse import power_snapshot, ParticleInventory

    inventory = ParticleInventory.from_state(sol_y[:, 0])
    st0 = unpack(sol_y[:, 0])
    V_0 = plasma_volume(st0["r_s"], st0["l_s"])

    for k, tk in enumerate(sol_t):
        if schedule.phase_at(float(tk)) != PulsePhaseId.BURN:
            continue
        snap = power_snapshot(
            sol_y[:, k], schedule, float(tk), cfg.HELION_R_W, V_0, inventory,
        )
        if snap.P_fus_total > best_pfus:
            best_pfus = snap.P_fus_total
            best_k = k

    st = unpack(sol_y[:, best_k])
    V = plasma_volume(st["r_s"], st["l_s"])
    raw = per_pulse_bulk_depletion(
        sol_y[:, 0], sol_y[:, -1], f_rep,
        sol_t=sol_t, sol_y=sol_y, schedule=schedule,
    )
    baseline = PerPulseRates(
        r_dN_D=raw["r_dN_D"],
        r_dN_He3=raw["r_dN_He3"],
        r_N_He3_bred=raw["r_N_He3_bred"],
        r_N_T_prod=raw["r_N_T_prod"],
        r_N_T_dt_burn=raw["r_N_T_dt_burn"],
        r_N_n=raw["r_N_n"],
        r_E_fus=raw["r_E_fus"],
    )
    return BurnTemplate(
        n_D=st["n_D"],
        n_He3=st["n_He3"],
        n_T_ref=st["n_T"],
        T_i_keV=st["T_i"],
        V=V,
        f_rep=f_rep,
        baseline=baseline,
    )


def verify_fuel_cycle_balance(
    *,
    N_D_0: float,
    N_He3_0: float,
    N_T_0: float,
    N_D_f: float,
    N_He3_f: float,
    N_T_f: float,
    N_T_prod_cum: float,
    N_He3_bred_cum: float,
    N_He3_from_decay_cum: float,
    N_T_lost_decay_cum: float,
    N_T_lost_dt_burn_cum: float,
    N_D_burn_cum: float,
    N_He3_burn_cum: float,
    rel_tol: float = 1e-3,
) -> FuelCycleBalance:
    """Check production − burnup − decay closes for D, ³He, and T inventories."""
    delta_N_D = N_D_f - N_D_0
    delta_N_He3 = N_He3_f - N_He3_0
    delta_N_T = N_T_f - N_T_0

    expected_d = -N_D_burn_cum
    expected_he3 = N_He3_bred_cum + N_He3_from_decay_cum - N_He3_burn_cum
    expected_t = N_T_prod_cum - N_T_lost_decay_cum - N_T_lost_dt_burn_cum

    imbalances = []
    for label, actual, expected in (
        ("N_D", delta_N_D, expected_d),
        ("N_He3", delta_N_He3, expected_he3),
        ("N_T", delta_N_T, expected_t),
    ):
        scale = max(abs(expected), abs(actual), 1.0)
        imbalances.append(abs(actual - expected) / scale)

    max_rel = max(imbalances) if imbalances else 0.0
    return FuelCycleBalance(
        delta_N_D=delta_N_D,
        delta_N_He3=delta_N_He3,
        delta_N_T=delta_N_T,
        N_T_prod_cum=N_T_prod_cum,
        N_He3_bred_cum=N_He3_bred_cum,
        N_He3_from_decay_cum=N_He3_from_decay_cum,
        N_T_lost_decay_cum=N_T_lost_decay_cum,
        N_T_lost_dt_burn_cum=N_T_lost_dt_burn_cum,
        N_D_burn_cum=N_D_burn_cum,
        N_He3_burn_cum=N_He3_burn_cum,
        closed=max_rel <= rel_tol,
        max_rel_imbalance=max_rel,
    )
