# Gate: repair-e (Phase E — Family coherence)

**Base tip:** `37fd9da` (`production`)  
**Brief:** `RRepair.md` Phase E + Decision 8 + Appendix A (MSR Δβ, Helion residual)  
**Status:** E.1–E.6 + audit rounds 1–3 blockers fixed with rendered AppTest proof. Awaiting independent audit.  
**Do not tag. Do not FF `main`. Do not start Phase F / 8 / 9.**

Pinning rule: do not embed this file's own commit SHA as "ending commit."

---

## Checklist

| Item | Requirement | Status |
|------|-------------|--------|
| E.1–E.6 / Appx A | Prior Phase E work | DONE |
| Audit R1 | Slider ownership; 3 levers; η_circuit 97.5%; terminate T+P_fus; f_G≥1; Z_eff disclose; MSR xenon y2 | DONE |
| Audit R2/R3 | Counterfactual disclosure; E_cap partition ≡100% (fusion aside); label honesty; gap Ti/Te Q + combined ~0.9297; terminated power-balance omit operating T; single-cycle plug on secondary; xenon min-span | DONE |

---

## Code-generated gate values (no physics equation changes)

### Tokamak Compare defaults (100% of each machine’s design)

| Machine | f_G | Z_eff | P_aux [MW] | T [keV] | Q | P_fus [MW] | House [MWe] |
|---------|-----|-------|------------|---------|---|------------|-------------|
| ITER | 0.85 | 1.7 | 50.0 | **8.9584** | **9.3046** | **465.23** | **125.0** |
| SPARC | 0.37 | 1.5 | 11.0 | **7.2684** | **10.3901** | **114.29** | **27.5** |

Z_eff % of design outside **[1.0, 3.0]** → disclosed `(raw, applied)` clamps (e.g. SPARC @ 250% → 3.75→3.0).

### Terminated ITER

| Surface | Behavior |
|---------|----------|
| KPIs / burn traces | T + P_fus zeroed; performance collapsed |
| POPCON | Operating-point star omitted |
| Power balance | Operating-T line **omitted**; curves labeled mathematical / TERMINATED |
| f_G=1.000 | Inclusive TRIP + terminated |

### Helion Decision 8 + ledger / gap

| Quantity | Value |
|----------|-------|
| Faithful Q_eng (η_circuit=0) | **0.032082** |
| T_i/T_e=10 alone Q_eng | **≈0.032084** (insufficient; ΔQ tiny) |
| Combined IF @ η_recover=.95, η_circuit=.95, T_i/T_e=10 | **≈0.9297** |
| E_cap partition (sources+sinks) | **100%** exactly (fusion excluded) |
| Fusion recovery | **≈9.437e-05%** of E_cap (scientific precision; not an E_cap slice) |
| Contested levers | 3 (η_recover, T_i/T_e, η_circuit); η_circuit dominates; L3 tiny |
| Labels | η_recover≤95% and T_i/T_e=2.7 are **assumptions / hypothetical**, not demonstrated device behavior; S10 demonstrated applies to η_circuit≤95% only |
| Counterfactuals | Shared Faithful ledger for the Faithful result; exploration / gap use **disclosed** counterfactual trajectories |

### MSR

| Mode | Axis rule |
|------|-----------|
| Compare net_only | Xenon on y2; primary net/Δβ; y2 min-span ≥100 pcm |
| Single-cycle | Plug (~+2726) + xenon on y2; primary net/feedbacks/Δβ (~+204 readable) |

### Physics diffs

**None** to governing equations or vault constants.

---

## Suite / probes (actual evidence)

- Full suite (local tip): **1165+ passed, 3 xfailed, 0 failed** — reconfirm after this tip push; see CI.
- Deep AppTests: `tests/test_repair_e_audit2.py`, `tests/test_repair_e_audit3.py` (ledger precision, gap honesty, terminated power balance, non-default Z_eff clamp, single-cycle MSR axes).
- Probe matrix: `PYTHONPATH=. python3 scripts/phase_e_probe_matrix.py` → **22/22**.
- Browser pixel QA: **deferred — not claimed from AppTest.**

---

## Remaining / deferred

- Browser pixel QA.
- Phase F / 8 / 9: out of scope.
