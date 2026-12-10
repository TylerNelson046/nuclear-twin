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
- **Active repair campaign:** `NewAdditions.md` (R0–R6). Phase 8 (Live Plant) stays gated.
- **Live inventory:** [`docs/PROJECT_STATE.md`](docs/PROJECT_STATE.md).
- **Fitted / back-fit constants:** [`DERIVATIONS.md`](DERIVATIONS.md) — calibrations only; the in-app equations guide surfaces the same chips (including `K_XE` / `K_SM`).

Default branch story: workshop on `production`; `main` fast-forwards at approved gates.
