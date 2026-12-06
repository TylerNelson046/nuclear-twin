# SPEC_EXTENSIONS.md — Helion physics beyond SPEC.md Part II

**Authority:** Equations in this file must be reviewed before implementing **HELIONREDESIGN.md
Track B Stage 5 / Ground-Zero Phase 5+** items (B_drive, β=1 state vector, D-T fuel mode, LCOE).

**Status:** Stub — no extensions approved yet.

| Extension | Status | Target module |
|-----------|--------|---------------|
| `B_drive_func(t)` magnet profile | Not written | `helion/core/pulse_solver.py` |
| β=1 pressure balance in ODE state | Not written | `helion/physics/compression.py` |
| 8-element pulse state vector | Not written | `helion/core/state.py` |
| D-T fuel mode (14.1 MeV neutron branch) | Not written | `helion/physics/reactivity.py` |
| LCOE / component cycle life | Not written | `helion/modes/lifetime.py` |

Until a row is filled with equations and constants, **do not implement** that extension.
