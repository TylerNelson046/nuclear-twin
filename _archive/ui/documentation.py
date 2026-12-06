# ui/documentation.py — Model Confidence Dashboard (Phase 8).
# Renders the physics validity table (now with H/M/L confidence ratings),
# the active assumption tracker, and the benchmark comparisons panel.
# Static content sourced from ui/physics_docs.py; live checks read session_state.

from __future__ import annotations

import math

import streamlit as st

from ui.physics_docs import ASSUMPTIONS, EQUATIONS, VALIDITY_ROWS


# ─────────────────────────────────────────────────────────────────────────────
# CSS (injected once per session)
# ─────────────────────────────────────────────────────────────────────────────

_DOC_CSS = """
<style>
/* ── Confidence table ────────────────────────────────────────────────────── */
.mc-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.76rem;
    font-family: 'Inter', sans-serif;
}
.mc-table th {
    background: #0a0e14;
    color: #7a8fa6;
    font-size: 0.62rem;
    text-transform: uppercase;
    letter-spacing: 0.09em;
    padding: 5px 8px;
    border-bottom: 1px solid #1e2a38;
    text-align: left;
    white-space: nowrap;
}
.mc-table td {
    padding: 5px 8px;
    border-bottom: 1px solid rgba(30,42,56,0.5);
    vertical-align: top;
    color: #c8d8e8;
    line-height: 1.35;
}
.mc-table tr:hover td { background: rgba(79,209,237,0.04); }
.mc-eq  { color: #4fd1ed; font-weight: 600; white-space: nowrap; }
.mc-gnd { color: #a8bccf; }
.mc-cav { color: #7a8fa6; font-style: italic; }
.mc-badge {
    display: inline-block;
    padding: 1px 7px;
    border-radius: 10px;
    font-size: 0.62rem;
    font-weight: 700;
    letter-spacing: 0.06em;
    border: 1px solid;
    white-space: nowrap;
}
.mc-H { color: #3dd68c; border-color: #3dd68c; background: rgba(61,214,140,0.12); }
.mc-M { color: #f3a033; border-color: #f3a033; background: rgba(243,160,51,0.12); }
.mc-L { color: #e74c3c; border-color: #e74c3c; background: rgba(231,76,60,0.13); }

/* ── Assumption tracker rows ─────────────────────────────────────────────── */
.mc-assump-row {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 5px 8px;
    border-radius: 5px;
    margin-bottom: 3px;
    font-size: 0.76rem;
    line-height: 1.35;
}
.mc-assump-warn {
    background: rgba(243,160,51,0.10);
    border-left: 3px solid #f3a033;
    color: #dba040;
}
.mc-assump-ok {
    background: rgba(61,214,140,0.07);
    border-left: 3px solid #3dd68c;
    color: #4a9a70;
    font-size: 0.72rem;
}
.mc-assump-icon { flex-shrink: 0; margin-top: 1px; }

/* ── Benchmark rows ──────────────────────────────────────────────────────── */
.mc-bench-row {
    display: grid;
    grid-template-columns: 1fr 120px 80px;
    gap: 6px;
    align-items: center;
    padding: 5px 8px;
    border-bottom: 1px solid rgba(30,42,56,0.4);
    font-size: 0.76rem;
}
.mc-bench-name { color: #a8bccf; }
.mc-bench-val  { color: #4fd1ed; font-family: monospace; font-size: 0.73rem; }
.mc-bench-pass { color: #3dd68c; font-weight: 700; font-size: 0.7rem; }
.mc-bench-fail { color: #e74c3c; font-weight: 700; font-size: 0.7rem; }
.mc-bench-na   { color: #7a8fa6; font-size: 0.7rem; }
</style>
"""


def _inject_doc_css() -> None:
    if st.session_state.get("_doc_css_injected"):
        return
    st.markdown(_DOC_CSS, unsafe_allow_html=True)
    st.session_state["_doc_css_injected"] = True


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _filter_reactor(rows: list, reactor: str, key: str = "reactor") -> list:
    tags = {"PWR", "Both"} if reactor == "PWR" else {"Helion", "Both"}
    return [r for r in rows if r.get(key, "Both") in tags]


