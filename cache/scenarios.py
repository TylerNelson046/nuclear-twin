# cache/scenarios.py — Pre-compute and persist named PWR safety scenarios.
#
# Each entry in scenarios/library.py uses fixed HFP presets and config-driven
# drivers, so results are identical on every run. Solutions are computed once,
# stored on disk under cache/scenario_data/, and loaded into session_state.

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np

import config as cfg
from scenarios.library import SCENARIOS, Scenario
from solvers.short_scale import build_steady_state, run_pwr_short

_CACHE_DIR = Path(__file__).parent / "scenario_data"
_MANIFEST_PATH = _CACHE_DIR / "manifest.json"
_REPO_ROOT = Path(__file__).resolve().parents[1]

# Source files whose edits must invalidate scenario disk cache even if constants
# are unchanged. Includes config, this cache module, every PWR model used by the
# short-scale RHS, solver assembly, and scenario drivers (repair-a / A.6).
_FINGERPRINT_SOURCE_FILES: tuple[Path, ...] = (
    _REPO_ROOT / "config.py",
    _REPO_ROOT / "cache" / "scenarios.py",
    _REPO_ROOT / "physics" / "constants.py",
    _REPO_ROOT / "physics" / "thermal_hydraulics.py",
    _REPO_ROOT / "models" / "pwr" / "kinetics.py",
    _REPO_ROOT / "models" / "pwr" / "xenon.py",
    _REPO_ROOT / "models" / "pwr" / "samarium.py",
    _REPO_ROOT / "models" / "pwr" / "rods.py",
    _REPO_ROOT / "models" / "pwr" / "thermal.py",
    _REPO_ROOT / "solvers" / "short_scale.py",
    _REPO_ROOT / "scenarios" / "library.py",
)


@dataclass(frozen=True)
class ScenarioCacheEntry:
    """Cached ODE solution and run metadata for one named scenario."""

    scenario_key: str
    sol: Any
    rho_bias: float
    mdot: float
    B_ppm: float
    rod_worth_dk_k: float
    from_cache: bool


def _jsonable(value: Any) -> Any:
    """Convert numpy scalars/arrays to JSON-stable Python types."""
    if isinstance(value, np.ndarray):
        return [_jsonable(v) for v in value.tolist()]
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _source_hash() -> str:
    """Short hash of physics/solver/scenario sources that shape ODE solutions."""
    h = hashlib.sha256()
    for path in _FINGERPRINT_SOURCE_FILES:
        if path.is_file():
            h.update(path.read_bytes())
        else:
            h.update(str(path).encode())
    return h.hexdigest()[:16]


