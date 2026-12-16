# ui/info_blurbs.py — Plain-language help text for UI sections, KPIs, and charts.
# Import BLURBS["key"] into help=, st.caption(), or section headers.

from __future__ import annotations

BLURBS: dict[str, str] = {
    # ── App / sidebar ───────────────────────────────────────────────────────
    "reactor_select": "Choose reactor type. PWR is a generic pressurized water reactor; Helion is a pulsed D–He³ fusion FRC. Compare all puts the four side by side at their default settings.",

    # ── Cross-reactor comparison ─────────────────────────────────────────────
    "cmp_intro": (
        "All four reactors at the settings each one opens on — the same numbers you get by "
        "visiting each page and touching nothing. This page ignores the sliders on purpose, "
        "so the comparison stays fixed while you read it."
    ),
    "cmp_design_table": (
        "The headline numbers, one column per reactor. Only quantities that mean the same "
        "thing in all four appear here — energy gain is the exception and names its own "
        "metric per column, because k_eff and Q are not the same measurement."
    ),
    "cmp_design_table_note": (
        "Energy gain is the one row that is NOT comparable across columns, and it names its "
        "own metric per reactor for that reason: k_eff = 1 means a fission chain reaction "
        "sustains itself and is a statement about criticality, while Q is fusion power "
        "divided by heating power and has to reach roughly 10 before a power plant makes "
        "sense. A reactor with k_eff = 1 is not 'ten times worse' than one with Q = 10."
    ),
    "cmp_cascade_table": (
        "The same four reactors read downward instead of across: every row is derived from "
        "the row above it, so a column shows exactly where that plant loses its power."
    ),
    "cmp_cascade_table_note": (
        "Row ④ is where the fusion machines separate from the fission ones. A water or salt "
        "reactor's house load is already inside its cycle efficiency, so gross and net are "
        "the same number in these columns; the fusion machines have to buy their heating "
        "power explicitly, and it is charged here."
    ),
    "cmp_charts": (
        "Four views of the same four reactors. Colour identifies the reactor and never "
        "changes between charts."
    ),
    "cmp_delivered_chart": (
        "Net power to the grid as a share of the power the plant starts with. A fraction, "
        "so a 3400 MW PWR and a 5 MW pulsed machine sit on one axis honestly. Left of zero "
        "means the machine consumes more than it returns."
    ),
    "cmp_scale_chart": (
        "Absolute size, on a log axis because these four span three orders of magnitude — "
        "an 8 MW research reactor next to a 3400 MW power station. Hatched bars are the "
        "electric side."
    ),
    "cmp_efficiency_chart": (
        "The two numbers that carry no units and so compare cleanly: what fraction of "
        "primary power becomes electricity, and what fraction of the year the plant runs. "
        "The tokamak's low uptime is the pulsed duty cycle, not a fault."
    ),
    "cmp_temperature_chart": (
        "Log scale, five orders of magnitude. This single chart is why fission is a "
        "materials-and-plumbing problem and fusion is a confinement problem."
    ),
    "cmp_provenance": (
        "Which of the electricity figures above describe a real machine and which are "
        "assumptions laid on top of one. Read this before quoting any number from this page."
    ),
    # ── Tokamak (magnetic-confinement fusion) ────────────────────────────────
    "tok_machine": (
        "Which machine to twin. ITER is the large experimental device (lower field, "
        "huge volume). SPARC is compact and high-field — same physics, different size. "
        "Compare both runs them side-by-side at the same slider settings."
    ),
    "tok_eta_electric": (
        "Power-cycle efficiency for turning heat into electricity."
    ),
    "tok_paux": (
        "External heating you put into the plasma (beams or radio waves). More heating "
        "raises temperature and fusion power, but also counts against the gain Q — "
        "fusion power divided by this heating."
    ),
    "tok_fg": (
        "How densely packed the fuel is, as a fraction of the disruption ceiling. "
        "Higher density means more fusion, but crossing 100% risks the plasma "
        "collapsing. Stay below the limit."
    ),
    "tok_h98": (
        "How well the plasma holds its heat compared with a standard good discharge. "
        "1.0 is normal H-mode performance; above 1 means better-than-expected "
        "confinement, below 1 means leakier."
    ),
    "tok_zeff": (
        "How contaminated the plasma is. Pure fuel is 1.0; anything higher means "
        "impurities that dilute the fuel and bleed energy away as X-rays. Cleaner "
        "plasmas fuse better."
    ),
    "tok_ip": (
        "Current driven through the plasma. More current holds heat better and raises "
        "the density you can run at — but push it too far and the magnetic field "
        "lines can tear, which is a disruption risk."
    ),
    "tok_b0": (
        "Strength of the main magnetic field. Stronger field gives more headroom "
        "against pressure-driven disruptions and is SPARC's whole strategy. It helps "
        "confinement a little, but the big win is stability room."
    ),
    "tok_kpi_strip": (
        "Where this operating point sits right now: fusion power, gain, and how "
        "close you are to the disruption limits."
    ),
    "tok_popcon_section": (
        "A map of density versus temperature showing where the machine can run and "
        "what fusion gain you get. The star is your current point."
    ),
    "tok_popcon_chart": (
        "Contour map of fusion gain over density and temperature. The star is the "
        "operating point you set with the sliders; the dashed line is the density "
        "ceiling you must not cross."
    ),
    "tok_power_balance_chart": (
        "Heating into the plasma versus heat leaking out, plotted against "
        "temperature. Where the two curves cross is the burn the plasma settles to."
    ),
    "tok_self_limiting_section": (
        "Step up the heating and watch the plasma climb — then settle. Hotter "
        "plasmas leak heat faster, so the rise stops on its own. That is the "
        "tokamak's built-in brake."
    ),
    "tok_transient_chart": (
        "Temperature and fusion power after the heating step. Watch both rise, "
        "then level off as the leak catches up with the heating."
    ),
    "tok_limits_chart": (
        "How close each hard limit is to being breached. Bars near 1.0 mean you "
        "are at the edge of a disruption; stay well below that."
    ),
    # Tokamak KPI hover tips
    "tok_kpi_q": (
        "Fusion power divided by the heating you put in. Above 1 means more fusion "
        "than heating — but near ignition a huge Q often just means the heating "
        "slider is tiny, not that the machine suddenly got better."
    ),
    "tok_kpi_pfus": (
        "How much heat the D–T reactions are making right now. Compared against "
        "this machine's published design target."
    ),
    "tok_kpi_temp": (
        "Average temperature of the plasma. Fusion needs tens of millions of "
        "degrees — the unit here is keV (1 keV ≈ 11.6 million °C)."
    ),
    "tok_kpi_tau": (
        "How long heat stays trapped before leaking out. Longer confinement is "
        "the single biggest lever for a burning plasma."
    ),
    "tok_kpi_triple": (
        "The classic fusion figure of merit: density × temperature × how long "
        "heat stays in. Ignition needs roughly 3 on this scale; below that the "
        "burn still needs external heating."
    ),
    "tok_kpi_ignition": (
        "Whether the plasma's own fusion heating covers its heat losses. Below 1 "
        "you still need beams or RF — that is the design intent for ITER and SPARC."
    ),
    "tok_kpi_greenwald": (
        "How close the fuel density is to the disruption ceiling. Cross 1.0 and "
        "a real tokamak risks collapsing the plasma."
    ),
    "tok_kpi_troyon": (
        "How close the plasma pressure is to what the magnetic field can hold. "
        "Cross 1.0 and the plasma can kink or disrupt."
    ),
    "tok_kpi_q95": (
        "How twisted the magnetic field lines are at the edge. Below about 2 they "
        "can tear — keep this comfortably above the floor."
    ),
    "tok_kpi_electric": (
        "Hypothetical net electricity using your power-cycle efficiency. Neither "
        "ITER nor SPARC is a power plant — this is a what-if number."
    ),
    # Helion exhibit section hover tips
    "helion_section_energy_balance": (
        "Power flows at burn peak — fusion heating vs radiative, transport, and equipartition losses."
    ),
    "helion_section_plasma_state": (
        "Key plasma conditions when fusion power is highest."
    ),
    "helion_section_reaction": (
        "Fusion products and energy released over one pulse."
    ),
    "helion_section_stability": (
        "Shape and stability indicators for the FRC at burn peak."
    ),
    "helion_kpi_t_i": (
        "Average ion temperature when fusion power peaks. Hotter ions drive more D–He³ reactions."
    ),
    "helion_kpi_t_e": (
        "Electron temperature at peak fusion power. Sets bremsstrahlung losses and heat exchange with ions."
    ),
    "helion_kpi_ti_te": (
        "How much hotter ions are than electrons. Computed live from the pulse integration."
    ),
    "helion_kpi_n_e": (
        "Total electron density from charge balance. Must match all ion species in the plasma."
    ),
    "helion_kpi_beta": (
        "Average plasma beta — fraction of pressure carried by particles vs. the magnetic field."
    ),
    "helion_kpi_x_s": (
        "Separatrix radius divided by wall radius. Shrinks as compression squeezes the FRC."
    ),
    "helion_kpi_rho_i": (
        "Typical deuteron orbit size in the field. Compared to device size to judge confinement quality."
    ),
    "helion_kpi_tau_e": (
        "How long plasma energy is retained before transport losses. Longer confinement enables more burn."
    ),
    "helion_kpi_p_fus": (
        "Local fusion heating power density at burn peak."
    ),
    "helion_kpi_p_brem": (
        "X-ray bremsstrahlung power radiated by electrons — a major cooling channel at high density."
    ),
    "helion_kpi_p_trans": (
        "Energy lost through particle and heat transport from ions and electrons."
    ),
    "helion_kpi_p_ei": (
        "Heat flowing between ions and electrons as they try to equilibrate temperatures."
    ),
    "helion_kpi_lawson": (
        "Lawson triple product: density × ion temperature × confinement time. "
        "Higher values move toward ignition-relevant conditions."
    ),
    "helion_kpi_q_sci": (
        "Scientific gain: fusion energy produced divided by energy invested to heat the plasma."
    ),
    "helion_kpi_q_eng_detail": (
        "Engineering gain: recovered electrical energy divided by capacitor input per pulse."
    ),
    "helion_density_anchor": (
        "Calibrated anchor: this absolute density scale uses the Step 10 profile-density "
        "factor (profile_density = 4.817) matched to the Trenta/Polaris anchors. "
        "Temperatures and confinement are derived from the [H-n] equations; the absolute "
        "density magnitude is anchored to calibration, not derived from first principles."
    ),
    "helion_kpi_neutron_rate": (
        "Average neutrons produced per second over the pulse (D–D and D–He³ branches)."
    ),
    "helion_kpi_neutrons_pulse": (
        "Total neutrons emitted in one complete pulse."
    ),
    "helion_kpi_tritium_pulse": (
        "Tritium atoms produced in one pulse — feeds the tritium-to-helium-3 breeding cycle."
    ),
    "helion_kpi_he3_rate": (
        "Helium-3 atoms produced per second from the D–D neutron branch at burn peak."
    ),
    "helion_kpi_s_star": (
        "FRC stability margin — higher values indicate more headroom against confinement-mode limits."
    ),
    "helion_kpi_elongation": (
        "Plasma shape: FRC length divided by diameter. Affects stability limits."
    ),
    "helion_kpi_e_fus": (
        "Total fusion energy released over the full pulse (time-integrated)."
    ),
    "helion_kpi_t_i_peak": (
        "Ion temperature at the exact moment fusion power reaches its maximum."
    ),
    "helion_ti_te_caveat": (
        "Classical 0D predicts T_i/T_e relaxes toward equipartition at burn density "
        "(~1e23 m⁻³, τ_eq ~ µs). Sustaining the load-bearing 8–10:1 ratio requires a "
        "mechanism outside this model's scope (continuous ion heating, sub-τ_eq burn, or "
        "anomalous electron transport). This reproduces the Lackner (2026) critique and "
        "is a limitation of the 0D framework, not a claim about device viability."
    ),
    # --- Lackner exhibit (Phase E) — user-facing copy, no internal R7/Mode-C leakage ---
    "helion_intro": (
        "This exhibit asks one question of the **public numbers**: can they close the "
        "per-pulse energy balance? The twin runs a faithful reduced-order (0D) Helion-style "
        "FRC pulse and — run honestly — independently reproduces the published "
        "**Lackner (2026) critique**: in this closure fusion power comes out **many orders "
        "of magnitude too small** to matter to the wall-plug ledger. Helion-favorable "
        "assumptions are then dialed as bounded *what-ifs* on the **same** engine. "
        "**Nothing here proves or disproves net power on a real device.**"
    ),
    "helion_beat_critique": (
        "Helion's gain case (Kirtley & Milroy 2023) rests on a large ion/electron "
        "temperature ratio, **T_i/T_e ≈ 10**, seeded at merge and *preserved* through "
        "compression — hot ions drive fusion while cold electrons keep bremsstrahlung "
        "suppressed. **Lackner (2026)** accepts the model's structure but argues the ratio "
        "cannot survive at reactor conditions: at compressed burn density (~10²³ m⁻³) "
        "classical ion→electron transfer exceeds fusion power by **more than 10× at "
        "T_i = 100 keV and more than 100× at 40 keV**, so the ratio collapses toward ~2.7 "
        "and the gain case weakens. The plots reproduce this from the twin's own engine."
    ),
    "helion_beat_why_0d": (
        "**What public data cannot settle.** Sustaining T_i/T_e against equipartition "
        "requires kinetic and profile effects a 0D volume-average does not contain; "
        "published confinement claims sit well above the Trenta-class τ_E this model "
        "carries; and the high ratio here is an **assumption dial, not a model output**. "
        "Measurements that would settle the argument: a burn-window T_i/T_e time series "
        "at compressed density, a calibrated round-trip η_circuit on the vacuum/coil "
        "leg, and an end-to-end per-pulse wall-plug ledger. **Neither the Faithful floor "
        "nor the Helion-favorable column is a verdict on the device.**"
    ),
    "power_pct": (
        "Reactor thermal power as % of rated. Higher power raises temperatures, "
        "flux, and electrical output."
    ),
    "rod_insertion": (
        "How far control rods are inserted. More insertion removes reactivity "
        "(shown as negative pcm on the S-curve)."
    ),
    "boron_ppm": (
        "Dissolved boron in coolant — a chemical absorber. More boron makes the core less reactive."
    ),
    "coolant_flow_pct": (
        "Primary coolant flow as % of rated. Lower flow warms the outlet and can lower DNBR."
    ),
    "reset_default_sliders": (
        "Put every slider in this section back to its starting value — a stable reactor "
        "at the most power that operating point can hold. Leaves your reactor "
        "variant and scenario selection alone."
    ),


    # ── PWR Transient view — KPI strip ───────────────────────────────────────────
    "k_effective": (
        "Effective multiplication factor at the commanded power setpoint. About 1.000 means "
        "critical at that power; below 1 is subcritical; above 1 is supercritical."
    ),
    "net_reactivity": (
        "Net reactivity in pcm at the commanded power setpoint. Positive means supercritical "
        "at that power; negative means subcritical. The ledger bars sum to this value."
    ),
    "electrical_power": (
        "Electrical output at the critical power for current boron and rod settings "
        "(where k = 1), capped at the Power (%) command. Lowering boron raises critical "
        "power and MWe until the command limit is exceeded — then the card warns "
        "supercritical. Raising boron lowers critical power."
    ),
    "dnbr": (
        "Departure from Nucleate Boiling Ratio at the critical-power thermal state (k = 1). "
        "Tracks boron alongside k-eff: lower boron raises critical power and tightens margin. "
        "Status uses the 1.30 SAFDL acceptance limit; physical DNB is below 1.0."
    ),
    "primary_pressure": (
        "Pressurizer pressure — passive / display-only readout. Anchored at 15.51 MPa at "
        "rated coolant temperature and follows the coolant average softly. Not a "
        "thermal-hydraulics solve."
    ),
    "xenon_worth": (
        "Xe-135 reactivity taken from the ODE reactivity ledger (Eq I.1.5c). More negative "
        "means more poison absorbing neutrons."
    ),
    "kpi_strip": (
        "Operating snapshot from the ODE twin: value, governing limit, and status chip "
        "on every tile (Phase 5 KPI grammar)."
    ),


    # ── PWR Transient view — temperatures & reactivity chart ─────────────────────
    "t_fuel_centerline": (
        "APPROXIMATION — hottest point from a radial-profile extension of the "
        "pellet-average ODE node (Eq I.1.4a). Design limit ≈ 1800 °C."
    ),
    "t_fuel_average": (
        "Average fuel temperature used in the thermal model. UO₂ melt is about 2840 °C."
    ),
    "t_coolant_outlet": (
        "Coolant temperature leaving the core. Rises with power and falls with more flow."
    ),
    "reactivity_chart": (
        "Where reactivity comes from: temperature feedback, boron, rods, poisons, and fuel excess. "
        "Bars should sum to the net reactivity KPI."
    ),

    # ── PWR Transient view — coefficients ────────────────────────────────────────
    "alpha_doppler": (
        "How much reactivity changes per °C of fuel temperature. Negative = stabilizing."
    ),
    "mtc": (
        "Moderator temperature coefficient — reactivity change per °C of coolant. "
        "Negative = stabilizing."
    ),
    "rod_diff_worth": (
        "Average reactivity removed per 1% of additional rod insertion at this position."
    ),
    "coefficients_section": (
        "Live feedback numbers at the current operating point."
    ),

    # ── PWR Transient view — run & charts ────────────────────────────────────────
    "axial_flux": (
        "Neutron flux shape from bottom to top of the core. Horizontal axis is relative "
        "flux; vertical axis is axial position (Bot → Top). Partial rod insertion "
        "suppresses flux above the rod tip (amber zone). AO is the top-minus-bottom "
        "power tilt — positive means more power in the upper half. Illustrative 1D "
        "model, not a full 3D neutronics calculation. "
        "AO = +0.000 in rod-ejection scenarios: this is a fixed-shape point-kinetics "
        "approximation (no spatial modes). Real rod ejection drives local axial and "
        "radial/azimuthal flux peaking near the ejected rod that this view does not resolve."
    ),
    "rod_worth_curve": (
        "Total control-rod reactivity vs insertion depth. Worth ramps fastest near "
        "mid-stroke and reaches full bank worth when fully inserted. The green marker "
        "shows your current rod slider position."
    ),
    "chart_power_normalized": (
        "Relative reactor power during the 300 s kinetics run (1.0 = power at the start). "
        "Rises when net reactivity is positive and falls when negative."
    ),
    "chart_rho_pcm": (
        "Net core reactivity in pcm — the sum of rod, boron, temperature, and poison "
        "feedback. Near zero means critical; positive is supercritical, negative is subcritical."
    ),
    "chart_delta_t": (
        "Fuel temperature change from its starting value (left axis) and absolute coolant "
        "temperature (right axis). The dashed line marks coolant saturation at primary pressure."
    ),
    "chart_rho_xe": (
        "Reactivity held by xenon-135 poison. More negative means more Xe absorbing neutrons. "
        "Builds after power drops and is the main reason a reactor can stay subcritical "
        "for hours after a shutdown."
    ),
    "transient_timeseries": (
        "Four linked panels from the 300 s ODE run — same time axis, read top to bottom."
    ),
    "transient_timeseries_empty": (
        "Time-series charts appear once the 300 s kinetics solve finishes. "
        "Move a slider (power, rods, boron, or flow) if nothing is shown yet."
    ),
    "scenario_expected": (
        "Qualitative outcome the scenario is designed to demonstrate — compare against the charts."
    ),


    # ── PWR safety scenarios ──
    "safety_scenarios": (
        "One-click transients from hot full-power initial conditions — loads a pre-computed ODE run."
    ),

    # ── MSR — app & sidebar ─────────────────────────────────────────────────
    "msr_fuel_cycle": (
        "Enriched uranium is the MSRE-anchored default. The thorium option swaps in the "
        "uranium-233 delayed-neutron data (about 40 % as many delayed neutrons) — kinetics only; "
        "no breeding chain is modelled. Compare both (Transient only) overlays both curves."
    ),
    "msr_eta_thermal": (
        "Hypothetical commercial power-cycle efficiency — the MSRE had no turbine. "
        "Your assumption, not an MSRE-measured value."
    ),
    "pwr_eta_thermal": (
        "Hypothetical Rankine-cycle efficiency for net electric output — "
        "η_thermal × P_thermal. User assumption; not a live steam-plant model."
    ),
    "msr_power_pct": "Reactor thermal power as a percent of rated MSRE-scale output.",
    "msr_flow_pct": (
        "Salt pump / circulation rate. Lower flow brings more delayed neutrons back into "
        "the core; stopping the pump recovers the full no-flow delayed-neutron strength."
    ),
    "msr_control_pcm": (
        "External control-rod reactivity inserted at 5 seconds (pcm). Zero by default — "
        "the reactor sits undisturbed at rated power. Move it off zero and watch the prompt "
        "fuel-salt feedback stop the power excursion on its own."
    ),
    "msr_offgas": (
        "Helium sparging removes dissolved xenon from the salt. Turn off to see PWR-like "
        "xenon poison return."
    ),

    # ── MSR — transient dashboard ───────────────────────────────────────────
    "msr_transient_kpi_strip": (
        "Operating-point snapshot from your sidebar sliders and the short-scale MSR model."
    ),
    "msr_circulating_fuel_section": (
        "The defining MSR control effect: circulating fuel carries delayed-neutron "
        "precursors out of the core to decay in the external loop."
    ),
    "msr_beta_flow_chart": (
        "How many delayed neutrons stay useful in the core as salt flow changes. Faster "
        "flow carries more precursors out of the core; at zero flow (pump off) there is "
        "no circulation loss."
    ),
    "msr_precursor_chart": (
        "Delayed-neutron inventory split between the core (useful for control) and the "
        "external loop (lost) after the control-rod step."
    ),
    "msr_self_limiting_section": (
        "Control-rod step at 5 seconds. Prompt fuel-salt temperature feedback arrests the "
        "excursion — inherent MSR self-regulation with no further operator action."
    ),
    "msr_self_limiting_section_steady": (
        "No control-rod step — the reactor holds rated power on its own. Move the "
        "Control-rod step slider off zero to see the fuel salt's prompt temperature "
        "feedback arrest the excursion with no operator action."
    ),
    "msr_power_chart": (
        "Reactor power response to the control-rod step, shown as a fraction of rated thermal power."
    ),
    "msr_power_chart_steady": (
        "No control-rod reactivity inserted — power holds at the steady operating point."
    ),
    "msr_temperature_chart": (
        "Fuel salt, graphite, and heat-exchanger salt temperatures during the transient."
    ),
    "msr_reactivity_chart": (
        "Reactivity pieces in pcm — control rod, fuel salt, graphite, xenon, and the net "
        "total. Because circulating fuel carries precursors into the loop, the core needs "
        "a small built-in positive offset (~200 pcm) to stay critical, so the net line "
        "sits a little above zero at steady flowing operation. A pump trip removes that "
        "offset and inserts it as positive reactivity."
    ),










}