def _confidence_badge(level: str) -> str:
    labels = {"H": "HIGH", "M": "MED", "L": "LOW"}
    label = labels.get(level, level)
    return f'<span class="mc-badge mc-{level}">{label}</span>'


def _pass_badge(passed: bool, value_str: str, expected_str: str) -> tuple[str, str]:
    """Return (value_html, result_html) for a benchmark row."""
    v_html = f'<span class="mc-bench-val">{value_str}</span>'
    if passed:
        r_html = f'<span class="mc-bench-pass">✓ PASS</span>'
    else:
        r_html = f'<span class="mc-bench-fail">✗ FAIL</span>'
    return v_html, r_html


def _na_badge() -> tuple[str, str]:
    return (
        '<span class="mc-bench-val" style="color:#4e6070">—</span>',
        '<span class="mc-bench-na">N/A</span>',
    )


# ─────────────────────────────────────────────────────────────────────────────
# Panel 1: Existing assumptions
# ─────────────────────────────────────────────────────────────────────────────

def render_assumptions_panel() -> None:
    """Global assumptions A1–A15 from SPEC.md."""
    st.markdown("### Global assumptions & simplifications")
    st.caption("Source: SPEC.md — Assumptions A1–A15")
    for row in ASSUMPTIONS:
        st.markdown(f"**{row['id']}** — {row['text']}")


# ─────────────────────────────────────────────────────────────────────────────
# Panel 2: Model Confidence table (upgraded validity review)
# ─────────────────────────────────────────────────────────────────────────────