def _fingerprint() -> str:
    """
    Hash of every input that can change a scenario ODE solution.

    Includes decay coefficients / formula version, deliberate cache physics
    version, solver settings, key kinetics/thermal/poison constants, scenario
    definitions, and a source hash of the live RHS/driver modules. Attribute
    reads go through the ``config`` module object so tests can monkeypatch.
    """
    payload = {
        "SCENARIO_PHYSICS_VERSION": getattr(cfg, "SCENARIO_PHYSICS_VERSION", ""),
        "DECAY_HEAT_FORMULA_VERSION": getattr(cfg, "DECAY_HEAT_FORMULA_VERSION", ""),
        "DECAY_HEAT_A": _jsonable(cfg.DECAY_HEAT_A),
        "DECAY_HEAT_ALPHA": _jsonable(cfg.DECAY_HEAT_ALPHA),
        "DECAY_HEAT_T_MIN_S": float(cfg.DECAY_HEAT_T_MIN_S),
        "ODE_METHOD": cfg.ODE_METHOD,
        "ODE_RTOL": float(cfg.ODE_RTOL),
        "ODE_ATOL": float(cfg.ODE_ATOL),
        "B_BOC": float(cfg.B_BOC),
        "B_REF": float(cfg.B_REF),
        "BETA_TOTAL": float(cfg.BETA_TOTAL),
        "BETA_GROUPS": _jsonable(cfg.BETA_GROUPS),
        "LAMBDA_GROUPS": _jsonable(cfg.LAMBDA_GROUPS),
        "LAMBDA_PROMPT": float(cfg.LAMBDA_PROMPT),
        "ALPHA_DOPPLER": float(cfg.ALPHA_DOPPLER),
        "ALPHA_MOD": float(cfg.ALPHA_MOD),
        "MDOT_RATED": float(cfg.MDOT_RATED),
        "P_RATED_TH": float(cfg.P_RATED_TH),
        "T_INLET": float(cfg.T_INLET),
        "CP_FUEL": float(cfg.CP_FUEL),
        "CP_COOLANT": float(cfg.CP_COOLANT),
        "M_FUEL": float(cfg.M_FUEL),
        "M_COOLANT": float(cfg.M_COOLANT),
        "R_FC": float(cfg.R_FC),
        "K_XE": float(cfg.K_XE),
        "SIGMA_XE": float(cfg.SIGMA_XE),
        "K_SM": float(cfg.K_SM),
        "SIGMA_SM": float(cfg.SIGMA_SM),
        "RHO_EXCESS_BOC_PCM": float(cfg.RHO_EXCESS_BOC_PCM),
        "SCRAM_WORTH_PCM": float(cfg.SCRAM_WORTH_PCM),
        "SCRAM_DROP_TIME_S": float(cfg.SCRAM_DROP_TIME_S),
        "SCRAM_TRIP_TIME_S": float(cfg.SCRAM_TRIP_TIME_S),
        "REA_WORTH_PCM": float(cfg.REA_WORTH_PCM),
        "REA_EJECT_TIME_S": float(cfg.REA_EJECT_TIME_S),
        "REA_EVENT_TIME_S": float(cfg.REA_EVENT_TIME_S),
        "LOFA_FLOW_TAU_S": float(cfg.LOFA_FLOW_TAU_S),
        "LOFA_NATCIRC_FRAC": float(cfg.LOFA_NATCIRC_FRAC),
        "LOFA_EVENT_TIME_S": float(cfg.LOFA_EVENT_TIME_S),
        "BORON_DILUTION_RATE_PPM_PER_S": float(cfg.BORON_DILUTION_RATE_PPM_PER_S),
        "BORON_DILUTION_FLOOR_PPM": float(cfg.BORON_DILUTION_FLOOR_PPM),
        "BORON_EVENT_TIME_S": float(cfg.BORON_EVENT_TIME_S),
        "SBO_EVENT_TIME_S": float(cfg.SBO_EVENT_TIME_S),
        "SBO_HEATSINK_DERATE_FRAC": float(cfg.SBO_HEATSINK_DERATE_FRAC),
        "SBO_HEATUP_ENABLED": bool(cfg.SBO_HEATUP_ENABLED),
        "SBO_SG_DRYOUT_TAU_S": float(cfg.SBO_SG_DRYOUT_TAU_S),
        "SBO_DURATION_S": float(cfg.SBO_DURATION_S),
        "scenarios": {
            key: {
                "duration_s": float(sc.duration_s),
                "t_event_s": float(sc.t_event_s),
                "presets": {pk: _jsonable(pv) for pk, pv in sc.presets.items()},
                "has_decay_heat": sc.build_decay_heat is not None,
                "has_heatsink": sc.build_heatsink_frac is not None,
                "has_flow": sc.build_flow_frac is not None,
                "has_boron": sc.build_boron is not None,
                "has_rho_ext": sc.build_rho_ext is not None,
            }
            for key, sc in SCENARIOS.items()
        },
        "source_hash": _source_hash(),
    }
    raw = json.dumps(payload, sort_keys=True).encode()
    return hashlib.sha256(raw).hexdigest()[:16]


def build_scenario_t_eval(sc: Scenario) -> np.ndarray:
    """
    Hybrid output time grid for a scenario ODE solve.

    Log-spaced 1 ms–2 s for prompt transients, linear tail to duration_s,
    plus a fine window around t_event_s when the event falls outside 2 s.
    """
    n_lin = min(2000, max(600, int(sc.duration_s * 2)))
    parts: list[np.ndarray] = [
        np.array([0.0]),
        np.geomspace(1e-3, 2.0, 400),
        np.linspace(2.0, sc.duration_s, n_lin),
    ]
    if sc.t_event_s >= 2.0:
        t_ev = float(sc.t_event_s)
        parts.append(
            np.linspace(
                max(0.0, t_ev - 0.5),
                min(sc.duration_s, t_ev + 3.0),
                500,
            )
        )
    return np.unique(np.concatenate(parts))