HOW_TO_USE_STEPS: list[str] = [
    "**Pick a reactor.** From the homepage, open the **PWR**, **Molten Salt**, **Tokamak**, or "
    "**FRC** twin. Switch anytime from the top of the sidebar, or open **Compare** for all four.",
    "**Set the operating point.** Sidebar sliders drive every readout and chart. PWR: rods and "
    "boron. MSR: salt flow, rod step, off-gas. Tokamak: heating, density, H98, Z_eff. Helion: "
    "rebuttal levers (η_recover, T_i/T_e) plus circuit recovery (η_circuit).",
    "**Read the live twin.** KPIs and plots update as you move inputs. PWR safety scenarios run "
    "as labelled transient overlays without rewriting your sliders. MSR **Demonstrate "
    "self-regulation** applies a +100 pcm step you can watch settle.",
    "**Compare designs.** MSR can overlay uranium vs thorium; tokamak can overlay ITER vs SPARC.",
    "**Hover the ? icons** on readouts, sliders, and chart titles for plain-language notes.",
]


def blurb(key: str) -> str:
    """Return help text for a UI key, or empty string if missing."""
    return BLURBS.get(key, "")


# Shared hover-? style — same pattern as KPI cards (native title=/help is unreliable).
_CHART_INFO_CSS = """
<style>
.nt-chart-title-row {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.2rem;
    margin: 0.15rem 0 0.55rem 0;
}
.nt-chart-title-heading {
    display: flex;
    align-items: baseline;
    gap: 0.35rem;
    flex-wrap: wrap;
    width: 100%;
}
.nt-chart-title-text {
    font-size: 1.05rem;
    font-weight: 700;
    color: #e8eef5;
    line-height: 1.3;
}
.nt-chart-title-sub {
    display: block;
    width: 100%;
    font-size: 0.85rem;
    font-weight: 500;
    color: #7a8fa6;
    margin: 0;
    line-height: 1.45;
    white-space: normal;
    overflow-wrap: break-word;
    word-break: normal;
    hyphens: none;
}
.nt-info-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 1px solid #3a5068;
    color: #7a8fa6;
    font-size: 0.55rem;
    font-weight: 700;
    line-height: 1;
    flex-shrink: 0;
    cursor: help;
    position: relative;
    top: -1px;
}
.nt-chart-title-row:has(.nt-info-btn:hover),
.nt-chart-title-row:has(.nt-info-btn:focus-visible) {
    position: relative;
    z-index: 80;
}
.nt-info-btn:focus-visible .nt-hover-tip,
.nt-info-btn:hover .nt-hover-tip {
    visibility: visible;
    opacity: 1;
}
.nt-hover-tip {
    visibility: hidden;
    opacity: 0;
    position: absolute;
    /* Open below + to the right of "?" — stays in the main pane, clear of the sidebar */
    top: calc(100% + 6px);
    left: 0;
    bottom: auto;
    right: auto;
    width: 260px;
    max-width: min(260px, calc(100vw - 2rem));
    padding: 0.5rem 0.6rem;
    background: #141c28;
    border: 1px solid #3a5068;
    border-radius: 6px;
    font-size: 0.72rem;
    font-weight: 400;
    color: #c5d4e3;
    line-height: 1.4;
    white-space: normal;
    text-transform: none;
    letter-spacing: normal;
    z-index: 10050;
    box-shadow: 0 6px 18px rgba(0,0,0,0.55);
    pointer-events: none;
    transition: opacity 0.12s ease;
}
/* Dismiss tip when the pointer leaves the "?" — never leave a sticky overlay. */
.nt-info-btn:not(:hover):not(:focus-visible) .nt-hover-tip {
    visibility: hidden !important;
    opacity: 0 !important;
}
</style>
"""

