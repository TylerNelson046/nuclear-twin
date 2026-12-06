# LEGACY — frozen helion/ package (pre-FaithfulHelionSpec). Authoritative gates: tests/helion/
# tests/validation/test_edge_cases.py — 4.3 + 4.4: Edge case scenarios with tolerances.
#
# Three scenarios reachable with the fixed 50/50 D-He3 mix:
#   SC-1  Underdriven (Q_wall < 0, η_direct = 0)
#   SC-2  Ideal adiabatic β > 1 at design conditions; ODE β lower (losses)
#   SC-3  Magnet quench mid-pulse (very short pulse window)
#
# For each scenario: runs single_pulse.run(), prints the KPI table (4.3),
# then asserts pass/fail tolerances (4.4).
#
# Tolerances set from observed values (see inline comments). Do not tighten
# without re-running the ODE and verifying the physics hasn't changed.

from __future__ import annotations

import pytest

pytestmark = pytest.mark.legacy_helion

from helion.config import (
    HELION_B_MAX_T,
    HELION_P_HEAT_W,
    HELION_PULSE_WIDTH_S,
    HELION_T_BURN_KEV,
    HELION_T_PRE_KEV,
)
import helion.modes.single_pulse as _sp
from helion.physics.compression import ideal_adiabatic_peak_conditions

# ── Helpers ───────────────────────────────────────────────────────────────────

def _run(T_pre=None, T_post=None, pulse_width=None, eta=0.0, fill=1.0, P_heat=None):
    T_pre      = T_pre  if T_pre  is not None else HELION_T_PRE_KEV
    T_post     = T_post if T_post is not None else HELION_T_BURN_KEV
    pulse_width = pulse_width if pulse_width is not None else HELION_PULSE_WIDTH_S
    P_heat     = P_heat if P_heat is not None else HELION_P_HEAT_W
    return _sp.run(T_pre, T_post, pulse_width, eta_direct=eta, fill=fill, P_heat_W=P_heat)


def _print_kpi_table(label: str, kpis: dict) -> None:
    from helion.app.kpi_registry import SINGLE_PULSE_KPIS
    import math
    name_map = {
        "Wall-plug Q":        "Q_wall",
        "Scientific Q":       "Q_sci",
        "Pfus / Pbrem ratio": "ratio_pfus_pbrem",
        "Peak T":             "T_peak_keV",
        "Peak n":             "n_peak_cm3",
        "Peak B (β=1)":       "B_at_beta1_T",
        "Peak β":             "beta_val",
        "Triple product":     "triple_product",
        "Burnup fraction":    "f_burn",
        "Merge efficiency":   "eta_merge",
        "Neutron yield":      "N_neutrons",
        "Tritium production": "N_tritium",
    }
    print(f"\n{'═'*60}")
    print(f"  SCENARIO: {label}")
    print(f"{'─'*60}")
    print(f"  {'KPI':<28}  {'Unit':<12}  {'Value':>14}")
    print(f"{'─'*60}")
    for name, unit in SINGLE_PULSE_KPIS:
        key = name_map.get(name)
        if key and key in kpis:
            v = kpis[key]
            if isinstance(v, float) and not math.isfinite(v):
                val_str = "—"
            elif isinstance(v, float):
                if abs(v) > 1e4 or (abs(v) < 1e-3 and v != 0.0):
                    val_str = f"{v:.4e}"
                else:
                    val_str = f"{v:.4f}"
            else:
                val_str = str(v)
            print(f"  {name:<28}  {unit:<12}  {val_str:>14}")
    print(f"{'═'*60}")


# ═══════════════════════════════════════════════════════════════════════════════
# SC-1: Underdriven — η_direct = 0 (no direct energy conversion)
# ═══════════════════════════════════════════════════════════════════════════════

