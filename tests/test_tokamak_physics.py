# tests/test_tokamak_physics.py — Tokamak Steps T0-T6 gates: geometry, limits, fusion,
# confinement, losses, power balance. Spec ref: TokamakSpec.md [T-1]..[T-14]; invariants
# INV-T1..INV-T7. Anchors A4 (q95), A8 (Greenwald), A10 (brem/loss), A11 (ignition ordering).

import math

import numpy as np
import pytest

import config as c
from physics.helion.reactivity import sigma_v_dt_si
from physics.tokamak import confinement, fusion, geometry, limits, losses, power_balance
from physics.tokamak.machines import ITER, SPARC, get_machine


# ---------------- T0: state vector + machine registry ----------------

def test_state_length_and_roundtrip():
    """T0: length-2 state packs/unpacks in canonical order."""
    from physics.tokamak import state
    y = state.pack(3.5e8, 4.2e18)
    assert len(y) == c.TOK_STATE_LEN == 2
    assert y[c.TOK_IDX_W] == pytest.approx(3.5e8)
    assert y[c.TOK_IDX_NHE] == pytest.approx(4.2e18)
    assert (c.TOK_IDX_W, c.TOK_IDX_NHE) == (0, 1)


def test_machine_registry():
    """T0: ITER/SPARC registries carry every reference constant."""
    assert ITER.B0 == 5.3 and ITER.Ip == 15.0 and ITER.R0 == 6.2
    assert SPARC.B0 == 12.2 and SPARC.Ip == 8.7
    assert ITER.epsilon == pytest.approx(2.0 / 6.2)
    with pytest.raises(KeyError):
        get_machine("NOTAMACHINE")


# ---------------- T1: geometry [T-1],[T-2] ----------------

def test_iter_plasma_volume():
    """T1: ITER plasma volume ~ 830-910 m^3 (2 pi^2 R a^2 kappa)."""
    V = geometry.plasma_volume(ITER)
    assert 820.0 < V < 920.0


def test_temperature_energy_roundtrip():
    """T1 [T-2]: T -> W -> T round-trips exactly."""
    V = geometry.plasma_volume(ITER)
    n_e, n_i, T = 1.0e20, 1.0e20, 9.0
    W = geometry.W_from_temperature(T, n_e, n_i, V)
    assert geometry.temperature_from_W(W, n_e, n_i, V) == pytest.approx(T, rel=1e-12)


# ---------------- T2: limits [T-3],[T-4],[T-5] ----------------

def test_greenwald_limit_iter():
    """T2 / A8: ITER Greenwald limit n_G = Ip/(pi a^2) ~ 1.19e20 m^-3."""
    n_G = limits.greenwald_density(ITER)
    assert n_G == pytest.approx(15.0 / (math.pi * 4.0) * 1e20, rel=1e-9)
    assert 1.1e20 < n_G < 1.3e20


def test_q95_iter_and_sparc():
    """
    T2 / A4: ITER q95 ~ 3.0 (accept 2.7-3.4); SPARC q95 ~ 3.4-3.9 ([T-5] note); both > q95_min.

    Both bands are the spec's own stated validation ranges. Do not widen them to fit an
    output — feeding the SEPARATRIX triangularity (SPARC delta_sep = 0.54) into [T-5] instead
    of delta_95 over-drives its delta^2/delta^3 terms and pushes q95 to 3.95, and a widened
    band would hide exactly that.
    """
    q_iter = limits.safety_factor_q95(ITER)
    q_sparc = limits.safety_factor_q95(SPARC)
    assert 2.7 < q_iter < 3.4
    assert 3.4 < q_sparc < 3.9
    assert q_iter > c.Q95_MIN_TOK and q_sparc > c.Q95_MIN_TOK


def test_triangularity_is_the_95_percent_surface_value():
    """
    [T-5] delta convention: q95's shaping correction is evaluated on the 95% flux surface, so
    both machines must carry delta_95, not delta_sep (0.485 ITER / 0.54 SPARC per S1, S7).
    delta has no other consumer, so this convention is q95's alone.
    """
    assert ITER.delta == pytest.approx(0.33)
    assert SPARC.delta == pytest.approx(0.40)
    assert SPARC.delta < 0.54, "delta_sep leaked back into the q95 formula"


def test_troyon_fraction_positive():
    """T2 [T-4]: beta fraction is beta_N / beta_N,limit and scales with beta."""
    b1 = limits.beta_fraction(ITER, 0.02)
    b2 = limits.beta_fraction(ITER, 0.04)
    assert b2 == pytest.approx(2.0 * b1, rel=1e-9)


# ---------------- T3: fusion [T-6],[T-7] ----------------

def test_reactivity_reuses_bosch_hale():
    """T3 [T-6]: D-T reactivity is exactly the Helion Bosch-Hale implementation."""
    assert fusion.reactivity_dt(15.0) == sigma_v_dt_si(15.0)
    assert fusion.reactivity_dt(0.0) == 0.0


def test_alpha_neutron_split_conserves_energy():
    """T3 / INV-T4: P_alpha + P_n = P_fus and f_alpha = E_alpha/E_DT (pure constant)."""
    fp = fusion.fusion_power(1.0e20, 12.0, 800.0, f_prof=1.0)
    assert fp.P_alpha + fp.P_n == pytest.approx(fp.P_fus, rel=1e-12)
    assert fp.P_alpha == pytest.approx(c.F_ALPHA_TOK * fp.P_fus, rel=1e-12)
    assert c.F_ALPHA_TOK == pytest.approx(0.2004, abs=1e-4)