def _run_scenario_ode(scenario_key: str) -> ScenarioCacheEntry:
    """Integrate one scenario from fixed HFP presets."""
    sc = SCENARIOS[scenario_key]
    mdot = float(cfg.MDOT_RATED)
    b_ppm = float(sc.presets["boron_ppm"])
    pwr_frac = sc.presets["power_pct"] / 100.0
    rod_dk_k = 0.0

    y0, rho_bias = build_steady_state(
        power_fraction=pwr_frac,
        B_ppm=b_ppm,
        mdot_kg_s=mdot,
        force_critical=True,
    )

    rho_ext = sc.build_rho_ext() if sc.build_rho_ext is not None else None
    flow_f = sc.build_flow_frac() if sc.build_flow_frac is not None else None
    boron_f = sc.build_boron() if sc.build_boron is not None else None
    decay_heat_f = sc.build_decay_heat() if sc.build_decay_heat is not None else None
    heatsink_f = sc.build_heatsink_frac() if sc.build_heatsink_frac is not None else None

    if rho_ext is not None:
        rho_ext_combined = (lambda ext, r: lambda t: ext(t) + r)(rho_ext, rod_dk_k)
    else:
        rho_ext_combined = (lambda r: lambda t: r)(rod_dk_k)

    sol = run_pwr_short(
        t_span=(0.0, sc.duration_s),
        y0=y0,
        rho_ext_func=rho_ext_combined,
        rho_bias=rho_bias,
        mdot_kg_s=mdot,
        B_ppm=b_ppm,
        t_eval=build_scenario_t_eval(sc),
        flow_frac_func=flow_f,
        boron_func=boron_f,
        decay_heat_func=decay_heat_f,
        heatsink_frac_func=heatsink_f,
    )

    return ScenarioCacheEntry(
        scenario_key=scenario_key,
        sol=sol,
        rho_bias=rho_bias,
        mdot=mdot,
        B_ppm=b_ppm,
        rod_worth_dk_k=rod_dk_k,
        from_cache=False,
    )


def _disk_path(scenario_key: str) -> Path:
    return _CACHE_DIR / f"{scenario_key}.npz"


def _save_entry(entry: ScenarioCacheEntry) -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        _disk_path(entry.scenario_key),
        t=entry.sol.t,
        y=entry.sol.y,
        rho_bias=entry.rho_bias,
        mdot=entry.mdot,
        B_ppm=entry.B_ppm,
        rod_worth_dk_k=entry.rod_worth_dk_k,
    )


def _load_entry(scenario_key: str) -> ScenarioCacheEntry:
    data = np.load(_disk_path(scenario_key))
    sol = SimpleNamespace(
        t=data["t"],
        y=data["y"],
        success=True,
    )
    return ScenarioCacheEntry(
        scenario_key=scenario_key,
        sol=sol,
        rho_bias=float(data["rho_bias"]),
        mdot=float(data["mdot"]),
        B_ppm=float(data["B_ppm"]),
        rod_worth_dk_k=float(data["rod_worth_dk_k"]),
        from_cache=True,
    )


def _disk_cache_valid() -> bool:
    if not _MANIFEST_PATH.exists():
        return False
    try:
        manifest = json.loads(_MANIFEST_PATH.read_text())
    except (json.JSONDecodeError, OSError):
        return False
    if manifest.get("fingerprint") != _fingerprint():
        return False
    return all(_disk_path(k).exists() for k in SCENARIOS)


def _write_manifest() -> None:
    _CACHE_DIR.mkdir(parents=True, exist_ok=True)
    _MANIFEST_PATH.write_text(
        json.dumps({"fingerprint": _fingerprint(), "scenarios": list(SCENARIOS.keys())}, indent=2)
    )