class TestUnderdrivenNoDecRecovery:
    """
    SC-1: η_direct = 0 removes all DEC output.

    Physical expectation:
      E_elec = E_fus × η_direct = 0 (no electricity recovered)
      Q_wall = (E_elec - E_heat) / E_heat = -1.0 exactly (all heating is lost)
      Q_sci  > 0 if fusion produces energy (independent of η)
      Fusion itself still occurs — only the conversion is absent.
    """

    @pytest.fixture(scope="class")
    def result(self):
        return _run(eta=0.0)

    def test_prints_table(self, result, capsys):
        _print_kpi_table("SC-1: Underdriven (η_direct = 0)", result["kpis"])
        captured = capsys.readouterr()
        assert "Underdriven" in captured.out

    def test_q_wall_exactly_minus_one(self, result):
        """Q_wall = (0 - E_heat)/E_heat = -1 when η=0, regardless of fusion power."""
        assert result["kpis"]["Q_wall"] == pytest.approx(-1.0, abs=1e-9)

    def test_q_sci_positive(self, result):
        """Scientific Q > 0 because D-He3 fusion is producing energy."""
        assert result["kpis"]["Q_sci"] > 0.0

    def test_fusion_energy_produced(self, result):
        """Fusion energy should be non-trivial (> 100 J) despite no DEC."""
        assert result["kpis"]["E_fus_J"] > 100.0

    def test_burnup_fraction_nonzero(self, result):
        """Some He-3 is consumed even without DEC."""
        assert result["kpis"]["f_burn"] > 0.0

    def test_neutrons_produced(self, result):
        """D-D side reactions produce neutrons (independent of η)."""
        assert result["kpis"]["N_neutrons"] > 0.0


# ═══════════════════════════════════════════════════════════════════════════════
# SC-2: Ideal adiabatic β > 1 at design conditions; ODE β lower due to losses
# ═══════════════════════════════════════════════════════════════════════════════

class TestBetaExceedsUnity:
    """
    SC-2: At design T_post = 100 keV and fill = 1.5, ideal adiabatic compression
    exceeds HELION_B_MAX_T → ideal β > 1. The ODE trajectory (with compression
    losses) achieves β ≪ ideal; the UI should flag the ideal/ODE mismatch.

    Physical interpretation: static T_post estimate overstates peak pressure.
    fill=1.5 is the design reject threshold per config (ideal β > 1 at T=100 keV).
    """

    _FILL = 1.5

    @pytest.fixture(scope="class")
    def result(self):
        return _run(T_post=HELION_T_BURN_KEV, fill=self._FILL, eta=0.0)

    def test_prints_table(self, result, capsys):
        _print_kpi_table(f"SC-2: ideal β > 1 (design T=100 keV, fill={self._FILL})", result["kpis"])
        captured = capsys.readouterr()
        assert "Peak β" in captured.out

    def test_ideal_beta_exceeds_one(self, result):
        """Ideal adiabatic β > 1 at design conditions — lossless pressure balance exceeded."""
        ideal = ideal_adiabatic_peak_conditions(
            HELION_T_PRE_KEV, HELION_T_BURN_KEV, self._FILL,
        )
        assert ideal["beta_at_Bmax"] > 1.0, (
            f"Expected ideal β > 1 at fill={self._FILL}, T=100 keV; "
            f"got {ideal['beta_at_Bmax']:.3f}"
        )

    def test_ode_beta_below_ideal_by_factor_two(self, result):
        """ODE Peak β is much lower than ideal adiabatic (compression losses)."""
        ideal = ideal_adiabatic_peak_conditions(
            HELION_T_PRE_KEV, HELION_T_BURN_KEV, self._FILL,
        )
        beta_ode = result["kpis"]["beta_val"]
        assert ideal["beta_at_Bmax"] / beta_ode > 2.0, (
            f"Expected ideal/ODE β > 2×; got ideal={ideal['beta_at_Bmax']:.3f}, "
            f"ODE={beta_ode:.3f}"
        )

    def test_simulation_completes_despite_ideal_beta_gt_one(self, result):
        """The ODE should complete even when ideal β > 1 (model doesn't hard-abort)."""
        assert result["sol"].success

    def test_b_at_beta1_consistent_with_peak_beta(self, result):
        """Peak β = (B_at_beta1 / B_max)² at V_min — mutually consistent KPIs."""
        from helion.config import HELION_B_MAX_T
        kp = result["kpis"]
        beta_from_B = (kp["B_at_beta1_T"] / HELION_B_MAX_T) ** 2
        assert kp["beta_val"] == pytest.approx(beta_from_B, rel=1e-4)
        assert 0.0 < kp["B_at_beta1_T"] < HELION_B_MAX_T, (
            f"B_at_beta1_T at V_min should be below magnet limit with losses; "
            f"got {kp['B_at_beta1_T']:.1f} T"
        )


