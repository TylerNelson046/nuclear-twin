# tests/test_msr_kinetics.py — MSR Steps M1-M3 gates: circulating-fuel kinetics.
# Spec ref: MSRSpec.md [M-1]..[M-4], anchors A1/A2/A11, invariants INV-M1/INV-M2.

import numpy as np
import pytest

import config as c
from models.pwr.kinetics import six_group_kinetics
from physics.msr import kinetics as k

ENRICHED = c.MSR_FUEL_CYCLE_ENRICHED_U
THORIUM = c.MSR_FUEL_CYCLE_THORIUM


# ---------- Step M1: pump-off limit == PWR six-group kinetics (INV-M1) ----------

def test_pump_off_matches_pwr_kinetics():
    """M1 / INV-M1: with f_flow→0 the circulating model reduces to PWR point kinetics."""
    n = 1.0
    C = c.BETA_GROUPS / c.LAMBDA_PROMPT * n / c.LAMBDA_GROUPS  # PWR equilibrium precursors
    rho = -100e-5
    dn_pwr, dC_pwr = six_group_kinetics(n, C, rho)
    # in-loop precursors decouple (start at 0); in-core precursors = PWR precursors
    dn, dCc, dCl = k.circulating_kinetics(n, C, np.zeros(6), rho, f_flow=0.0, fuel_cycle=ENRICHED)
    assert dn == pytest.approx(dn_pwr, rel=1e-12)
    np.testing.assert_allclose(dCc, dC_pwr, rtol=1e-12)
    # loop precursors (zero) only decay: dCl = 0 here
    np.testing.assert_allclose(dCl, np.zeros(6), atol=1e-15)


def test_pump_off_beta_eff_is_static():
    """M1 / INV-M1: β_eff → β_total when the pump is off (no circulation loss)."""
    assert k.beta_effective(0.0, ENRICHED) == pytest.approx(c.BETA_TOTAL, rel=1e-12)
    assert k.circulation_loss_pcm(0.0, ENRICHED) == pytest.approx(0.0, abs=1e-9)


# ---------- Step M2: precursor conservation + steady-state closed form ----------

def test_precursor_conservation_decay_only(seed=0):
    """M2 / INV-M2: with no fission source, total precursors only decay (exchange cancels)."""
    rng = np.random.default_rng(seed)
    Cc = rng.uniform(0, 1, 6)
    Cl = rng.uniform(0, 1, 6)
    _, dCc, dCl = k.circulating_kinetics(0.0, Cc, Cl, rho=0.0, f_flow=1.0, fuel_cycle=ENRICHED)
    # d(Cc+Cl)/dt must equal pure radioactive decay -λ(Cc+Cl): advect/return terms cancel
    expected = -c.LAMBDA_GROUPS * (Cc + Cl)
    np.testing.assert_allclose(dCc + dCl, expected, rtol=1e-12)


def test_equilibrium_zeroes_precursor_derivatives():
    """M2: precursor_equilibrium() is a true fixed point of [M-2]/[M-3]."""
    for f in (0.3, 1.0, 1.5):
        Cc, Cl = k.precursor_equilibrium(n=1.0, f_flow=f, fuel_cycle=ENRICHED)
        _, dCc, dCl = k.circulating_kinetics(1.0, Cc, Cl, rho=0.0, f_flow=f, fuel_cycle=ENRICHED)
        np.testing.assert_allclose(dCc, 0.0, atol=1e-12)
        np.testing.assert_allclose(dCl, 0.0, atol=1e-12)


def test_beta_eff_matches_incore_equilibrium_fraction():
    """M2/M4: β_eff equals the in-core delayed production fraction at steady state."""
    f = 1.0
    Cc, _ = k.precursor_equilibrium(n=1.0, f_flow=f, fuel_cycle=ENRICHED)
    delayed_incore = float(np.dot(c.LAMBDA_GROUPS, Cc))     # Σ λ_i C_i^core
    static_source = c.BETA_TOTAL / c.LAMBDA_PROMPT * 1.0     # Σ β_i n/Λ
    assert delayed_incore / static_source == pytest.approx(
        k.beta_effective(f, ENRICHED) / c.BETA_TOTAL, rel=1e-9
    )


# ---------- Step M3: circulation-loss anchors A1/A2 ----------

def test_circulation_loss_nominal_flow_A1():
    """A1: Δβ_circ ≈ 212 pcm at nominal flow (accept 190-215; closed form gives ~204)."""
    loss = k.circulation_loss_pcm(1.0, ENRICHED)
    assert 190.0 <= loss <= 215.0


def test_circulation_loss_zero_flow_A2():
    """A2: Δβ_circ = 0 at zero flow (pump off)."""
    assert k.circulation_loss_pcm(0.0, ENRICHED) == pytest.approx(0.0, abs=1e-9)


def test_circulation_loss_monotonic_in_flow():
    """Higher flow → more precursors swept out → larger β_eff loss."""
    losses = [k.circulation_loss_pcm(f, ENRICHED) for f in (0.25, 0.5, 1.0, 2.0)]
    assert all(a < b for a, b in zip(losses, losses[1:]))


# ---------- Thorium (A11): U-233 kinetics ----------

def test_thorium_uses_u233_set_A11():
    """A11: THORIUM selects the U-233 set (β_total ≈ 0.00264) and recomputes the loss."""
    b, lam, bt = k.delayed_neutron_set(THORIUM)
    assert bt == pytest.approx(c.BETA_TOTAL_U233)
    np.testing.assert_array_equal(lam, c.LAMBDA_GROUPS_U233)
    # U-233 absolute circulation loss is smaller than U-235 (lower β), still positive
    loss_u233 = k.circulation_loss_pcm(1.0, THORIUM)
    assert 0.0 < loss_u233 < k.circulation_loss_pcm(1.0, ENRICHED)