def compute_all_scenarios(*, force_recompute: bool = False) -> dict[str, ScenarioCacheEntry]:
    """
    Compute every registered scenario, using disk cache when valid.

    Args:
        force_recompute: ignore disk cache and re-integrate all scenarios

    Returns:
        dict mapping scenario key → ScenarioCacheEntry
    """
    if not force_recompute and _disk_cache_valid():
        return {key: _load_entry(key) for key in SCENARIOS}

    out: dict[str, ScenarioCacheEntry] = {}
    for key in SCENARIOS:
        entry = _run_scenario_ode(key)
        _save_entry(entry)
        out[key] = entry
    _write_manifest()
    return out


def ensure_scenarios_cached(
    session_state: Any,
    key: str = "scenario_cache",
    *,
    force_recompute: bool = False,
) -> dict[str, ScenarioCacheEntry]:
    """
    Return pre-computed scenario solutions, loading from session or disk.

    Args:
        session_state:   Streamlit session_state mapping
        key:             storage key in session_state
        force_recompute: discard cache and re-integrate all scenarios

    Returns:
        dict mapping scenario key → ScenarioCacheEntry
    """
    fp_key = f"{key}_fingerprint"
    fp = _fingerprint()
    if (
        force_recompute
        or key not in session_state
        or session_state.get(fp_key) != fp
    ):
        session_state[key] = compute_all_scenarios(force_recompute=force_recompute)
        session_state[fp_key] = fp
    return session_state[key]


def get_cached_scenario(
    scenario_key: str,
    session_state: Any,
    *,
    cache_key: str = "scenario_cache",
) -> ScenarioCacheEntry:
    """
    Return a cached scenario entry, ensuring the cache is populated first.

    Args:
        scenario_key:   key in SCENARIOS
        session_state:  Streamlit session_state
        cache_key:      session_state key for the scenario dict

    Returns:
        ScenarioCacheEntry for the requested scenario
    """
    cache = ensure_scenarios_cached(session_state, key=cache_key)
    if scenario_key not in cache:
        entry = _run_scenario_ode(scenario_key)
        cache[scenario_key] = entry
        session_state[cache_key] = cache
    return cache[scenario_key]


def scenario_run_meta(entry: ScenarioCacheEntry, sc: Scenario) -> dict[str, Any]:
    """
    Build the last_transient_meta dict for UI plotting (includes driver callables).

    Driver callables are rebuilt from the Scenario definition — they are not
    serialized in the cache.
    """
    rho_ext_raw = sc.build_rho_ext() if sc.build_rho_ext is not None else None
    if rho_ext_raw is not None:
        rho_ext_combined = (
            lambda ext, r: lambda t: ext(t) + r
        )(rho_ext_raw, entry.rod_worth_dk_k)
    else:
        rho_ext_combined = (lambda r: lambda t: r)(entry.rod_worth_dk_k)

    flow_f = sc.build_flow_frac() if sc.build_flow_frac is not None else None
    t_end = float(sc.duration_s)
    # Phase C — actual end-of-scenario flow (not the HFP start mdot).
    if flow_f is not None:
        end_flow_frac = float(flow_f(t_end))
    else:
        end_flow_frac = float(entry.mdot) / float(cfg.MDOT_RATED)
    end_mdot = end_flow_frac * float(cfg.MDOT_RATED)
    decay_f = sc.build_decay_heat() if sc.build_decay_heat is not None else None

    return {
        "rho_bias": entry.rho_bias,
        "mdot": end_mdot,
        "mdot_start": entry.mdot,
        "end_flow_frac": end_flow_frac,
        "B_ppm": entry.B_ppm,
        "rod_worth_dk_k": entry.rod_worth_dk_k,
        "rho_ext_func": rho_ext_combined,
        "boron_func": sc.build_boron() if sc.build_boron is not None else None,
        "decay_heat_func": decay_f,
        "flow_frac_func": flow_f,
        "from_cache": entry.from_cache,
        "scenario_key": sc.name,
        "is_scenario_end_state": True,
    }