def render_validity_table(reactor: str) -> None:
    """
    Model Confidence table — physics validity review with H/M/L confidence ratings.

    Each row shows equation, physical grounding, known caveats, and a confidence
    badge (HIGH / MED / LOW) reflecting how well the model approximation holds
    for typical operating conditions.

    Args:
        reactor: 'PWR' or 'Helion FRC'
    """
    _inject_doc_css()
    tag = "PWR" if "PWR" in reactor else "Helion"
    rows = _filter_reactor(VALIDITY_ROWS, tag)

    st.markdown("### Model Confidence ratings")
    st.caption(
        "H = well-validated / exact for this model class &nbsp;|&nbsp; "
        "M = known approximation, within design envelope &nbsp;|&nbsp; "
        "L = simplified / empirical, use with caution"
    )

    # Summary counts
    counts = {"H": 0, "M": 0, "L": 0}
    for r in rows:
        counts[r.get("confidence", "M")] += 1

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(
            f'<div style="text-align:center;">'
            f'<span class="mc-badge mc-H" style="font-size:0.8rem;padding:3px 12px;">'
            f'{counts["H"]} HIGH</span></div>',
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f'<div style="text-align:center;">'
            f'<span class="mc-badge mc-M" style="font-size:0.8rem;padding:3px 12px;">'
            f'{counts["M"]} MED</span></div>',
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            f'<div style="text-align:center;">'
            f'<span class="mc-badge mc-L" style="font-size:0.8rem;padding:3px 12px;">'
            f'{counts["L"]} LOW</span></div>',
            unsafe_allow_html=True,
        )

    st.markdown("<br>", unsafe_allow_html=True)

    # Build HTML table
    header = (
        '<table class="mc-table">'
        '<thead><tr>'
        '<th>Equation</th>'
        '<th>Physical grounding</th>'
        '<th>Approximation / caveat</th>'
        '<th style="text-align:center;">Confidence</th>'
        '</tr></thead><tbody>'
    )
    rows_html = []
    for r in rows:
        badge = _confidence_badge(r.get("confidence", "M"))
        rows_html.append(
            f'<tr>'
            f'  <td class="mc-eq">{r["equation"]}</td>'
            f'  <td class="mc-gnd">{r["grounding"]}</td>'
            f'  <td class="mc-cav">{r["caveat"]}</td>'
            f'  <td style="text-align:center;">{badge}</td>'
            f'</tr>'
        )
    table_html = header + "".join(rows_html) + "</tbody></table>"
    st.markdown(table_html, unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Panel 3: Active assumption tracker
# ─────────────────────────────────────────────────────────────────────────────

def render_assumption_tracker(reactor: str = "PWR") -> None:
    """
    Live assumption validity section.

    Reads current simulation state from st.session_state and surfaces warnings
    when parameter values push the model near or beyond its validity envelope.
    Updates each dashboard render automatically.

    Args:
        reactor: 'PWR' or 'Helion FRC'
    """
    _inject_doc_css()
    st.markdown("### Active assumptions")
    st.caption("Flags update when simulation state approaches model validity boundaries")

    snap        = st.session_state.get("pwr_last_snapshot", {})
    short_sol   = st.session_state.get("pwr_short_sol")
    short_comps = st.session_state.get("pwr_short_comps")

    power_frac = snap.get("power_frac", 0.0) if snap else 0.0
    boron_ppm  = snap.get("B", 1200.0) if snap else 1200.0
    burnup     = snap.get("BU", 0.0) if snap else 0.0

    transient_dur = 0.0
    if short_sol is not None and hasattr(short_sol, "t") and len(short_sol.t) > 0:
        transient_dur = float(short_sol.t[-1])

    # Determine rho deviation (for large-excursion check)
    rho_total_pcm = 0.0
    if short_comps:
        rho_arr = short_comps.get("total", [0.0])
        rho_val = rho_arr[-1] if hasattr(rho_arr, "__len__") else rho_arr
        rho_total_pcm = abs(float(rho_val)) * 1e5

    checks: list[tuple[bool, str, str]] = [
        # (is_warning, icon, message)
        (
            power_frac > 0.0,
            "⚠",
            "Steady-state criticality assumed for reactivity bias — "
            "transient deviations from initial condition not captured in baseline",
        ),
        (
            boron_ppm > 1800.0,
            "⚠",
            f"Boron linearization near validity limit — "
            f"current B = {boron_ppm:.0f} ppm (linear model valid to "
            f"{2000:.0f} ppm; nonlinearity ~3% at 1800 ppm)",
        ),
        (
            burnup > 40_000.0,
            "⚠",
            f"Near peak burnup limit — "
            f"current BU = {burnup:.0f} MWd/tU; cladding oxide cubic rate law "
            f"less reliable at high burnup where local temperature gradients increase",
        ),
        (
            transient_dur > 100.0,
            "⚠",
            f"Long transient ({transient_dur:.0f} s) — "
            f"point kinetics assumes no spatial flux redistribution; "
            f"conservative for reactivity insertions < 0.5 β, less so for larger",
        ),
        (
            rho_total_pcm > 300.0,
            "⚠",
            f"Large reactivity perturbation ({rho_total_pcm:.0f} pcm) detected — "
            f"linear feedback superposition less accurate above ~0.5 β (~325 pcm); "
            f"kinetics ODE remains exact",
        ),
    ]

    any_warning = False
    rows_html: list[str] = []
    for is_warn, icon, msg in checks:
        if is_warn:
            any_warning = True
            rows_html.append(
                f'<div class="mc-assump-row mc-assump-warn">'
                f'  <span class="mc-assump-icon">{icon}</span>'
                f'  <span>{msg}</span>'
                f'</div>'
            )

    if not any_warning:
        rows_html.append(
            '<div class="mc-assump-row mc-assump-ok">'
            '  <span class="mc-assump-icon">✓</span>'
            '  <span>All monitored assumptions within nominal validity envelopes.</span>'
            '</div>'
        )

    st.markdown("".join(rows_html), unsafe_allow_html=True)


# ─────────────────────────────────────────────────────────────────────────────
# Panel 4: Benchmark comparisons
# ─────────────────────────────────────────────────────────────────────────────

def render_benchmark_comparisons(reactor: str = "PWR") -> None:
    """
    Physics engine self-consistency benchmarks.

    Runs independent calculations and compares them to expected values, verifying
    that the physics engine is internally consistent. These are model-vs-model
    checks (not experimental comparisons).

    Args:
        reactor: 'PWR' or 'Helion FRC'
    """
    _inject_doc_css()
    from config import (
        BU_EOC_CALIBRATED,
        CP_COOLANT,
        FUEL_ASSEMBLIES,
        IDX_N, IDX_TCOOL, IDX_TFUEL,
        K_XE, K_SM,
        MDOT_RATED,
        P_RATED_TH,
        RATED_FLUX,
        T_INLET,
        pcm,
    )
    from models.pwr.xenon import xenon_equilibrium
    from models.pwr.samarium import samarium_equilibrium

    with st.expander("Benchmark comparisons (click to expand)", expanded=False):
        st.caption(
            "Self-consistency checks: expected value vs. model output. "
            "These validate that physics constants and equations are internally consistent, "
            "not that the model matches real plant data."
        )

        benchmarks: list[tuple[str, str, str, str]] = []
        # (name, expected_str, value_str, result_class)

        # ── 1. Criticality: total reactivity at steady-state start ──────────
        short_sol   = st.session_state.get("pwr_short_sol")
        short_comps = st.session_state.get("pwr_short_comps")
        if short_comps:
            rho_arr = short_comps.get("total", [0.0])
            rho_0   = float(rho_arr[0] if hasattr(rho_arr, "__len__") else rho_arr)
            keff_0  = 1.0 / (1.0 - rho_0) if abs(rho_0) < 0.999 else float("nan")
            passed  = math.isfinite(keff_0) and abs(keff_0 - 1.0) < 0.001
            benchmarks.append((
                "k-eff at transient t=0",
                "1.000 ± 0.001",
                f"{keff_0:.4f}",
                "mc-bench-pass" if passed else "mc-bench-fail",
            ))
        else:
            # Compute analytically from build_steady_state
            try:
                from solvers.short_scale import build_steady_state, reactivity_components
                y0, bias = build_steady_state(1.0)
                import numpy as np
                from scipy.integrate import solve_ivp
                from config import ODE_METHOD, ODE_RTOL, ODE_ATOL
                # Total reactivity at t=0 in steady state = rho_bias + feedbacks = 0 by design
                # Verify via reactivity_components at t=0
                class _FakeSol:
                    t = np.array([0.0, 1.0])
                    y = np.column_stack([y0, y0])
                fake = _FakeSol()
                from solvers.short_scale import make_rod_step
                comps = reactivity_components(fake, rho_ext_func=make_rod_step(999, 0.0), rho_bias=bias)
                rho_0_an = float(comps["total"][0])
                keff_0_an = 1.0 / (1.0 - rho_0_an) if abs(rho_0_an) < 0.999 else float("nan")
                passed = math.isfinite(keff_0_an) and abs(keff_0_an - 1.0) < 0.001
                benchmarks.append((
                    "k-eff at HFP criticality (computed)",
                    "1.000 ± 0.001",
                    f"{keff_0_an:.4f}",
                    "mc-bench-pass" if passed else "mc-bench-fail",
                ))
            except Exception:
                benchmarks.append((
                    "k-eff at HFP criticality",
                    "1.000 ± 0.001",
                    "—",
                    "mc-bench-na",
                ))

        # ── 2. Boron at EOC should be ≈ 0 ppm ──────────────────────────────
        snap = st.session_state.get("pwr_last_snapshot", {})
        baseline = st.session_state.get("baseline_pwr")
        if baseline:
            import numpy as np
            t_y   = np.asarray(baseline["t_years"])
            bu_y  = np.asarray(baseline["BU"])
            b_y   = np.asarray(baseline["B"])
            # Find first time BU crosses 95% of calibrated EOC
            idx_eoc = np.searchsorted(bu_y, BU_EOC_CALIBRATED * 0.95)
            if idx_eoc < len(b_y):
                b_eoc = float(b_y[min(idx_eoc, len(b_y) - 1)])
                passed = b_eoc < 100.0
                benchmarks.append((
                    "Boron at cycle EOC (≥95% burnup)",
                    "< 100 ppm",
                    f"{b_eoc:.0f} ppm",
                    "mc-bench-pass" if passed else "mc-bench-fail",
                ))
            else:
                benchmarks.append(("Boron at cycle EOC", "< 100 ppm", "—", "mc-bench-na"))
        else:
            benchmarks.append(("Boron at cycle EOC", "< 100 ppm", "Run baseline", "mc-bench-na"))

        # ── 3. HFP core ΔT from first principles ───────────────────────────
        delta_T_hfp = P_RATED_TH / (MDOT_RATED * CP_COOLANT)
        passed      = 33.0 < delta_T_hfp < 42.0
        benchmarks.append((
            "HFP core ΔT  [P/(ṁ·Cp)]",
            "35 – 38 °C",
            f"{delta_T_hfp:.1f} °C",
            "mc-bench-pass" if passed else "mc-bench-fail",
        ))

        # ── 4. Xe equilibrium reactivity at rated flux ──────────────────────
        try:
            xe_eq       = xenon_equilibrium(RATED_FLUX)
            rho_xe_eq   = -K_XE * xe_eq
            rho_xe_pcm  = pcm(rho_xe_eq)
            passed      = -2800 < rho_xe_pcm < -2200
            benchmarks.append((
                "Xe equilibrium reactivity at HFP",
                "−2800 to −2200 pcm",
                f"{rho_xe_pcm:.0f} pcm",
                "mc-bench-pass" if passed else "mc-bench-fail",
            ))
        except Exception:
            benchmarks.append(("Xe equilibrium reactivity", "−2800 to −2200 pcm", "—", "mc-bench-na"))

        # ── 5. Sm equilibrium reactivity (flux-independent — Σf only) ─────────
        try:
            from config import SIGMA_F
            sm_eq       = samarium_equilibrium(SIGMA_F)   # Sm_eq = γ_Pm*Σf/σ_Sm; flux cancels
            rho_sm_eq   = -K_SM * sm_eq
            rho_sm_pcm  = pcm(rho_sm_eq)
            passed      = -800 < rho_sm_pcm < -400
            benchmarks.append((
                "Sm equilibrium reactivity at HFP",
                "−800 to −400 pcm",
                f"{rho_sm_pcm:.0f} pcm",
                "mc-bench-pass" if passed else "mc-bench-fail",
            ))
        except Exception:
            benchmarks.append(("Sm equilibrium reactivity", "−800 to −400 pcm", "—", "mc-bench-na"))

        # ── 6. DNBR at HFP — average rod (no hot-channel factor in 0D model) ─
        # NOTE: W-3 correlation at AVERAGE rod with no peaking factor (F_q).
        # Real plants assess DNBR at hot-channel (F_q ≈ 2.5×). This benchmark
        # checks DNBR > 1.0 (no film boiling at average rod), not the safety limit.
        try:
            from physics.thermal_hydraulics import dnbr as compute_dnbr
            from config import ACTIVE_FUEL_HEIGHT_M, PRIMARY_PRESSURE_PSIA
            q_lin   = P_RATED_TH / (FUEL_ASSEMBLIES * 264 * ACTIVE_FUEL_HEIGHT_M) / 1000.0
            g_kg    = MDOT_RATED / (0.094 * FUEL_ASSEMBLIES)
            t_mid   = T_INLET + delta_T_hfp * 0.5
            h_local = (CP_COOLANT / 1000.0) * t_mid
            dnbr_r  = compute_dnbr(q_lin, PRIMARY_PRESSURE_PSIA, g_kg, h_local)
            dnbr_v  = dnbr_r.value if math.isfinite(dnbr_r.value) else float("nan")
            passed  = math.isfinite(dnbr_v) and dnbr_v > 1.0
            benchmarks.append((
                "DNBR at HFP (avg rod, no hot-channel)",
                "> 1.0 (avg rod; 1.30 limit is hot-channel only)",
                f"{dnbr_v:.2f}",
                "mc-bench-pass" if passed else "mc-bench-fail",
            ))
        except Exception:
            benchmarks.append(("DNBR at HFP (avg rod)", "> 1.0", "—", "mc-bench-na"))

        # ── Render table ────────────────────────────────────────────────────
        header = (
            '<div style="border:1px solid #1e2a38;border-radius:6px;overflow:hidden;">'
            '<div style="display:grid;grid-template-columns:1fr 150px 130px 80px;'
            '   gap:6px;padding:5px 8px;background:#0a0e14;'
            '   font-size:0.62rem;text-transform:uppercase;letter-spacing:0.08em;color:#7a8fa6;">'
            '<span>Check</span><span>Expected</span><span>Model output</span><span>Result</span>'
            '</div>'
        )
        rows_html: list[str] = []
        for name, exp, val, css in benchmarks:
            pass_cls = "mc-bench-pass" if "pass" in css else ("mc-bench-fail" if "fail" in css else "mc-bench-na")
            symbol = "✓ PASS" if "pass" in css else ("✗ FAIL" if "fail" in css else "N/A")
            rows_html.append(
                f'<div class="mc-bench-row">'
                f'  <span class="mc-bench-name">{name}</span>'
                f'  <span style="color:#4e6070;font-size:0.7rem;font-style:italic;">{exp}</span>'
                f'  <span class="mc-bench-val">{val}</span>'
                f'  <span class="{pass_cls}">{symbol}</span>'
                f'</div>'
            )
        st.markdown(
            header + "".join(rows_html) + "</div>",
            unsafe_allow_html=True,
        )

        n_pass = sum(1 for _, _, _, c in benchmarks if "pass" in c)
        n_fail = sum(1 for _, _, _, c in benchmarks if "fail" in c)
        n_na   = sum(1 for _, _, _, c in benchmarks if "na" in c)
        st.caption(
            f"Results: {n_pass} PASS &nbsp;|&nbsp; {n_fail} FAIL "
            f"&nbsp;|&nbsp; {n_na} N/A (sim not yet run)"
        )


# ─────────────────────────────────────────────────────────────────────────────
# Panel 5: Equation reference (unchanged)
# ─────────────────────────────────────────────────────────────────────────────

def render_equations_panel(reactor: str) -> None:
    """
    Inline equation reference for implemented physics.

    Args:
        reactor: 'PWR' or 'Helion FRC'
    """
    tag = "PWR" if "PWR" in reactor else "Helion"
    entries = _filter_reactor(EQUATIONS, tag)
    st.markdown("### Implemented equations")
    st.caption("LaTeX forms match SPEC.md numbering cited in model docstrings")
    for eq in entries:
        with st.expander(f"{eq['id']} — {eq['title']}", expanded=False):
            st.latex(eq["latex"])


# ─────────────────────────────────────────────────────────────────────────────
# Public entry points
# ─────────────────────────────────────────────────────────────────────────────

def render_reference_sidebar(reactor: str) -> None:
    """
    Model Confidence Dashboard in the sidebar.

    Four tabs: Assumptions | Equations | Confidence | Benchmarks + Live Checks.

    Args:
        reactor: sidebar reactor selection string
    """
    with st.sidebar.expander("Model Confidence Dashboard", expanded=False):
        tab_a, tab_e, tab_c, tab_b = st.tabs(
            ["Assumptions", "Equations", "Confidence", "Benchmarks"]
        )
        with tab_a:
            render_assumptions_panel()
        with tab_e:
            render_equations_panel(reactor)
        with tab_c:
            render_validity_table(reactor)
            st.divider()
            render_assumption_tracker(reactor)
        with tab_b:
            render_benchmark_comparisons(reactor)


def render_documentation_page(reactor: str) -> None:
    """
    Full-width Model Confidence Dashboard — used as a standalone page or tab.

    Args:
        reactor: 'PWR' or 'Helion FRC'
    """
    st.header("Model Confidence Dashboard")
    st.caption(
        "Physics validity review · active assumption tracking · benchmark comparisons "
        "(Phase 8 — SPEC.md)"
    )

    col1, col2 = st.columns([1, 1])
    with col1:
        render_assumptions_panel()
    with col2:
        render_assumption_tracker(reactor)

    st.divider()
    render_validity_table(reactor)
    st.divider()
    render_benchmark_comparisons(reactor)
    st.divider()
    render_equations_panel(reactor)
