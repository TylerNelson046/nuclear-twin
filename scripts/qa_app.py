"""Browser-QA launcher: runs the real ``app.py`` with session state preset from a ``?qa=<name>`` query param.

Used only by ``scripts/browser_qa.py`` (headless Chrome at 1440x900). It sets Streamlit session-state keys
once per ``qa`` value and then runs ``app.py`` unchanged — no app code is bypassed.
"""
import os
import runpy
import sys
from pathlib import Path

REPO = str(Path(__file__).resolve().parent.parent)
sys.path.insert(0, REPO)
os.chdir(REPO)
import streamlit as st  # noqa: E402

_SNAP = {"app_view": "PWR", "active_reactor": "PWR", "pwr_view_mode": "snapshot"}
STATES: dict[str, dict] = {
    "home": {},
    "pwr_live": {"app_view": "PWR", "active_reactor": "PWR"},
    "pwr_snap": dict(_SNAP),
    "pwr_super": {**_SNAP, "power_pct": 100, "pwr_boron_ppm": 0, "coolant_flow_pct": 100, "rod_insertion_pct": 0},
    "pwr_invalid": {**_SNAP, "power_pct": 100, "pwr_boron_ppm": 2000, "coolant_flow_pct": 20, "rod_insertion_pct": 0},
    "pwr_deep_sub": {**_SNAP, "power_pct": 0, "pwr_boron_ppm": 2000, "coolant_flow_pct": 100,
                     "rod_insertion_pct": 100},
    "msr": {"app_view": "MSR", "active_reactor": "MSR"},
    "tok_iter": {"app_view": "Tokamak", "active_reactor": "Tokamak", "tok_machine": "ITER"},
    "tok_iter_extreme": {"app_view": "Tokamak", "active_reactor": "Tokamak", "tok_machine": "ITER",
                         "tok_paux_ITER": 150.0, "tok_fg_ITER": 1.15, "tok_zeff_ITER": 3.0, "tok_ip_ITER": 21.0,
                         "tok_b0_ITER": 6.9, "tok_h98": 1.5},
    "tok_sparc": {"app_view": "Tokamak", "active_reactor": "Tokamak", "tok_machine": "SPARC"},
    "tok_cmp": {"app_view": "Tokamak", "active_reactor": "Tokamak", "tok_machine": "COMPARE"},
    "helion": {"app_view": "Helion", "active_reactor": "Helion"},
    "compare_all": {"app_view": "Compare", "active_reactor": "Compare"},
}
q = st.query_params.get("qa", "home")
if st.session_state.get("_qa") != q:
    for k, v in STATES.get(q, {}).items():
        st.session_state[k] = v
    st.session_state["_qa"] = q
runpy.run_path(REPO + "/app.py", run_name="__main__")