def test_profile_factor_scales_power_linearly():
    """T3 [T-7]: fusion power scales linearly with the profile-peaking factor."""
    a = fusion.fusion_power(1.0e20, 12.0, 800.0, f_prof=1.0).P_fus
    b = fusion.fusion_power(1.0e20, 12.0, 800.0, f_prof=2.0).P_fus
    assert b == pytest.approx(2.0 * a, rel=1e-12)


# ---------------- T4: confinement [T-8] ----------------

def test_tauE_power_degradation_monotone():
    """T4 / INV-T3: tau_E strictly decreases in heating power (exponent -0.69)."""
    t_lo = confinement.confinement_time(ITER, 1.0e20, 50.0, H98=1.0)
    t_hi = confinement.confinement_time(ITER, 1.0e20, 150.0, H98=1.0)
    assert t_hi < t_lo


def test_tauE_iter_reference_scaling():
    """T4 / A3: pure IPB98(y,2) at ITER reference (n=1e20, P=100 MW, H=1) ~ 3.0-4.0 s."""
    tau = confinement.confinement_time(ITER, 1.0e20, 100.0, H98=1.0)
    assert 3.0 < tau < 4.0


def test_tauE_scales_with_H98():
    """T4 [T-8]: tau_E is linear in the H-mode multiplier."""
    t1 = confinement.confinement_time(ITER, 1.0e20, 100.0, H98=1.0)
    t2 = confinement.confinement_time(ITER, 1.0e20, 100.0, H98=1.2)
    assert t2 == pytest.approx(1.2 * t1, rel=1e-12)


# ---------------- T5: losses [T-9],[T-10],[T-11] ----------------

def test_dilution_clean_plasma_is_pure_fuel():
    """T5 / INV-T5: no ash, Z_eff=1 -> f_DT = 1, n_DT = n_e."""
    comp = losses.fuel_composition(1.0e20, 0.0, 1.0)
    assert comp.f_DT == pytest.approx(1.0, rel=1e-12)
    assert comp.n_DT == pytest.approx(1.0e20, rel=1e-12)
    assert comp.n_imp == 0.0


def test_dilution_reduces_fuel_fraction():
    """T5 / INV-T5: impurities and ash can only remove fuel (f_DT <= 1, n_DT >= 0)."""
    comp = losses.fuel_composition(1.0e20, 3.0e18, 2.0)
    assert comp.f_DT < 1.0
    assert comp.n_DT >= 0.0
    # quasineutrality closes
    q = comp.n_DT + c.Z_HE_TOK * comp.n_He + c.Z_IMP_TOK * comp.n_imp
    assert q == pytest.approx(1.0e20, rel=1e-9)


def test_bremsstrahlung_sink_only():
    """T5 / INV-T6: P_brem >= 0 always; zero at T=0."""
    assert losses.bremsstrahlung_power(1.0e20, 0.0, 1.7, 800.0) == 0.0
    assert losses.bremsstrahlung_power(1.0e20, 10.0, 1.7, 800.0) > 0.0


def test_transport_loss_requires_positive_tauE():
    """T5 [T-11]: P_loss = W/tau_E; guards tau_E <= 0."""
    assert losses.transport_loss(1.0e8, 2.0) == pytest.approx(5.0e7)
    with pytest.raises(ValueError):
        losses.transport_loss(1.0e8, 0.0)


# ---------------- T6: power balance diagnostics [T-12]..[T-14] ----------------

def _iter_diag(T_keV=9.0, n_He=0.0, P_aux=50.0):
    V = geometry.plasma_volume(ITER)
    n_e = limits.density_from_greenwald_fraction(ITER, 0.85)
    comp = losses.fuel_composition(n_e, n_He, 1.7)
    W = geometry.W_from_temperature(T_keV, n_e, comp.n_i, V)
    return power_balance.diagnostics(ITER, W, n_He, n_e=n_e, Z_eff=1.7, P_aux_MW=P_aux, H98=1.0)


def test_brem_below_transport_loss():
    """T6 / A10: at the ITER reference point P_brem/P_loss < 0.5."""
    d = _iter_diag()
    assert d.P_brem / d.P_loss < 0.5


def test_gain_and_ignition_sentinel():
    """T6 / INV-T9: Q finite for P_aux>0; ignition sentinel as P_aux -> 0."""
    d = _iter_diag(P_aux=50.0)
    assert 0.0 < d.Q < power_balance.Q_IGNITED_SENTINEL
    d0 = _iter_diag(P_aux=0.0)
    assert d0.Q == power_balance.Q_IGNITED_SENTINEL


def test_triple_product_definition():
    """T6 [T-14]: triple product = n_e * T * tau_E."""
    d = _iter_diag()
    assert d.triple == pytest.approx(d.n_e * d.T_keV * d.tau_E, rel=1e-12)


def test_no_reactivity_in_module():
    """INV-T1: the tokamak physics package defines no reactivity/precursor/critical-mass API."""
    import physics.tokamak as pkg
    import pkgutil
    names = []
    for _, modname, _ in pkgutil.iter_modules(pkg.__path__):
        names.append(modname)
    # sanity: our expected modules exist; none is named for neutron multiplication
    for forbidden in ("kinetics", "reactivity", "criticality", "precursor"):
        assert forbidden not in names
