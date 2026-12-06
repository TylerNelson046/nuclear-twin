# helion/__init__.py — Helion FRC D-He3 fusion reactor digital twin package.
# Sub-packages mirror the PWR layout:
#   physics/   — ODE-level physics models (Eqs II.1–II.2; mirrors models/pwr/)
#   core/      — ODE integrators (mirrors solvers/)
#   modes/     — High-level run orchestration (single pulse, multi-pulse, lifetime)
#   storage/   — Baseline pre-computation and cache (mirrors cache/)
#   app/       — Streamlit UI modules (mirrors ui/)
#   config.py  — Helion-specific physical constants (mirrors config.py)
