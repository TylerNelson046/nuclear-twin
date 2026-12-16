# NUCLEARTWIN

Streamlit multi-reactor digital twin / teaching simulator — PWR, MSR, tokamak, and Helion FRC.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
pytest tests/ -q
```

## Verification story

Every visible number is meant to be trustable. Work lands in gated phases: physics specs (`SPEC.md`, `MSRSpec.md`, `TokamakSpec.md`, `FaithfulHelionSpec.md` / `HelionTwoModeSpec.md`) → implementation under `CLAUDE.md` invariants → pytest green → git tag (`phase-0` … `phase-7`, then `phase-r0` …).

- **Completed teaching excision:** `Refinement.md` (Phases 0–7).
- **Repair campaigns:** `NewAdditions.md` (R0–R6, complete) and `RRepair.md` (Phases A–F). Phase 8 (PWR Live Plant) is implemented; Phase F is under independent re-audit. Phase 9 (Helion 1D) and game mode stay gated.
- **Verification chain (what is evidenced, and what is not).** Dec 8 full diagnostic and plan of attack → `NewAdditions.md` R-series (R0–R6, tags `phase-r0` … `phase-r6`) → independent audit of `phase-r6` (Step 0/R1/R2/R4/R5/R6 Partial; R3 Fail — see the `RRepair.md` header) → `RRepair.md` repair Phases A–E (gates in `docs/gates/repair-a.md` … `repair-e.md`; tag `repair-a`) → Phase 8 PWR Live Plant (`9b32a0f`) → Phase F final cleanup (`docs/gates/phase-f.md`). Phase F was independently audited once (physics and deletions confirmed exact; six blockers found) and repaired on the same branch; **the repair is verified by the suite and the gate record but has not yet received a second independent audit — it is not yet a clean pass.**
- **Live inventory:** [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md).
- **Fitted / back-fit constants:** [`DERIVATIONS.md`](DERIVATIONS.md) — calibrations only; the in-app equations guide surfaces the same chips (including `K_XE` / `K_SM`).

Default branch story: workshop on `production`; `main` fast-forwards at approved gates.