# ═══════════════════════════════════════════════════════════════════════════════
# SC-3: Magnet quench mid-pulse (very short burn window)
# ═══════════════════════════════════════════════════════════════════════════════

class TestMagnetQuench:
    """
    SC-3: Simulate magnetic quench by truncating the burn window to 1 ms
    (vs standard 30 ms). The field collapses early — less fuel burns.

    Physical expectation:
      E_fus(1ms) << E_fus(30ms): much less time at peak conditions
      Burnup fraction drops proportionally with shorter burn window
      The ODE should complete without error (quench = early B_field collapse)
    """
    _QUENCH_PULSE_S = 0.001   # 1 ms — field collapses early

    @pytest.fixture(scope="class")
    def result_quench(self):
        return _run(pulse_width=self._QUENCH_PULSE_S, eta=0.0)

    @pytest.fixture(scope="class")
    def result_baseline(self):
        return _run(pulse_width=HELION_PULSE_WIDTH_S, eta=0.0)

    def test_prints_quench_table(self, result_quench, capsys):
        _print_kpi_table(
            f"SC-3: Quench (pulse truncated to {self._QUENCH_PULSE_S*1e3:.0f} ms)",
            result_quench["kpis"],
        )
        captured = capsys.readouterr()
        assert "Quench" in captured.out

    def test_prints_baseline_table(self, result_baseline, capsys):
        _print_kpi_table(
            f"SC-3 baseline (standard {HELION_PULSE_WIDTH_S*1e3:.0f} ms)",
            result_baseline["kpis"],
        )
        captured = capsys.readouterr()
        assert "baseline" in captured.out

    def test_oде_completes(self, result_quench):
        assert result_quench["sol"].success

    def test_fusion_energy_dramatically_reduced(self, result_quench, result_baseline):
        """Quench pulse (1ms) should produce << 10% of full-length fusion energy."""
        E_quench   = result_quench["kpis"]["E_fus_J"]
        E_baseline = result_baseline["kpis"]["E_fus_J"]
        ratio = E_quench / E_baseline
        assert ratio < 0.10, (
            f"Quench E_fus = {E_quench:.1f} J, baseline = {E_baseline:.1f} J, "
            f"ratio = {ratio:.3f} (expected < 0.10)"
        )

    def test_burnup_fraction_reduced(self, result_quench, result_baseline):
        """Burnup fraction must be lower with shortened burn window."""
        assert result_quench["kpis"]["f_burn"] < result_baseline["kpis"]["f_burn"]

    def test_neutrons_reduced(self, result_quench, result_baseline):
        """Shorter burn → fewer D-D side reactions → fewer neutrons."""
        assert result_quench["kpis"]["N_neutrons"] < result_baseline["kpis"]["N_neutrons"]

    def test_quench_absolute_e_fus(self, result_quench):
        """At 1ms burn, E_fus should be << 300 J (empirically validated at ~83 J)."""
        assert result_quench["kpis"]["E_fus_J"] < 300.0, (
            f"Quench E_fus = {result_quench['kpis']['E_fus_J']:.1f} J, expected < 300 J"
        )
