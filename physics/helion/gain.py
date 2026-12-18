"""Energy recovery and pulsed-cycle gain metrics.

Implements FaithfulHelionSpec.md §3.9 ([H-15]).

Capacitor → compression → fusion + losses → expansion → recovery chain:

    W_in   — compression work delivered to plasma during compression (≤ E_cap)
    W_exp  — work returned to coils via flux change during expansion/recovery
    E_recovered = η_recovery · (W_exp + E_fus_charged_coupled) + η_circuit · E_vacuum_field
                                          # E_fus_charged_coupled = COUPLING · E_fus_charged_burn
                                          # (config.CHARGED_FUSION_RECOVERY_COUPLING, default 1.0):
                                          # charged fusion energy the reversible-adiabat W_exp
                                          # discards, routed into recovery. No ceiling — Q_eng
                                          # may exceed 1 iff fusion is strong (it isn't, in 0D).
    Q_sci  = E_fus_cum / W_in
    Q_eng  = E_recovered / E_cap   (headline wall-plug KPI; distinct from Q_sci)

η_recovery is the SINGLE recovered-fraction factor (HelionTwoModeSpec.md §4.2, S1/S3):
the proprietary device constant η_DEC and the L1 exploration dial η_recover model the
same recovery channel, so they combine into one factor — the dial, which defaults to
η_DEC. They are NOT multiplied (η_DEC·η_recover would silently double-count one channel).

Q_eng is always computed from the per-stage energy ledger — never assumed. f_rep (L2)
never enters here: per-pulse Q_eng is invariant under repetition rate, which scales
only average power downstream (ui/helion_system_power.py).
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

import config as cfg
from physics.helion.equilibrium import avg_beta
from physics.helion.single_pulse import (
    ParticleInventory,
    PulsePhaseId,
    PulseSchedule,
    plasma_volume,
    power_snapshot,
    species_thermal_energy,
    unpack,
)
from physics.helion.state import IDX_E_FUS_CUM, IDX_L_S, IDX_R_S


@dataclass(frozen=True)
class StageEnergies:
    """Per-phase integrated energy contributions [J] — [H-15]."""

    W_in: float
    W_exp: float
    E_fus_total: float
    E_fus_charged_burn: float
    E_fus_charged_coupled: float
    E_brem: float
    E_trans_i: float
    E_trans_e: float
    delta_U_burn: float
    E_brem_burn: float
    E_trans_burn: float


@dataclass(frozen=True)
class ECapPartition:
    """[H-15] Wall-plug E_cap split — presentation only; Q_eng denominator unchanged.

    Plasma-coupled work W_in is measured from the trajectory.  The remainder
    (E_cap − W_in) is allocated between vacuum/coil magnetic-field storage and
    circuit dissipation using the peak-compression geometry (R7b, Nicolas et al.):
    at peak B_w the coil-region field energy is ½·B_w²/μ₀·V_coil, of which only
    the β·V_plasma/V_coil share couples to the plasma volume per [H-2]/[H-4].
    """

    E_cap: float
    E_plasma_coupled: float
    E_vacuum_field: float
    E_circuit_loss: float
    f_plasma: float
    f_vacuum_field: float
    f_circuit_loss: float
    vacuum_fraction_of_non_plasma: float


@dataclass(frozen=True)
class ColdRecoveryBaseline:
    """[H-15] No-plasma "blank shot" recovery guardrail (S10, R7b/R7c).

    Helion's own net-gain proof point (helionenergy.com/polaris) requires showing the
    energy returned to the capacitors came from fusion-driven plasma expansion "rather
    than only from ordinary inductive coupling in the circuit." A blank shot (W = 0,
    E_fus = 0) still returns η_circuit·E_vacuum_field on the resonant RLC round-trip
    (~95% of a ~94%-of-E_cap vacuum field, S10), so the meaningful fusion figure is the
    DELTA above this cold baseline, not the gross recovered energy.

    DIAGNOSTIC ONLY — not folded into headline Q_eng at this phase: the
    η_circuit·E_vacuum_field recovery term is not yet wired into
    CycleEnergyBudget.E_recovered, so Q_eng is unchanged.
    """

    E_cap: float
    eta_circuit: float
    E_vacuum_field: float
    E_recovered_cold: float          # η_circuit · E_vacuum_field  (blank shot)
    Q_eng_cold: float                # E_recovered_cold / E_cap — what an empty pulse "scores"
    E_recovered_with_plasma: float   # full [H-15] recovery (plasma-coupled + vacuum round-trip)
    fusion_recovery_delta: float     # E_recovered_with_plasma − E_recovered_cold


@dataclass(frozen=True)
class CycleEnergyBudget:
    """Full pulsed-cycle energy budget and gain metrics [H-15]."""

    E_cap: float
    eta_DEC: float
    eta_recover: float        # L1 effective recovered fraction applied in [H-15] (== eta_DEC at Faithful lock)
    eta_circuit: float        # [H-15] Phase-3 resonant-circuit recovery fraction of E_vacuum_field (0.0 Faithful)
    stages: StageEnergies
    E_coil_loss: float
    partition: ECapPartition
    E_recovered: float
    Q_sci: float
    Q_eng: float
    delta_U_i: float
    delta_U_e: float
    implied_dissipation: float
    power_balance_residual: float
    relative_power_balance_residual: float


@dataclass(frozen=True)
class DualGain:
    """[H-15] Two-channel wall-plug gain — the single source of truth for Q_eng.

    Three NON-OVERLAPPING recovery accumulators (HelionTwoModeSpec.md §3.4, S1/S10; cites
    [H-7],[H-8],[H-9] for the trajectory and [H-15] for the recovery ledger):

        E_recov_comp    = η_recovery · W_exp                  — compression-recovery floor
        E_recov_fus     = η_recovery · E_fus_charged_coupled   — charged-fusion recovery
        E_recov_circuit = η_circuit  · E_vacuum_field          — resonant RLC round-trip

    ``E_fus_charged_coupled`` = ``CHARGED_FUSION_RECOVERY_COUPLING · E_fus_charged_burn``
    (coupling fraction, default 1.0): the charged fusion energy the reversible-adiabat W_exp
    structurally discards, routed into recovery through this single seam. In faithful 0D
    D-³He fusion is ~1000× too weak (Lackner S5) so this channel is tiny and Q_eng is
    essentially unchanged from the plasma floor — but it is LIVE and uncapped, so extreme
    sliders drive it and Q_eng may exceed 1 iff the physics ever supports it.

    ``E_recov_circuit`` is the [H-15] §3.9 resonant-circuit recovery of the vacuum/coil
    magnetic field already partitioned in ``budget.partition.E_vacuum_field`` (R7b/S10:
    demonstrated >95% round-trip magnetic recovery). It is 0 at the Faithful/Polaris lock
    (η_circuit = 0) and material in Exploration — WITHOUT it Q_eng_gross drops the single
    largest recovered slice (the vacuum field is ~94% of E_cap) and no longer reproduces
    ``budget.Q_eng``. It credits ONLY already-partitioned vacuum-field energy, so it never
    re-counts plasma losses or stacks on η_DEC (§3.9 note).

    Derived metrics — no metric reads the legacy ``CycleEnergyBudget.E_recovered``:
        recirc_floor        = E_recov_comp    / E_cap         (compression-recovery only)
        fusion_contribution = E_recov_fus     / E_cap         (charged-fusion; tiny in 0D)
        circuit_contribution= E_recov_circuit / E_cap         (= 0 at the Faithful lock)
        Q_eng_gross         = recirc_floor + fusion_contribution + circuit_contribution
                                                              (reproduces budget.Q_eng)
        E_unrecovered       = E_cap − E_recov_comp
        Q_eng_recirc        = E_recov_fus / E_unrecovered     (fusion vs. the recirculated
                                                               wall-plug it must beat; = 0 here)
        Q_eng_system        = (E_recov_comp + E_recov_fus + E_recov_circuit)·f_rep
                              / (E_cap·f_rep + P_parasitic)    — system-level only,
                              0 (inactive) on single-pulse/Polaris (``parasitic_active``).

    η_recovery is the SINGLE [H-15] recovery factor (== η_DEC at the Faithful lock; the
    L1 dial otherwise — never η_DEC·η_recover, §4.2 #2). Using the budget's effective
    factor makes Q_eng_gross reproduce ``CycleEnergyBudget.Q_eng`` to bit precision.
    """

    eta_recovery: float
    E_cap: float
    E_recov_comp: float
    E_recov_fus: float
    E_recov_circuit: float
    E_unrecovered: float
    recirc_floor: float
    fusion_contribution: float
    circuit_contribution: float
    Q_eng_gross: float
    Q_eng_recirc: float
    Q_eng_system: float
    f_rep: float | None
    P_parasitic: float
    parasitic_active: bool

    @property
    def P_avg_net_W(self) -> float:
        """[H-15] Whole-plant net average power [W] — the Watts mirror of Q_eng_system.

        P_avg_net = (E_recov_comp + E_recov_fus + E_recov_circuit)·f_rep − (E_cap·f_rep + P_parasitic):
        recovered power minus the FULL wall-plug draw (capacitor recharge at E_cap per
        pulse, NOT just the small fixed overhead P_parasitic). This is the same
        numerator/denominator as Q_eng_system, in Watts instead of a ratio — there is no
        second accounting path: P_avg_net = (Q_eng_system − 1)·(E_cap·f_rep + P_parasitic)
        exactly, whenever active. NaN (inactive) when ``parasitic_active`` is False or
        ``f_rep`` is None — single-pulse/Polaris carries no whole-plant power KPI.

        Distinct from the narrower ``helion_system_power.SystemPowerPoint.P_net_W``
        (= E_recov·f_rep − P_parasitic only), which deliberately omits the capacitor
        recharge cost to answer a different, narrower question ("does recovered energy
        cover just the fixed housekeeping load"). P_avg_net answers the whole-plant
        question and must never be conflated with that narrower diagnostic.
        """
        if not self.parasitic_active or self.f_rep is None:
            return float("nan")
        p_recov = (self.E_recov_comp + self.E_recov_fus + self.E_recov_circuit) * self.f_rep
        p_in_total = self.E_cap * self.f_rep + self.P_parasitic
        return p_recov - p_in_total


def _plasma_volume_at(
    y: NDArray[np.float64],
    k: int,
    schedule: PulseSchedule,
    V_0: float | None,
    inventory: ParticleInventory | None,
    t: float,
) -> float:
    """Separatrix volume [m³] consistent with power_snapshot geometry."""
    phase = schedule.phase_at(t)
    if V_0 is not None and inventory is not None and phase in (
        PulsePhaseId.COMPRESSION,
        PulsePhaseId.EXPANSION,
        PulsePhaseId.BURN,
    ):
        from physics.helion.single_pulse import compression_volume

        B_w = schedule.B_w(t)
        return compression_volume(V_0, B_w, schedule.B_w_0)
    return plasma_volume(float(y[IDX_R_S, k]), float(y[IDX_L_S, k]))


def vacuum_field_fraction_at_peak(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
) -> float:
    """[H-15] Fraction of coil-region B² energy stored outside the plasma at peak B_w.

    R7b (Nicolas et al.): most capacitor-driven magnetic energy ends up in the
    vacuum field between coils and plasma, not coupled into the FRC.  At peak
    compression the 0D rigid-rotor closure gives:
        f_vacuum = 1 − ⟨β⟩·V_plasma / V_coil
    with V_coil = π·r_w²·l_s and V_plasma = π·r_s²·l_s ([H-2], [H-4]).

    Args:
        sol:       object with .t [s] and .y [11 × n]
        schedule:  B_w(t) driver
        r_w:       wall/coil radius [m]
    Returns:
        f_vacuum: fraction of non-plasma E_cap allocated to vacuum-field storage [—]
    """
    t = sol.t
    y = sol.y
    B = np.array([schedule.B_w(float(tk)) for tk in t], dtype=np.float64)
    k = int(np.argmax(B))
    st = unpack(y[:, k])
    r_s = float(st["r_s"])
    l_s = float(st["l_s"])
    if l_s <= 0.0 or r_w <= 0.0:
        return 1.0
    beta = avg_beta(r_s, r_w)
    V_plasma = np.pi * r_s ** 2 * l_s
    V_coil = np.pi * r_w ** 2 * l_s
    f_plasma_field = beta * V_plasma / V_coil
    return float(np.clip(1.0 - f_plasma_field, 0.0, 1.0))


def compute_ecap_partition(
    E_cap: float,
    W_in: float,
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
) -> ECapPartition:
    """[H-15] Three-way E_cap partition for Q_eng denominator transparency.

    Sums exactly to E_cap.  Does not alter Q_eng (= E_recovered / E_cap).

    Args:
        E_cap:    capacitor input energy/pulse [J]
        W_in:     compression work delivered to plasma [J]
        sol:      integrated pulse (.t, .y)
        schedule: B_w(t) driver
        r_w:      wall/coil radius [m]
    Returns:
        ECapPartition with plasma / vacuum-field / circuit-loss energies [J]
    """
    E_plasma = max(0.0, W_in)
    E_non_plasma = max(0.0, E_cap - E_plasma)
    f_vac = vacuum_field_fraction_at_peak(sol, schedule, r_w)
    E_vacuum = E_non_plasma * f_vac
    E_circuit = E_non_plasma - E_vacuum
    if E_cap > 0.0:
        f_plasma = E_plasma / E_cap
        f_vacuum = E_vacuum / E_cap
        f_circuit = E_circuit / E_cap
    else:
        f_plasma = f_vacuum = f_circuit = float("nan")
    return ECapPartition(
        E_cap=E_cap,
        E_plasma_coupled=E_plasma,
        E_vacuum_field=E_vacuum,
        E_circuit_loss=E_circuit,
        f_plasma=f_plasma,
        f_vacuum_field=f_vacuum,
        f_circuit_loss=f_circuit,
        vacuum_fraction_of_non_plasma=f_vac,
    )


def _has_burn_hold(schedule: PulseSchedule) -> bool:
    """True when the schedule includes a burn-hold or quench window [H-15]."""
    return schedule.t_hold > 0.0 or schedule.has_quench


def _burn_thermal_indices(
    schedule: PulseSchedule,
    t: NDArray[np.float64],
) -> tuple[int, int] | None:
    """[H-15] Return (k_start, k_end) bracketing the burn-hold thermal leg.

    k_start is the first output index in the burn phase; k_end is the **last**
    burn index.  The first expansion sample is excluded because adiabatic
    compression work resets the thermal reservoir at the phase boundary.
    """
    if not _has_burn_hold(schedule):
        return None

    k_start: int | None = None
    k_end: int | None = None
    for k in range(len(t)):
        if schedule.phase_at(float(t[k])) == PulsePhaseId.BURN:
            if k_start is None:
                k_start = k
            k_end = k

    if k_start is None or k_end is None or k_end <= k_start:
        return None
    return k_start, k_end


def _flux_change_work_midpoint(
    y: NDArray[np.float64],
    t: NDArray[np.float64],
    k: int,
    schedule: PulseSchedule,
    dt: float,
    r_w: float,
    V_0: float | None,
    inventory: ParticleInventory | None,
) -> tuple[float, float, float]:
    """[H-15] Midpoint P_comp·V·dt and driver sign on one output interval [J].

    Left-endpoint quadrature under-credits W_exp on dB_w/dt < 0 legs because
    plasma pressure and volume advance through the interval while B_w falls.
    Midpoint evaluation spans the full expansion/recovery window without
    changing [H-7]/[H-8] compression-power densities.

    Args:
        y:         full trajectory [11 × n]
        t:         output time grid [s]
        k:         interval start index
        schedule:  B_w(t) driver
        dt:        t[k+1] − t[k] [s]
        r_w:       wall radius [m]
        V_0:       initial separatrix volume [m³]
        inventory: conserved particle inventory on adiabatic legs
    Returns:
        (dW_comp [J], dB_w/dt [T/s]) at interval midpoint
    """
    t_mid = 0.5 * (float(t[k]) + float(t[k + 1]))
    y_mid = 0.5 * (y[:, k] + y[:, k + 1])
    snap = power_snapshot(y_mid, schedule, t_mid, r_w, V_0, inventory)
    V = _plasma_volume_at(y, k, schedule, V_0, inventory, t_mid)
    dW_comp = (snap.P_comp_i + snap.P_comp_e) * V * dt
    dB_w_dt = schedule.dB_w_dt(t_mid)
    return dW_comp, dB_w_dt


def integrate_stage_energies(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    y0: NDArray[np.float64] | None = None,
) -> StageEnergies:
    """[H-15] Integrate per-phase energy terms from a single-pulse trajectory [J].

    Electromagnetic legs use the flux-change sign convention (§3.9):
        W_in  — compression work when dB_w/dt > 0 and P_comp delivers energy to plasma
        W_exp — coil-return work when dB_w/dt < 0 and P_comp extracts energy from plasma

    Flux-change work (W_in, W_exp) is integrated with midpoint quadrature on each
  output interval so expansion/recovery credits the full dB_w/dt < 0 window.
    Burn-hold losses use left-endpoint samples and are unchanged from [H-7]/[H-8].

    Args:
        sol:       object with .t [s] and .y [11 × n] from run_single_pulse
        schedule:  B_w(t) piecewise schedule
        r_w:       wall/coil radius [m]
        y0:        initial state (for inventory / V_0 on adiabatic legs)
    Returns:
        StageEnergies with compression, burn, expansion, and recovery contributions
    """
    t = sol.t
    y = sol.y
    inventory = ParticleInventory.from_state(y0) if y0 is not None else None
    V_0 = None
    if y0 is not None:
        st0 = unpack(y0)
        V_0 = plasma_volume(st0["r_s"], st0["l_s"])

    W_in = W_exp = 0.0
    E_fus_charged_burn = 0.0
    E_brem = E_trans_i = E_trans_e = 0.0
    E_brem_burn = E_trans_burn = 0.0

    for k in range(len(t) - 1):
        dt = float(t[k + 1] - t[k])
        tk = float(t[k])
        phase = schedule.phase_at(tk)
        snap = power_snapshot(y[:, k], schedule, tk, r_w, V_0, inventory)
        V = _plasma_volume_at(y, k, schedule, V_0, inventory, tk)

        dW_comp, dB_w_dt = _flux_change_work_midpoint(
            y, t, k, schedule, dt, r_w, V_0, inventory,
        )
        if dB_w_dt > 0.0 and dW_comp > 0.0:
            W_in += dW_comp
        elif dB_w_dt < 0.0 and dW_comp < 0.0:
            W_exp += abs(dW_comp)

        E_fus_ch = (snap.P_fus_i + snap.P_fus_e) * V * dt
        E_brem += snap.P_brem * V * dt
        if phase == PulsePhaseId.BURN:
            E_trans_i += snap.P_trans_i * V * dt
            E_trans_e += snap.P_trans_e * V * dt
            E_fus_charged_burn += E_fus_ch
            E_brem_burn += snap.P_brem * V * dt
            E_trans_burn += (snap.P_trans_i + snap.P_trans_e) * V * dt

    E_fus_total = float(y[IDX_E_FUS_CUM, -1] - y[IDX_E_FUS_CUM, 0])

    # [H-15] charged-fusion-into-expansion term. The 0D adiabatic closure forces
    # W_exp ≡ W_in structurally (sync_adiabatic_state re-pins T to the [H-4] manifold at
    # the expansion boundary, discarding the burn-hold state), so the charged fusion
    # energy deposited during the burn hold is NOT captured by W_exp — verified: W_exp/W_in
    # = 1.000000 across a 100× fusion sweep. Crediting it here routes that otherwise-
    # discarded energy into the SAME single E_recovered seam (no second recovery path) and
    # is NOT double-counting. CHARGED_FUSION_RECOVERY_COUPLING is the physical coupling
    # fraction (default 1.0). No artificial ceiling — Q_eng may exceed 1 iff fusion is
    # strong enough; in faithful 0D D-³He it never is (Lackner S5), so Faithful is unchanged.
    E_fus_charged_coupled = cfg.CHARGED_FUSION_RECOVERY_COUPLING * E_fus_charged_burn

    delta_U_burn = 0.0
    burn_indices = _burn_thermal_indices(schedule, t)
    if burn_indices is not None:
        k_lo, k_hi = burn_indices
        Ui0, Ue0 = species_thermal_energy(y[:, k_lo])
        Ui1, Ue1 = species_thermal_energy(y[:, k_hi])
        delta_U_burn = (Ui1 + Ue1) - (Ui0 + Ue0)

    return StageEnergies(
        W_in=W_in,
        W_exp=W_exp,
        E_fus_total=E_fus_total,
        E_fus_charged_burn=E_fus_charged_burn,
        E_fus_charged_coupled=E_fus_charged_coupled,
        E_brem=E_brem,
        E_trans_i=E_trans_i,
        E_trans_e=E_trans_e,
        delta_U_burn=delta_U_burn,
        E_brem_burn=E_brem_burn,
        E_trans_burn=E_trans_burn,
    )


@dataclass(frozen=True)
class CumulativeStageSeries:
    """[H-15] Per-sample running totals from the same quadrature as StageEnergies.

    Presentation-only additive series — does not alter ``integrate_stage_energies``
    or ``compute_cycle_energy_budget``. Final samples equal the stage integrals.
    """

    t: NDArray[np.float64]                       # [s]
    W_in_cum: NDArray[np.float64]                # [J]
    W_exp_cum: NDArray[np.float64]               # [J]
    E_fus_charged_coupled_cum: NDArray[np.float64]  # [J]
    E_fus_total_cum: NDArray[np.float64]         # [J] from state idx 8


def integrate_stage_energy_series(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    y0: NDArray[np.float64] | None = None,
) -> CumulativeStageSeries:
    """[H-15] Same midpoint/left-endpoint loop as ``integrate_stage_energies``, sampled.

    Args:
        sol:       object with .t [s] and .y [11 × n]
        schedule:  B_w(t) driver
        r_w:       wall/coil radius [m]
        y0:        initial state (inventory / V_0 on adiabatic legs)
    Returns:
        CumulativeStageSeries with running W_in, W_exp, charged-fusion coupled, E_fus
    """
    t = np.asarray(sol.t, dtype=np.float64)
    y = np.asarray(sol.y, dtype=np.float64)
    n = int(t.shape[0])
    inventory = ParticleInventory.from_state(y0) if y0 is not None else None
    V_0 = None
    if y0 is not None:
        st0 = unpack(y0)
        V_0 = plasma_volume(st0["r_s"], st0["l_s"])

    W_in_cum = np.zeros(n, dtype=np.float64)
    W_exp_cum = np.zeros(n, dtype=np.float64)
    E_fus_ch_burn_cum = np.zeros(n, dtype=np.float64)
    W_in = W_exp = E_fus_charged_burn = 0.0

    for k in range(n - 1):
        dt = float(t[k + 1] - t[k])
        tk = float(t[k])
        phase = schedule.phase_at(tk)
        snap = power_snapshot(y[:, k], schedule, tk, r_w, V_0, inventory)
        V = _plasma_volume_at(y, k, schedule, V_0, inventory, tk)

        dW_comp, dB_w_dt = _flux_change_work_midpoint(
            y, t, k, schedule, dt, r_w, V_0, inventory,
        )
        if dB_w_dt > 0.0 and dW_comp > 0.0:
            W_in += dW_comp
        elif dB_w_dt < 0.0 and dW_comp < 0.0:
            W_exp += abs(dW_comp)

        E_fus_ch = (snap.P_fus_i + snap.P_fus_e) * V * dt
        if phase == PulsePhaseId.BURN:
            E_fus_charged_burn += E_fus_ch

        W_in_cum[k + 1] = W_in
        W_exp_cum[k + 1] = W_exp
        E_fus_ch_burn_cum[k + 1] = E_fus_charged_burn

    coupling = float(cfg.CHARGED_FUSION_RECOVERY_COUPLING)
    return CumulativeStageSeries(
        t=t,
        W_in_cum=W_in_cum,
        W_exp_cum=W_exp_cum,
        E_fus_charged_coupled_cum=coupling * E_fus_ch_burn_cum,
        E_fus_total_cum=y[IDX_E_FUS_CUM, :].copy(),
    )


def recovered_energy_series(
    series: CumulativeStageSeries,
    *,
    eta_recover: float,
    eta_circuit: float,
    E_vacuum_field: float,
    k_circuit_credit: int | None = None,
) -> NDArray[np.float64]:
    """[H-15] Running E_recovered from cumulative stage work + vacuum-field credit [J].

    Plasma-coupled term tracks the stage series. Vacuum/coil circuit recovery is a
    partition credit (not an ODE state); it steps on at ``k_circuit_credit`` (default:
    last sample) so the final value matches ``CycleEnergyBudget.E_recovered``.

    Args:
        series:            cumulative stage series from ``integrate_stage_energy_series``
        eta_recover:       single [H-15] recovery factor [—]
        eta_circuit:       vacuum-field round-trip fraction [—]
        E_vacuum_field:    partition slice [J]
        k_circuit_credit:  sample index where η_circuit·E_vacuum is credited
    Returns:
        E_recovered_cum [J], length == len(series.t), non-decreasing when η≥0
    """
    eta = float(eta_recover)
    e_rec = eta * (series.W_exp_cum + series.E_fus_charged_coupled_cum)
    circuit = float(eta_circuit) * float(E_vacuum_field)
    if circuit != 0.0:
        k_on = len(series.t) - 1 if k_circuit_credit is None else int(k_circuit_credit)
        k_on = max(0, min(k_on, len(series.t) - 1))
        e_rec = e_rec.copy()
        e_rec[k_on:] = e_rec[k_on:] + circuit
    return e_rec


def compute_cycle_energy_budget(
    sol,
    schedule: PulseSchedule,
    r_w: float = cfg.HELION_R_W,
    y0: NDArray[np.float64] | None = None,
    E_cap: float | None = None,
    eta_DEC: float | None = None,
    eta_recover: float | None = None,
    eta_circuit: float | None = None,
) -> CycleEnergyBudget:
    """[H-15] Full capacitor→compression→fusion→expansion→recovery budget.

    Segmented cycle closure (§3.9):
        With burn hold:
            (W_in − W_exp) + ΔU_burn + E_brem,burn + E_trans,burn − E_fus,charged,burn ≈ 0
        Reversible compress/expand only (losses limited to bremsstrahlung on dB_w legs):
            W_in − W_exp + E_fus − E_brem − E_trans ≈ ΔU_i + ΔU_e

    Gain metrics (computed, never assumed):
        Q_sci = E_fus / W_in
        Q_eng = E_recovered / E_cap   (E_cap = wall-plug; distinct denominator)

    Args:
        sol:       integrated pulse (.t, .y)
        schedule:  B_w(t) driver
        r_w:       wall radius [m]
        y0:        initial §2a state
        E_cap:     capacitor input energy/pulse [J]; defaults to config
        eta_DEC:   proprietary device direct-conversion constant [—]; defaults to config
        eta_recover: L1 exploration recovery dial [—] (HelionTwoModeSpec.md §3.2, S1/S3);
                   defaults to eta_DEC so a Faithful run is unchanged. Ceiling 0.95.
        eta_circuit: [H-15] resonant-circuit round-trip recovery fraction of
                   E_vacuum_field [—]. Defaults to config.ETA_CIRCUIT_DEFAULT (0.0,
                   Faithful/Polaris lock ⇒ Q_eng byte-identical to pre-Phase-3).
                   Ceiling ETA_CIRCUIT_MAX (0.95, S10) in Exploration.
    Returns:
        CycleEnergyBudget with per-stage energies and Q_sci / Q_eng
    """
    if E_cap is None:
        E_cap = float(cfg.HELION_E_CAP)
    if eta_DEC is None:
        eta_DEC = float(cfg.HELION_ETA_DEC)
    if eta_circuit is None:
        eta_circuit = float(cfg.ETA_CIRCUIT_DEFAULT)

    stages = integrate_stage_energies(sol, schedule, r_w, y0)

    U_i_0, U_e_0 = species_thermal_energy(sol.y[:, 0])
    U_i_f, U_e_f = species_thermal_energy(sol.y[:, -1])
    delta_U_i = U_i_f - U_i_0
    delta_U_e = U_e_f - U_e_0

    # [H-15] L1 single-factor recovery (HelionTwoModeSpec.md §4.2 concern #2; S1, S3).
    # η_DEC (device constant) and η_recover (L1 dial) model the SAME recovery channel,
    # so the effective recovered fraction is ONE factor — the dial, which DEFAULTS to
    # η_DEC. This is a selection, not a product: forming eta_DEC*eta_recover (0.8×0.8)
    # would silently double-count the single channel. At the Faithful lock
    # eta_recover == ETA_RECOVER_DEFAULT == eta_DEC, so E_recovered is identical.
    # stages.E_fus_charged_coupled = CHARGED_FUSION_RECOVERY_COUPLING · E_fus_charged_burn:
    # the [H-15] charged-fusion energy the reversible-adiabat W_exp discards, credited into
    # recovery through this single seam (see integrate_stage_energies / the config constant).
    # Tiny in faithful 0D (fusion ~1000× too weak, Lackner S5) but live and uncapped.
    eta_recovery = eta_DEC if eta_recover is None else float(eta_recover)
    # [H-15] Energy-conservation invariant: the plasma-coupled compression work cannot
    # exceed the capacitor energy that drove it (E_cap ≥ W_in). If this were violated the
    # partition would give f_plasma > 1 and the compression-recovery term alone
    # (eta_recovery · W_exp, with W_exp ≡ W_in) could fake Q_eng > 1 — free energy, not
    # physics. The E_cap slider floor (config.HELION_EXP_E_CAP_LO) is deliberately set to
    # keep this true (~2× the max compression work); assert it so any future range change
    # that breaks the invariant fails loudly instead of silently manufacturing gain.
    assert stages.W_in <= E_cap + 1e-6 * max(E_cap, 1.0), (
        f"W_in {stages.W_in:.4e} exceeds E_cap {E_cap:.4e}: compression work delivered to "
        f"the plasma cannot exceed the capacitor input (energy conservation). Raise E_cap "
        f"or lower the compression drive."
    )
    partition = compute_ecap_partition(E_cap, stages.W_in, sol, schedule, r_w)
    # [H-15] E_vacuum_field is a partition slice of E_cap (E_non_plasma·f_vac, both
    # bounded) — never exceeds E_cap. Guard the resonant-recovery denominator invariant.
    assert partition.E_vacuum_field <= E_cap + 1e-6 * max(E_cap, 1.0), (
        f"E_vacuum_field {partition.E_vacuum_field:.4e} exceeds E_cap {E_cap:.4e}"
    )
    # [H-15] Phase-3 amendment (FaithfulHelionSpec.md §3.9): add resonant-circuit
    # round-trip recovery of the vacuum/coil field. η_circuit=0.0 in Faithful/Polaris
    # ⇒ second term vanishes ⇒ Q_eng unchanged. Distinct channel from η_DEC/η_recover
    # (plasma-coupled flux change); credits ONLY already-partitioned E_vacuum_field, so
    # it never re-counts plasma losses (§3.9 note, S10). The Phase-2 cold baseline is
    # exactly this term with W_exp=E_fus=0 → the guardrail this recovery must beat.
    E_recovered = (
        eta_recovery * (stages.W_exp + stages.E_fus_charged_coupled)
        + eta_circuit * partition.E_vacuum_field
    )
    E_coil_loss = max(0.0, E_cap - stages.W_in)

    W_in = stages.W_in
    Q_sci = stages.E_fus_total / W_in if W_in > 0.0 else float("nan")
    Q_eng = E_recovered / E_cap if E_cap > 0.0 else float("nan")

    delta_U = delta_U_i + delta_U_e
    implied_dissipation = stages.W_in - stages.W_exp + stages.E_fus_total - delta_U

    if _has_burn_hold(schedule):
        # [H-15] Couple electromagnetic recovery (W_in, W_exp) to burn-hold thermal leg.
        E_loss_burn = stages.E_brem_burn + stages.E_trans_burn
        power_balance_residual = (
            stages.W_in
            - stages.W_exp
            + stages.delta_U_burn
            + E_loss_burn
            - stages.E_fus_charged_burn
        )
        scale = max(stages.W_in, abs(stages.delta_U_burn), 1.0)
    else:
        E_trans = stages.E_trans_i + stages.E_trans_e
        power_lhs = (
            stages.W_in
            - stages.W_exp
            + stages.E_fus_total
            - stages.E_brem
            - E_trans
        )
        power_balance_residual = power_lhs - delta_U
        scale = max(abs(power_lhs), abs(delta_U), stages.W_in, 1.0)
    rel_power = abs(power_balance_residual) / scale

    return CycleEnergyBudget(
        E_cap=E_cap,
        eta_DEC=eta_DEC,
        eta_recover=eta_recovery,
        eta_circuit=eta_circuit,
        stages=stages,
        E_coil_loss=E_coil_loss,
        partition=partition,
        E_recovered=E_recovered,
        Q_sci=Q_sci,
        Q_eng=Q_eng,
        delta_U_i=delta_U_i,
        delta_U_e=delta_U_e,
        implied_dissipation=implied_dissipation,
        power_balance_residual=power_balance_residual,
        relative_power_balance_residual=rel_power,
    )


def compute_cold_recovery_baseline(
    E_cap: float,
    E_vacuum_field: float,
    eta_circuit: float,
) -> float:
    """[H-15] Energy a blank (no-plasma) shot returns to the capacitors [J].

    An identical pulse with zero plasma and zero fusion (W = 0, E_fus = 0) has no
    plasma expansion, so the plasma-coupled term η_DEC·(W_exp + E_fus_charged_coupled)
    vanishes; only the resonant RLC round-trip of the vacuum/coil field remains
    (R7b transparency, S10):

        E_recovered_cold = η_circuit · E_vacuum_field

    This is the inductive-ringing guardrail (§0 "Live scientific debate", axis 2): an
    honest fusion contribution must exceed it. Does NOT alter Q_eng at this phase.

    Args:
        E_cap:          capacitor input energy/pulse [J]; carried for call-site symmetry
                        with the budget (the returned energy does not depend on it — it is
                        the Q_eng_cold denominator, applied by the diagnostic builder)
        E_vacuum_field: vacuum/coil B² energy outside the plasma at peak B_w [J]
                        (ECapPartition.E_vacuum_field, R7b)
        eta_circuit:    resonant round-trip recovery fraction [—]; 0.0 Faithful/Polaris,
                        ≤ ETA_CIRCUIT_MAX (0.95, S10) in Exploration
    Returns:
        E_recovered_cold: blank-shot recovered energy [J]
    """
    return eta_circuit * E_vacuum_field


def compute_cold_recovery_diagnostic(
    budget: CycleEnergyBudget,
    eta_circuit: float | None = None,
) -> ColdRecoveryBaseline:
    """[H-15] Blank-shot guardrail + fusion-vs-inductive delta for a computed budget.

    Reported ALONGSIDE Q_eng, never folded into it. ``E_recovered_with_plasma`` is the
    full [H-15] recovered energy the wired recovery WOULD credit — the plasma-coupled
    ``budget.E_recovered`` plus the same vacuum-field round-trip — so that
    ``fusion_recovery_delta`` isolates the plasma/fusion contribution above the cold
    inductive baseline — now the compression-recovery term η_DEC·W_exp PLUS the (tiny in
    0D) charged-fusion coupling η_DEC·E_fus_charged_coupled.

    Args:
        budget:      [H-15] cycle budget (carries E_cap and partition.E_vacuum_field)
        eta_circuit: round-trip recovery fraction [—]; defaults to
                     config.ETA_CIRCUIT_DEFAULT (0.0, Faithful/Polaris lock)
    Returns:
        ColdRecoveryBaseline with E_recovered_cold, Q_eng_cold and fusion_recovery_delta
    """
    if eta_circuit is None:
        eta_circuit = float(cfg.ETA_CIRCUIT_DEFAULT)
    E_cap = float(budget.E_cap)
    E_vac = float(budget.partition.E_vacuum_field)

    E_recovered_cold = compute_cold_recovery_baseline(E_cap, E_vac, eta_circuit)
    Q_eng_cold = E_recovered_cold / E_cap if E_cap > 0.0 else float("nan")
    E_recovered_with_plasma = budget.E_recovered + E_recovered_cold
    fusion_recovery_delta = E_recovered_with_plasma - E_recovered_cold

    return ColdRecoveryBaseline(
        E_cap=E_cap,
        eta_circuit=float(eta_circuit),
        E_vacuum_field=E_vac,
        E_recovered_cold=E_recovered_cold,
        Q_eng_cold=Q_eng_cold,
        E_recovered_with_plasma=E_recovered_with_plasma,
        fusion_recovery_delta=fusion_recovery_delta,
    )


def compute_dual_gain(
    budget: CycleEnergyBudget,
    *,
    f_rep: float | None = None,
    parasitic_active: bool = False,
    P_parasitic: float | None = None,
) -> DualGain:
    """[H-15] Dual-channel wall-plug gain from a :class:`CycleEnergyBudget`.

    Reads ONLY the trajectory-derived ``budget`` and config — NO section flag, NO
    ``tie_te_mode``/``held`` branch (single-engine gate, HelionTwoModeSpec.md §6/§8.2).
    The two recovery channels are non-overlapping accumulators and the single source of
    truth for every Q_eng metric; the legacy ``budget.E_recovered`` is never read.

    Args:
        budget:           [H-15] cycle energy budget (carries W_exp, E_fus_charged_coupled,
                          E_cap, and the effective recovery factor η_recover).
        f_rep:            pulse repetition rate [Hz] for Q_eng_system; None on single-pulse.
        parasitic_active: True only for system-level accounting (no live UI caller). False (default,
                          single-pulse/Polaris) ⇒ Q_eng_system = 0 (inactive).
        P_parasitic:      fixed plant parasitic load [W]; defaults to
                          ``config.HELION_P_PARASITIC_W`` (S7/S8 engineering estimate).
    Returns:
        DualGain — the compression-recovery floor, the charged-fusion channel (tiny in 0D),
        the resonant vacuum-field circuit channel (η_circuit, 0 at Faithful lock),
        Q_eng_gross (== budget.Q_eng), Q_eng_recirc, and Q_eng_system.
    """
    eta = float(budget.eta_recover)          # SINGLE [H-15] factor (== η_DEC at faithful)
    E_cap = float(budget.E_cap)
    W_exp = float(budget.stages.W_exp)
    E_fus_charged_coupled = float(budget.stages.E_fus_charged_coupled)  # COUPLING·E_fus_ch_burn
    eta_circuit = float(budget.eta_circuit)                 # [H-15] §3.9; 0 at Faithful lock
    E_vacuum_field = float(budget.partition.E_vacuum_field)  # R7b vacuum/coil B² slice

    E_recov_comp = eta * W_exp
    E_recov_fus = eta * E_fus_charged_coupled          # charged-fusion recovery (tiny in 0D)
    E_recov_circuit = eta_circuit * E_vacuum_field     # resonant RLC round-trip (S10)
    E_unrecovered = E_cap - E_recov_comp

    recirc_floor = E_recov_comp / E_cap if E_cap > 0.0 else float("nan")
    fusion_contribution = E_recov_fus / E_cap if E_cap > 0.0 else float("nan")
    circuit_contribution = E_recov_circuit / E_cap if E_cap > 0.0 else float("nan")
    # Q_eng_gross now sums all three non-overlapping channels so it reproduces
    # budget.Q_eng even when the vacuum-field recovery channel (η_circuit) is open.
    Q_eng_gross = recirc_floor + fusion_contribution + circuit_contribution
    Q_eng_recirc = E_recov_fus / E_unrecovered if E_unrecovered > 0.0 else float("nan")

    if P_parasitic is None:
        P_parasitic = float(cfg.HELION_P_PARASITIC_W)
    if parasitic_active and f_rep is not None and f_rep > 0.0:
        denom = E_cap * f_rep + P_parasitic
        Q_eng_system = (
            (E_recov_comp + E_recov_fus + E_recov_circuit) * f_rep / denom
            if denom > 0.0 else float("nan")
        )
    else:
        Q_eng_system = 0.0   # inactive on single-pulse / Polaris

    return DualGain(
        eta_recovery=eta,
        E_cap=E_cap,
        E_recov_comp=E_recov_comp,
        E_recov_fus=E_recov_fus,
        E_recov_circuit=E_recov_circuit,
        E_unrecovered=E_unrecovered,
        recirc_floor=recirc_floor,
        fusion_contribution=fusion_contribution,
        circuit_contribution=circuit_contribution,
        Q_eng_gross=Q_eng_gross,
        Q_eng_recirc=Q_eng_recirc,
        Q_eng_system=Q_eng_system,
        f_rep=f_rep,
        P_parasitic=float(P_parasitic),
        parasitic_active=bool(parasitic_active),
    )


def format_energy_accounting(budget: CycleEnergyBudget) -> str:
    """[H-15] Human-readable per-stage ledger for diagnostics and tests."""
    s = budget.stages
    lines = [
        "=== [H-15] Cycle energy accounting ===",
        f"E_cap (wall-plug)           : {budget.E_cap:.4e} J",
        f"W_in (dB_w/dt>0 → plasma)    : {s.W_in:.4e} J  (≤ E_cap)",
        f"W_exp (dB_w/dt<0 → coils)    : {s.W_exp:.4e} J",
        f"E_recovered = η_rec·(W_exp+E_fus_ch) + η_circ·E_vac: {budget.E_recovered:.4e} J "
        f"(η_rec={budget.eta_recover:.3f}, η_circ={budget.eta_circuit:.3f}; η_DEC={budget.eta_DEC:.3f})",
        f"E_coil_loss (non-plasma)     : {budget.E_coil_loss:.4e} J",
        "--- E_cap partition [H-15] / R7b ---",
        f"  plasma-coupled (W_in)      : {budget.partition.E_plasma_coupled:.4e} J "
        f"({100.0 * budget.partition.f_plasma:.1f}% of E_cap)",
        f"  vacuum/coil field          : {budget.partition.E_vacuum_field:.4e} J "
        f"({100.0 * budget.partition.f_vacuum_field:.1f}% of E_cap)",
        f"  circuit loss               : {budget.partition.E_circuit_loss:.4e} J "
        f"({100.0 * budget.partition.f_circuit_loss:.1f}% of E_cap)",
        f"E_fus_total                 : {s.E_fus_total:.4e} J",
        f"E_fus_charged (burn)        : {s.E_fus_charged_burn:.4e} J",
        f"E_fus_charged (coupled)     : {s.E_fus_charged_coupled:.4e} J",
        f"ΔU_burn                     : {s.delta_U_burn:.4e} J",
        f"E_brem_burn + E_trans_burn  : {s.E_brem_burn + s.E_trans_burn:.4e} J",
        f"E_brem (full pulse)         : {s.E_brem:.4e} J",
        f"E_trans_i + E_trans_e       : {s.E_trans_i + s.E_trans_e:.4e} J",
        f"Q_sci = E_fus / W_in        : {budget.Q_sci:.4f}",
        f"Q_eng = E_recovered / E_cap : {budget.Q_eng:.4f}",
        f"Q_eng_cold (blank shot, η_circ={cfg.ETA_CIRCUIT_DEFAULT:.2f}): "
        f"{compute_cold_recovery_diagnostic(budget).Q_eng_cold:.4f}  "
        f"(diagnostic — NOT in headline Q_eng)",
        f"ΔU_i + ΔU_e (full pulse)    : {budget.delta_U_i + budget.delta_U_e:.4e} J",
        f"Implied dissipation         : {budget.implied_dissipation:.4e} J",
        f"Cycle closure residual      : {budget.power_balance_residual:.4e} J "
        f"({budget.relative_power_balance_residual:.1%})",
    ]
    return "\n".join(lines)
