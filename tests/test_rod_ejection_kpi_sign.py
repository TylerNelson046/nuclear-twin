"""Phase 2 regression — rod-ejection KPI sign matches the ODE transient."""

from __future__ import annotations

import numpy as np
import pytest

from cache.scenarios import get_cached_scenario, scenario_run_meta
from config import IDX_N, REA_EVENT_TIME_S, REA_WORTH_PCM
from scenarios.library import REA
from solvers.short_scale import snapshot_from_ode_result


def test_rod_ejection_post_event_reactivity_sign_matches_transient():
    """
    After REA, end-of-window net ρ (KPI path) must share the transient's sign:
    positive external rod worth remains, power settles above initial — not the
    opposite of the charts (the dual-path defect Phase 2 removes).
    """
    entry = get_cached_scenario("rod_ejection", {})
    meta = scenario_run_meta(entry, REA)
    sol = entry.sol

    comps0 = snapshot_from_ode_result(
        sol,
        rho_bias=meta["rho_bias"],
        B_ppm=meta["B_ppm"],
        rho_ext_func=meta["rho_ext_func"],
        boron_func=meta.get("boron_func"),
        t_idx=0,
    )
    comps_end = snapshot_from_ode_result(
        sol,
        rho_bias=meta["rho_bias"],
        B_ppm=meta["B_ppm"],
        rho_ext_func=meta["rho_ext_func"],
        boron_func=meta.get("boron_func"),
        t_idx=-1,
    )

    rho0 = comps0["total"] * 1e5
    rho_end = comps_end["total"] * 1e5
    ext_end = comps_end["external"] * 1e5

    assert abs(rho0) < 5.0, f"forced-critical start expected, got {rho0:.1f} pcm"
    assert ext_end == pytest.approx(REA_WORTH_PCM, abs=1.0)
    # Post-ejection settled state: external +550 pcm with Doppler/thermal recovery —
    # net ρ remains non-negative (same direction as the elevated power).
    assert rho_end > -50.0, (
        f"KPI end ρ {rho_end:.1f} pcm disagrees with REA transient direction"
    )

    n = sol.y[IDX_N]
    i_event = int(np.searchsorted(sol.t, REA_EVENT_TIME_S))
    assert float(n[-1]) > float(n[0]) * 1.05
    assert float(np.max(n[i_event:])) > float(n[0]) * 2.0