_chart_info_css_injected = False


def _inject_chart_info_css() -> None:
    global _chart_info_css_injected
    import streamlit as st
    # Re-inject each rerun — Streamlit does not retain prior <style> blocks reliably.
    st.markdown(_CHART_INFO_CSS, unsafe_allow_html=True)
    _chart_info_css_injected = True


def render_chart_title(title: str, blurb_key: str, *, subtitle: str = "") -> None:
    """
    Chart section title with a KPI-style hover ``?`` info blurb.

    Args:
        title: Bold heading shown above the chart.
        blurb_key: Key into BLURBS for the hover tooltip text.
        subtitle: Optional inline suffix (e.g. AO value) after the title.
    """
    import html
    import streamlit as st

    _inject_chart_info_css()
    tip = html.escape(blurb(blurb_key) or title)
    sub_html = (
        f'<div class="nt-chart-title-sub">{html.escape(subtitle)}</div>'
        if subtitle
        else ""
    )
    info_btn = (
        f'<span class="nt-info-btn" tabindex="0" aria-label="Info">'
        f'?<span class="nt-hover-tip">{tip}</span></span>'
    )
    st.markdown(
        f'<div class="nt-chart-title-row">'
        f'<div class="nt-chart-title-heading">'
        f'<span class="nt-chart-title-text">{html.escape(title)}</span>'
        f'{info_btn}</div>'
        f'{sub_html}</div>',
        unsafe_allow_html=True,
    )
