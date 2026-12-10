# ui/info_blurbs.py — Plain-language help text for UI sections, KPIs, and charts.
# Import BLURBS["key"] into help=, st.caption(), or section headers.

from __future__ import annotations

BLURBS: dict[str, str] = {
    # ── App / sidebar ───────────────────────────────────────────────────────
    "sidebar_title": "Nuclear Digital Twin Platform",
    "how_to_use_intro": (
        "Set an operating point with the sliders, then explore results in the main panel."
    ),
    "app_title": (
        "Digital twin of a generic PWR. Use sliders to set an operating point, "
        "then explore short transients or long plant life."
    ),
    "app_title_helion": (
        "Digital twin of a pulsed D–He³ FRC. Set pulse inputs or scrub core age "
        "along a precomputed 1-year baseline."
    ),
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
    "tok_view_lifetime": (
        "Plant-life view: neutron damage to the wall and magnets, and whether the "
        "blanket makes enough tritium to keep itself fueled."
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
    "tok_plant_year": (
        "How far into the plant's life you are looking. Moves the damage, tritium, "
        "and magnet KPIs along the multi-decade baseline."
    ),
    "tok_tbr": (
        "How much tritium the blanket breeds for every tritium the plasma burns. "
        "You need a little more than 1.0 (about 1.05) so the plant can top up "
        "losses and stay self-fueled."
    ),
    "tok_cf": (
        "Share of the year the plant actually delivers rated power. On the tokamak "
        "this is a DERIVED result, not a knob: capacity factor = availability × the "
        "flat-top duty [T-16], the same way the PWR and MSR tabs derive it."
    ),
    "tok_lt_kpi_capacity_factor": (
        "Energy actually delivered ÷ (rated power × time). It is derived, not set: "
        "capacity factor = availability × flat-top duty × load factor [T-16], where "
        "the load factor is the chosen flat-top's fusion power over the machine's "
        "rated design. So it moves when you change the discharge (density, heating, "
        "confinement) and with plant year (replacement outages) — but it cannot exceed "
        "the duty ceiling. The shortfall is the pulsed duty cycle plus any below-rated "
        "flat-top, not lost availability."
    ),
    "tok_availability_chart": (
        "Two different questions. Availability is what the plant COULD run "
        "(100% minus first-wall replacement outages). Capacity is what it DID run = "
        "availability × flat-top duty × load factor (fusion power vs rated design). "
        "The gap is the pulsed duty cycle plus any below-rated flat-top, intrinsic to "
        "a tokamak — the same reading as the MSR chart."
    ),
    "tok_kpi_strip": (
        "Where this operating point sits right now: fusion power, gain, and how "
        "close you are to the disruption limits."
    ),
    "tok_lifetime_kpi_strip": (
        "Tokamak lifetime snapshot at the selected year: fusion power, plant energy "
        "gain, capacity factor, wall neutron load, first-wall damage, and tritium breeding."
    ),
    "tok_lifetime_summary": (
        "The projected life story in one row: electricity delivered so far, years "
        "left in the design horizon, tritium burned, and CO₂ avoided."
    ),
    "tok_chart_mode": (
        "Three ways to read the plant's life: what the neutrons destroy, whether the "
        "fuel cycle closes, and what comes out of the generator."
    ),
    "tok_lt_flat_top": (
        "The discharge the plant is assumed to hold for its whole life. Change it and "
        "the entire projection is re-run — more fusion power means more electricity "
        "and faster neutron damage."
    ),
    "tok_lt_paux": (
        "Heating injected into the plasma, held for plant life. Raises fusion power, "
        "but the heating system draws this power back off the grid — which is what "
        "the engineering gain measures."
    ),
    "tok_lt_fg": (
        "Plasma density held for plant life, as a share of the ceiling. Fusion power "
        "climbs with density squared, so this is the strongest lever on both output "
        "and wall damage."
    ),
    "tok_lt_h98": (
        "How well the plasma holds its heat, as a multiple of the standard design "
        "value. Better confinement means more fusion power for the same heating."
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
    "tok_damage_chart": (
        "How much neutron battering the first wall has taken over plant life. "
        "When it hits the limit, the wall modules have to be replaced."
    ),
    "tok_tritium_chart": (
        "Net tritium the blanket has banked over time. A rising curve means the "
        "plant is breeding enough to stay fueled; a falling one means it is "
        "slowly running out."
    ),
    "tok_magnet_dose_chart": (
        "Neutron dose soaking into the superconducting coils over plant life. The "
        "blanket shields them, so a machine built with a thick blanket lasts orders "
        "of magnitude longer than a bare experiment — note the log scale."
    ),
    "tok_component_life_chart": (
        "How long each component survives at this discharge, against the plant's "
        "design life. Whichever bar falls short of the dashed line is the thing that "
        "actually ends the plant."
    ),
    "tok_tbr_sensitivity_chart": (
        "The same inventory curve at several breeding ratios. Below 1.0 every curve "
        "drains no matter how good the machine is; above it, the plant banks a "
        "startup supply for the next one. There is no margin either side."
    ),
    "tok_energy_chart": (
        "Electricity delivered over plant life, assuming a power cycle nobody has "
        "built yet. ITER and SPARC produce no electricity at all — this is a "
        "hypothetical overlay at the efficiency you chose."
    ),
    "tok_power_flow_chart": (
        "Where the fusion power ends up. Fusion plus injected heating becomes "
        "recoverable heat, the cycle turns a share of it into electricity, and the "
        "heating system takes some straight back. What's left is net to the grid."
    ),
    "tok_replacement_window": (
        "You are parked on the year a component reaches its neutron-damage limit — "
        "the fusion equivalent of a PWR's vessel embrittlement deadline."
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
    "tok_kpi_wall_load": (
        "Neutron power hitting each square metre of the first wall. Higher load "
        "ages the wall faster."
    ),
    "tok_kpi_dpa": (
        "How many times wall atoms have been knocked out of place by neutrons. "
        "When this hits the limit, the wall modules must be replaced."
    ),
    "tok_kpi_wall_life": (
        "How many more years until the first wall hits its damage limit at the "
        "current operating pace."
    ),
    "tok_kpi_magnet_life": (
        "How many more years until the magnets hit their neutron-dose limit at "
        "the current operating pace."
    ),
    "tok_kpi_tbr": (
        "Tritium made in the blanket for every tritium the plasma burns. You need "
        "a little more than 1 (about 1.05) so the plant stays self-fueled."
    ),
    "tok_kpi_tritium_inv": (
        "Net tritium banked so far. Rising is healthy; falling means the blanket "
        "is not breeding enough and the plant is slowly running out of fuel."
    ),
    "tok_kpi_magnet_dose": (
        "Cumulative neutron dose absorbed by the toroidal-field coils. Magnets "
        "have a lifetime budget; this tracks how much of it is used."
    ),
    "tok_kpi_cum_elec": (
        "Hypothetical electricity generated so far at your chosen efficiency and "
        "capacity factor. A running total, not a plant trip condition."
    ),
    # Tokamak lifetime KPI hover tips
    "tok_lt_kpi_electric": (
        "Gross electricity the sustained discharge would make at your chosen "
        "efficiency. Neither ITER nor SPARC generates any — this is an assumption "
        "about a power plant that does not exist yet."
    ),
    "tok_lt_kpi_qeng": (
        "Electricity out divided by the electricity the heating system draws back in. "
        "This is the number that decides whether a fusion plant is worth building — "
        "and it is a much harder test than fusion gain Q."
    ),
    "tok_lifetime_energy": (
        "Electricity delivered through the selected year, and how far that is toward "
        "the plant's projected lifetime output at this discharge."
    ),
    "tok_life_remaining": (
        "Years left in the plant's design life. Hypothetical: a fusion power station "
        "has never been licensed, so there is no real operating licence behind this."
    ),
    "tok_tritium_burned": (
        "Tritium the plasma has consumed so far. Compare it with the world's civil "
        "stockpile of roughly 20 kg and you see why the blanket has to breed its own."
    ),
    "tok_co2": (
        "Carbon dioxide not emitted, versus generating the same electricity by burning "
        "coal. Same yardstick used on the PWR and MSR pages."
    ),
    "view_pulse": (
        "Single-pulse view: one integrated D–He³ pulse from your sidebar inputs."
    ),
    "helion_eta_direct": (
        "Direct electrical conversion efficiency — user-supplied only; "
        "Helion's real value is not modeled."
    ),
    "helion_burn_t": "Post-compression burn temperature target for the pulse [keV].",
    "helion_rep_rate": "Pulse repetition rate used to estimate average electrical power [Hz].",
    "helion_train_pulse_count": "Number of identical pulses fired in this train.",
    "helion_train_duration": "Wall-clock time to fire every pulse at the selected repetition rate.",
    "helion_train_cap_cycles": "Capacitor charge/discharge cycles consumed by the train.",
    "helion_train_cap_life": "Fraction of rated capacitor lifetime used by this run.",
    "helion_lifetime_duration": "Simulated core age for the lifetime integration.",
    "helion_lifetime_limiter": "Component that caps how long the core can keep operating.",
    "helion_plant_year": (
        "Core age in years. Moves lifetime KPIs along the 1-year baseline."
    ),
    "helion_pulse_kpi_strip": "Per-pulse KPIs from the short-scale integration.",
    "helion_lifetime_kpi_strip": "Long-scale KPIs interpolated at the selected core age.",
    "helion_peak_t": "Peak ion temperature reached during the pulse [keV].",
    "helion_q_eng": "Engineering Q = fusion energy out / heating energy in (legacy metric).",
    "helion_q_wp": "Wall-plug Q = net electrical out / gross heating in (HELIONREDESIGN Stage 2 headline KPI).",
    "helion_kpi_table": (
        "All metrics are taken at the instant of peak fusion power during the burn phase."
    ),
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
    "helion_chart_trajectory": (
        "Compression field, plasma temperatures, and fusion heating through the pulse."
    ),
    "helion_chart_lifetime": (
        "Bulk fuel inventories, neutron yield, tritium production, and capacitor usage over core life."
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
        "anomalous electron transport). This reproduces the contested R7/Lackner point and "
        "is a limitation of the 0D framework, not a claim about device viability."
    ),
    # --- Single-mode educational narrative (five beats) --------------------------
    "helion_intro": (
        "This section is an **educational walkthrough of a live scientific dispute** over "
        "Helion's fusion approach. The digital twin runs a faithful reduced-order (0D) model "
        "of a Helion-style FRC pulse and — run honestly — independently reproduces the "
        "published **Lackner (2026) critique**: in this closure fusion power comes out **many "
        "orders of magnitude too small** (thousands-fold) to matter to the energy balance. "
        "Below we (1) explain the "
        "technology, (2) lay out the critique, (3) show the 0D result from our own engine, "
        "(4) model Helion's published rebuttals as bounded, sourced *what-ifs*, and (5) explain "
        "why those rebuttals live in physics this 0D model cannot represent. **Nothing here is "
        "a verdict on whether Helion's real device works.**"
    ),
    "helion_beat_tech": (
        "Helion runs a **field-reversed configuration (FRC)**: two plasmoids are formed at the "
        "ends of a linear machine and fired at each other, **merging supersonically** so their "
        "kinetic energy heats the ions. Pulsed magnetic coils then **adiabatically compress** "
        "the merged plasma to fusion temperatures ([H-4]/[H-6]). The fuel is **D–³He**, "
        "*mostly* aneutronic — Helion states ~5% of the energy escapes as fast neutrons from "
        "side reactions (S9). Operation is **pulsed**, with a stated cadence goal of ~1 Hz "
        "scaling toward 1–10 Hz (S7, S8). Crucially, energy is recovered **directly** from the "
        "magnetic fields on expansion — Helion claims as much as ~90% of system energy ends up "
        "in the fields (S1) and >95% round-trip magnetic recovery over 1M pulses (S10). The "
        "trajectory below is one real modeled pulse from the twin's [H-n] engine."
    ),
    "helion_beat_critique": (
        "Helion's gain case (Kirtley & Milroy 2023, S6) rests on a large ion/electron "
        "temperature ratio, **T_i/T_e ≈ 10**, seeded at merge and *preserved* through "
        "compression — hot ions drive fusion while cold electrons keep bremsstrahlung "
        "(∝ √T_e, [H-10]) suppressed. **Lackner (2026, S5)** accepts the model's structure but "
        "argues the ratio cannot survive at reactor conditions: at compressed burn density "
        "(~10²³ m⁻³) classical ion→electron collisional transfer ([H-9]) exceeds fusion power "
        "by **more than 10× at T_i = 100 keV and more than 100× at 40 keV**, so the ratio "
        "collapses toward ~2.7 and the gain case weakens. The two plots reproduce exactly this, "
        "computed from our own [H-9] equipartition and [H-13] fusion terms."
    ),
    "helion_beat_0d_demo": (
        "Run faithfully, the model produces **genuine reactions and neutrons** ([H-13]/[H-14]) "
        "— but the fusion energy released is **several orders of magnitude below** the magnetic "
        "compression work invested. The scientific gain **Q_sci ≪ 1** (the live value below "
        "shows fusion returning a tiny fraction of the heating energy), so fusion is a "
        "*rounding term* on the wall-plug budget. Note the honest split: the engineering gain "
        "**Q_eng < 1** is dominated by magnetic **compression-recovery**, not fusion — even "
        "perfect capture of this fusion yield would not close it. This is the 0D floor the "
        "critique is about, rendered from the twin itself."
    ),
    "helion_beat_rebuttals": (
        "Helion argues the *real* device is not bound by these classical 0D closures. Each "
        "lever below models one **publicly stated rebuttal** on the **same engine**, as a "
        "bounded, sourced, conditional (**IF**) input — never a model prediction. Recovery "
        "efficiency (L1) is the dominant lever; the contested T_i/T_e ratio (L3) is an "
        "assumption *injection* that overrides the [H-9] collapse; repetition rate (L2) raises "
        "**average** power only, not per-pulse Q_eng; fuel-cycle breeding (L4) shows an "
        "inventory *trend*, not a breakeven crossing. The hero curve shows Q_eng climbing "
        "**toward — but never across — the Q_eng = 1 line** as recovery rises, and the "
        "repeat-this-pulse panel below reuses that same pulse to ask what a year of cadence "
        "and breeding would look like."
    ),
    "helion_beat_why_0d": (
        "**Why this model cannot settle the dispute.** Helion's rebuttals live in physics a "
        "0D volume-average simply does not contain: sustaining T_i/T_e against equipartition "
        "requires **kinetic and profile effects** outside [H-9]; Slough (S4) states confinement "
        "times **> ~10 ms** are needed for peak fields below 25 T, while our Trenta-class τ_E "
        "is ~10⁻⁴–10⁻³ s; and the ratio itself is an **assumption dial here, not a model "
        "output**. The MHD, kinetic, and profile physics the actual argument turns on are "
        "outside this framework's scope (FaithfulHelionSpec §1). Showing both the honest floor "
        "and Helion's sourced counter-argument, side by side, is the point — **neither is a "
        "verdict on the device.**"
    ),
    "helion_phase_formation": (
        "Formation: two field-reversed plasmoids are prepared at the machine ends and loaded "
        "with the seeded conditions the pulse starts from."
    ),
    "helion_phase_compression": (
        "Compression: pulsed coils raise magnetic pressure and adiabatically squeeze the merged "
        "plasma, increasing density and ion/electron temperature."
    ),
    "helion_phase_burn": (
        "Burn: the compressed plasma sits in the short fusion window where fusion, "
        "bremsstrahlung, transport, and ion-electron heat exchange compete directly."
    ),
    "helion_phase_expansion": (
        "Expansion: the field relaxes, the plasma decompresses, and stored field/plasma energy "
        "returns through the same recovery path used in the [H-15] ledger."
    ),
    "helion_phase_recovery": (
        "Recovery: after the pulse, the accounting question is how much capacitor energy can be "
        "re-used before the next shot versus how much must be bought back from the wall plug."
    ),
    "helion_repeat_accounting": (
        "Repeat-this-pulse accounting: hold this exact pulse shape fixed, repeat it at the "
        "chosen cadence, and reuse the long-scale breeding equations only for inventory drift. "
        "This is one accounting view, not a second physics engine."
    ),
    "helion_pei_pfus_chart": (
        "Equipartition drain vs. fusion gain: P_ei [H-9] (ion→electron heat exchange) "
        "against P_fus [H-13] (fusion heating). When P_ei rivals or exceeds P_fus, "
        "classical e-i coupling drains the ion channel faster than fusion refills it — "
        "the crux of the R7a/R7c dispute (FaithfulHelionSpec.md §7)."
    ),
    "helion_ti_te_ratio_chart": (
        "Live T_i/T_e(t) from the §2a state. The 8–10:1 ratio is load-bearing for gain "
        "and contested (R7a Lackner / R7c Slough) — shown as a transient, never assumed "
        "constant or equal (FaithfulHelionSpec.md §7)."
    ),
    "helion_lackner_dispute": (
        "The Lackner (2026, S5) critique rendered from our own engine: P_ei [H-9] and "
        "P_fus [H-13] vs T_i, evaluated AT the assumed gain ratio T_i/T_e ≈ 10 (Kirtley & "
        "Milroy, S6) that Lackner contests. Even granting that ratio, equipartition drain "
        "exceeds fusion power across the reactor band (~10× at 100 keV, ~100× at 40 keV, "
        "S5) — the structural reason the high ratio is disputed. Diamonds mark Lackner's "
        "published figures. A 0D-closure reproduction of a published dispute, not a device "
        "verdict (HelionTwoModeSpec.md §5.3)."
    ),
    "helion_model_boundary": (
        "Structural limit of the volume-averaged 0D closure: equipartition [H-9] erodes "
        "T_i/T_e on the time τ_ei = 1/ν_ε^ie, which collapses to ~µs at burn density. The "
        "0D framework therefore cannot sustain T_i/T_e ≈ 10 — the limit identified by "
        "Lackner et al. (R7a). This is a faithful model result, not a device claim."
    ),
    "helion_ecap_partition": (
        "[H-15] How the capacitor energy E_cap is spent: plasma-coupled compression work "
        "(W_in), vacuum/coil magnetic-field storage at peak B_w (R7b, Nicolas et al.), and "
        "circuit dissipation. Q_eng = E_recovered / E_cap — the denominator is unchanged; "
        "this split makes the wall-plug accounting transparent."
    ),
    "helion_ecap_plasma_fraction": (
        "Fraction of E_cap that reaches the plasma as compression work (W_in). R7b argues "
        "most magnetic energy stays in the vacuum field — a small fraction here is expected."
    ),
    "helion_cadence_sweep": (
        "Experimental sensitivity analysis: sweep burn-hold t_hold and plot time-integrated "
        "fusion yield and Q_eng against τ_pulse/τ_ei. The vertical line at ratio = 1 marks "
        "the R7c (Helion cadence defense) ⟷ R7a (Lackner equipartition erosion) crossover. "
        "Per-pulse physics matches the Polaris engine; this does not prove net power."
    ),
    "helion_eta_dec_sweep": (
        "Experimental sensitivity: Q_eng vs η_DEC at fixed plasma trajectory. η_DEC is the "
        "[H-15] direct-conversion recovery lever — the only knob that scales recovered "
        "electrical energy without changing the ODE. Breakeven (Q_eng = 1) and the required "
        "η_DEC are shown for transparency, not asserted as achieved."
    ),
    "helion_recovery_approach": (
        "Exploration hero visual: Q_eng vs recovery fraction η_recover (L1), swept 0 → 0.95 "
        "at a fixed plasma trajectory. Q_eng is computed by [H-15] and explained by the "
        "Wurzel-Hsu identity Q_eng = (Q_sci+1)·η_out·η_in (S2). The curve climbs with recovery "
        "but never crosses the Q_eng = 1 target — net gain needs physics outside this 0D "
        "model. Every value is conditional: it holds IF recovery = the swept η_recover."
    ),
    "helion_system_power": (
        "Experimental system-level estimate: net electrical power vs pulse repetition rate "
        "f_rep. Per-pulse Q_eng is fixed from [H-15]; gross pulse power scales as "
        "E_recovered·f_rep. Fixed overheads are user-adjustable engineering estimates "
        "(magnet recharge, controls, grid interface), not modeled physics."
    ),
    "helion_sys_overhead_magnet": (
        "Engineering estimate — magnet/coil recharge and pulsed field supply parasitic "
        "load [MW]. Not modeled in the 0D physics; subtracted as fixed plant overhead."
    ),
    "helion_sys_overhead_controls": (
        "Engineering estimate — controls, diagnostics, and pulsed-system housekeeping "
        "load [MW]. Not modeled in the 0D physics."
    ),
    "helion_sys_overhead_grid": (
        "Engineering estimate — grid interface and power-conditioning parasitic load [MW]. "
        "Not modeled in the 0D physics."
    ),
    "helion_p_elec": "Electrical power — per-pulse average (Pulse tab) or baseline (Lifetime tab) [MW].",
    "helion_he3_remaining": "He³ inventory as % of initial year-start value.",
    "helion_wall_dpa": "First-wall displacement-per-atom accumulated to this core age.",
    "view_transient": (
        "Short-term view: steady KPIs from your sliders, plus an optional 300 s kinetics run."
    ),
    "view_lifetime": (
        "Long-term view: scrub plant age on the 60-year baseline. Uses the same operating "
        "sliders as Transient; KPIs load when |ρ| ≤ 50 pcm at sustainable power."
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
    "plant_year": (
        "Plant age in years. Moves the lifetime charts and KPIs along the 60-year baseline."
    ),
    "reset_default_sliders": (
        "Put every slider in this section back to its starting value — a stable reactor "
        "at the most power that operating point can hold. Leaves your Transient/Lifetime "
        "view and reactor variant alone."
    ),

    # ── Lifetime tab — load following ───────────────────────────────────────
    "pwr_load_following": (
        "Simulate the plant following daily grid demand instead of flat baseload. The unit "
        "runs the reference 12-3-6-3 cycle (12 h high, 3 h down, 6 h low, 3 h up) between the "
        "daytime peak and a night-time low. Lifetime energy, burnup, fluence and capacity "
        "factor all age at the weekly-average power; the Load-following day view shows the "
        "within-day xenon transient the lifetime view averages away."
    ),
    "pwr_lf_low_pct": (
        "Night-time low power the unit ramps down to each manoeuvre day. French PWRs routinely "
        "load-follow between 100 % and ~50 %; deeper reductions swing xenon harder."
    ),
    "pwr_lf_schedule": (
        "How often the unit manoeuvres for the grid. Weekdays (5/7) runs baseload on weekends; "
        "Every day (7/7) manoeuvres continuously. Fewer manoeuvre days → higher weekly average."
    ),
    "lf_day_view": (
        "The settled 24-hour load-following day on a real clock — peak 08:00-20:00, ramp down "
        "20:00-23:00, low 23:00-05:00, ramp up 05:00-08:00. Power is dispatched to the grid "
        "demand while the Xe-135 transient is integrated from the full Bateman equations over "
        "several repeating days, so the shown day is the periodic daily oscillation. Resolves "
        "the overnight xenon build-up, the reactivity operators trim, and the thermal cycling "
        "that the daily-averaged lifetime charts cannot show."
    ),
    "lf_daily_avg": (
        "Energy-average power over one manoeuvre day: (5·peak + 3·low)/8 for the 12-3-6-3 cycle."
    ),
    "lf_energy_vs_baseload": (
        "The day's generation as a share of flat full-power (baseload) output. The shortfall is "
        "energy deliberately not produced to follow grid demand."
    ),
    "lf_foregone": (
        "Electricity not generated on a manoeuvre day versus running baseload — the direct "
        "output cost of load following."
    ),
    "lf_min_power": (
        "Lowest power actually reached on the night plateau. Xenon build-up can pull the reactor "
        "slightly below the commanded low before the operators trim it back."
    ),
    "lf_xe_swing": (
        "Peak-to-trough Xe-135 reactivity over the day (Eq I.1.5c). Xenon builds as power drops "
        "and burns out as it returns — the classic load-follow poison see-saw."
    ),
    "lf_rho_ext_range": (
        "Range of external reactivity operators insert via control rods and soluble boron to "
        "hold the manoeuvre (Eq LF.1). Larger swings need more boron/rod juggling."
    ),
    "lf_power": (
        "The daily power the unit dispatches to the grid — the reference 12-3-6-3 clock cycle "
        "(peak 08:00-20:00, low 23:00-05:00). Operators hold the reactor on this profile with "
        "control rods and soluble boron; the reactivity that takes is shown in the next chart."
    ),
    "lf_xenon": (
        "Xe-135 reactivity through the manoeuvre. Reducing power lets iodine keep decaying to "
        "xenon while burn-out falls, so xenon builds; returning to full power burns it out."
    ),
    "lf_reactivity": (
        "External reactivity operators must add or remove (control rods + soluble boron) to keep "
        "the reactor critical while following the manoeuvre. Per SPEC Eq LF.1, swings > 10 % "
        "rated use boron + rods; smaller trims use rods only."
    ),
    "lf_temps": (
        "Fuel and coolant temperatures cycle with power every manoeuvre day. This repeated "
        "thermal cycling is an operational wear cost that baseload running avoids."
    ),

    # ── Transient tab — KPI strip ───────────────────────────────────────────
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
        "Passive primary-system pressure readout. Anchored at 15.51 MPa at rated coolant "
        "temperature and follows the coolant average softly — display only, not a "
        "thermal-hydraulics solve."
    ),
    "xenon_worth": (
        "Xe-135 reactivity taken from the ODE reactivity ledger (Eq I.1.5c). More negative "
        "means more poison absorbing neutrons."
    ),
    "operating_status": (
        "Overall safety label from k-effective, DNBR, and peak fuel temperature."
    ),
    "kpi_strip": (
        "Operating snapshot from the ODE twin: value, governing limit, and status chip "
        "on every tile (Phase 5 KPI grammar)."
    ),

    # ── Transient tab — criticality row ─────────────────────────────────────
    "boron_for_critical": (
        "Boron concentration needed for k = 1 at this rod position and temperature."
    ),
    "reactivity_imbalance": (
        "How far the current snapshot is from critical. Near zero means a sustainable steady state."
    ),
    "steady_state_validity": (
        "Whether this slider combination is a real steady operating point, or just a snapshot."
    ),

    # ── Transient tab — temperatures & reactivity chart ─────────────────────
    "temperature_stack": (
        "Fuel and coolant temperatures at the current power and flow. "
        "Based on a simple two-node heat balance."
    ),
    "t_fuel_centerline": (
        "APPROXIMATION — hottest point from a radial-profile extension of the "
        "pellet-average ODE node (Eq I.1.4a). Design limit ≈ 1800 °C."
    ),
    "t_fuel_average": (
        "Average fuel temperature used in the thermal model. UO₂ melt is about 2840 °C."
    ),
    "t_cladding": (
        "Cladding outer surface at core exit. Some margin to saturation is normal in a PWR."
    ),
    "t_coolant_outlet": (
        "Coolant temperature leaving the core. Rises with power and falls with more flow."
    ),
    "core_delta_t": (
        "Temperature rise across the core (outlet minus inlet). Higher ΔT means more heat "
        "extracted per unit of flow."
    ),
    "steady_state_margin": (
        "How far the current slider settings are from a self-sustaining critical balance. "
        "Near zero means a true steady operating point."
    ),
    "reactivity_chart": (
        "Where reactivity comes from: temperature feedback, boron, rods, poisons, and fuel excess. "
        "Bars should sum to the net reactivity KPI."
    ),

    # ── Transient tab — coefficients ────────────────────────────────────────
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

    # ── Transient tab — run & charts ────────────────────────────────────────
    "run_transient": (
        "Charts auto-update: 6-group kinetics are integrated for 300 seconds from the "
        "current slider state whenever power, rods, boron, or flow change."
    ),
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
    "s_curve": (
        "How much reactivity the control rods remove as they move in. Worth is near "
        "zero fully out and about −10 000 pcm fully in, following an integral "
        "S-curve (highest worth per % near mid-stroke). The green dot marks your "
        "current rod slider position."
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

    # ── Lifetime tab — KPIs ─────────────────────────────────────────────────
    "cycle_kpi": "Which fuel cycle the plant is in at the selected year.",
    "burnup_kpi": "Average fuel burnup — how much energy has been extracted from the fuel.",
    "boron_kpi": "Boron concentration at this plant age (letdown as burnup increases).",
    "cycle_cf": (
        "Capacity factor for the current cycle only — average power since this cycle started."
    ),
    "lifetime_cf": (
        "Average capacity factor since plant startup through the selected year."
    ),
    "eta_sg": (
        "Steam-generator lumped factor η_SG in Eq I.2.5 — one component of overall cycle "
        "efficiency, not the full plant η. Starts ~82 % and slowly degrades with age."
    ),
    "cycle_efficiency": (
        "Overall Rankine η_actual = η_Carnot × η_turbine × η_generator × η_SG × flow correction. "
        "Bar axis spans to the Carnot ceiling (~45 %), not the η_SG component alone."
    ),
    "lifetime_kpi_strip": (
        "Long-scale state at the selected plant year, plus operating KPIs from sidebar sliders. "
        "Blocked unless power, boron, and rods form a steady critical state (|ρ| ≤ 50 pcm)."
    ),

    # ── Lifetime tab — charts (one blurb key per individual chart) ───────────
    "chart_mode": (
        "Pick a plant-life story to explore: fuel & boron, one cycle, availability, "
        "or long-term aging."
    ),
    "lt_boron_lifetime": (
        "Dissolved boron is slowly removed as fuel burns so the reactor stays critical. "
        "Cycle 1 starts highest (~1750 ppm) because the first core is all fresh fuel; "
        "later reloads step down toward ~1200 ppm. Grey bands are refueling outages — "
        "boron resets after the day-22 fuel shuffle."
    ),
    "lt_burnup_lifetime": (
        "Solid curve = fuel energy extracted this cycle (resets at each reload). "
        "Dotted curve = lifetime core-average burnup after 1/3-core batch mixing. "
        "Dashed line = cycle-end burnup target."
    ),
    "lt_sc_boron": (
        "Dissolved boron starts high at cycle begin and is letdown toward ~0 ppm as "
        "fuel burns — chemistry control that offsets excess reactivity."
    ),
    "lt_sc_burnup": (
        "Fuel energy (burnup) climbs from zero at cycle start toward the cycle-end "
        "target. Full-power days track how long the plant has been producing at rated power."
    ),
    "lt_sc_poisons": (
        "Steady xenon-135 and samarium-149 poison strength while the plant is online. "
        "Negative pcm means these fission products hold the chain reaction back."
    ),
    "lt_sc_power": (
        "Plant power over calendar time in this cycle — near 100 % while online, then "
        "down for the ~30-day refueling outage."
    ),
    "lt_sc_startup": (
        "First 10 full-power days after startup: xenon builds through the iodine pit, "
        "then settles to equilibrium. Samarium also rises toward its steady level."
    ),
    "cycle_select": "Which fuel cycle to inspect in detail.",
    "capacity_factor_chart": (
        "Each year's generation as a percent of rated capacity. Darker bars are years that "
        "include a ~30-day refueling outage, so availability dips slightly. The green line "
        "is the lifetime average."
    ),
    "lt_efficiency_aging": (
        "Overall plant efficiency anchored at the sidebar Power-Cycle Efficiency slider, "
        "aging slowly as steam-generator heat-transfer degrades over decades."
    ),
    "lt_vessel_fluence": (
        "Cumulative fast-neutron exposure of the reactor vessel. Grows with full-power "
        "days. Dashed lines mark surveillance start and license-renewal screening limits."
    ),
    "lt_vessel_embrittlement": (
        "Vessel steel toughness shift (ΔDBTT) from neutron embrittlement — rises more "
        "slowly than fluence (sub-linear, RG 1.99). Color steps and dashed lines mark "
        "watch / PTS screening thresholds."
    ),
    "refueling_sequence": (
        "30-day refueling outage in four phases — shutdown, refueling, tests, then power ramp."
    ),
    "criticality_analysis": (
        "Whether your slider settings form a sustainable steady state, or just a snapshot."
    ),
    "safety_scenarios": (
        "One-click transients from hot full-power initial conditions — loads a pre-computed ODE run."
    ),
    "transient_plot_window_zoom": (
        "Default view zooms to the first seconds where rod insertion, flow coastdown, "
        "and power excursions occur. Enable to see the full simulation window."
    ),
    "lifetime_summary": (
        "Projected lifetime totals from the precomputed baseline through the selected plant year."
    ),
    "vessel_fluence_kpi": (
        "Cumulative reactor-vessel fast-neutron exposure as a percent of the "
        "license renewal screening limit."
    ),
    "dbtt_margin_kpi": (
        "Margin to the RG 1.99 embrittlement concern threshold (40 °C ΔDBTT)."
    ),

    # ── MSR — app & sidebar ─────────────────────────────────────────────────
    "msr_app_title": (
        "MSRE-anchored molten-salt reactor twin — circulating fuel, graphite moderator, "
        "and online refueling. Governing spec: MSRSpec.md."
    ),
    "msr_view_transient": (
        "Short-timescale view: how salt flow changes delayed-neutron control, plus a "
        "self-limiting power transient."
    ),
    "msr_view_lifetime": (
        "30-year view: online refueling, graphite replacement, vessel aging, and thorium breeding."
    ),
    "msr_fuel_cycle": (
        "Enriched uranium is the MSRE-anchored default. The thorium cycle breeds fissile "
        "uranium-233 and unlocks the breeding-ratio KPI. Compare both (Transient only) "
        "overlays both curves."
    ),
    "msr_compare_banner": (
        "Same sidebar inputs applied to both fuel cycles. Enriched uranium = cyan; Thorium = green."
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
    "msr_plant_year": "Plant age in years — moves lifetime KPIs and chart markers along the 30-yr baseline.",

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

    # ── MSR — lifetime dashboard ──────────────────────────────────────────────
    "msr_lifetime_kpi_strip": (
        "Long-scale values from the precomputed 30-year baseline at the selected plant year."
    ),
    "msr_graphite_chart": (
        "Graphite neutron exposure over plant life. At the exposure limit the moderator is "
        "replaced — the MSR's only planned outage; fuel is never discharged."
    ),
    "msr_vessel_chart": (
        "Vessel neutron exposure over plant life — softer spectrum and lower flux than a "
        "typical light-water reactor pressure vessel."
    ),
    "msr_breeding_chart": (
        "Thorium breeding inventories: thorium → protactinium-233 → uranium-233. The model "
        "assumes online Pa-233 removal to a shielded decay tank so parasitic capture is "
        "avoided and a thermal thorium MSR can approach breeding ratio ≈ 1.0–1.06. "
        "Pa-233's 27-day half-life still builds a reserve for weeks after shutdown."
    ),
    "msr_enriched_u_hint": (
        "Enriched-uranium cycle (MSRE-anchored). Switch fuel cycle to Thorium in the sidebar "
        "to breed uranium-233 and unlock the breeding-ratio KPI and inventory chart."
    ),
    "msr_lifetime_summary": (
        "Projected lifetime totals through the selected plant year, at the current sustained "
        "power (or its load-following weekly average): energy, capacity factor, cumulative "
        "burnup, and CO₂ avoided. Energy uses your power-cycle efficiency — a hypothetical "
        "commercial cycle, not an MSRE measurement."
    ),
    "msr_chart_mode": (
        "Story views of the 30-year run. Each re-reads the same long-scale baseline solved at "
        "your sustained power — no view is a separate model."
    ),

    # ── MSR — lifetime sliders ────────────────────────────────────────────────
    "msr_lt_power_pct": (
        "Sustained thermal power. The whole 30-year life is re-solved at this power, so burnup, "
        "graphite and vessel exposure, availability, capacity factor and energy all move with it. "
        "Lower power slows neutron-driven aging — which lengthens graphite life — but does not "
        "slow temperature-driven salt corrosion."
    ),
    "msr_lt_flow_pct": (
        "Pump / salt flow. Sets the core heat rise (outlet − inlet), so it moves the hot- and "
        "cold-leg split and the freeze margin. Lower flow → wider heat rise → colder inlet."
    ),
    "msr_lt_offgas": (
        "Continuous helium removal of dissolved xenon. Off is the honest counterfactual: the "
        "chain reverts to a PWR-like unstripped case, and the load-following day view shows the "
        "xenon swing the core would otherwise have to absorb."
    ),

    # ── MSR — load following [M-22] ───────────────────────────────────────────
    "msr_load_following": (
        "Follow a 12-3-6-3 grid-demand day instead of flat baseload. An MSR load-follows the "
        "opposite way from a PWR: the load is the driver (secondary heat removal sets demand) "
        "and the reactor follows it through prompt negative fuel-salt feedback. The plant is "
        "aged at the weekly-average power — same grid duty the PWR tab uses."
    ),
    "msr_lf_low_pct": (
        "Night-time low demand on the 12-3-6-3 cycle. Sets the daily/weekly average that ages the "
        "plant and the depth of the manoeuvre shown in the day view."
    ),
    "msr_lf_schedule": (
        "How often the unit manoeuvres. Weekdays-only runs baseload at weekends (5 manoeuvre "
        "days/week); Every day manoeuvres all 7."
    ),
    "msr_control_mode": (
        "Self-regulating parks the rods and lets criticality hold the core temperature — the "
        "reactor accepts whatever power the load asks for. Hold-outlet-temperature is the MSRE "
        "scheme: rods trim a small worth to keep the outlet leg fixed. Both return the same "
        "rated operating point."
    ),

    # ── MSR — lifetime KPIs ───────────────────────────────────────────────────
    "msr_lt_electric_power": (
        "Net electric output at the sustained power. Power-cycle efficiency is YOUR assumption "
        "for a hypothetical commercial plant at MSRE outlet temperature (~650 °C) — the MSRE "
        "itself had no turbine and dumped its heat to air."
    ),
    "msr_lt_freeze_margin": (
        "How far the coldest primary salt (cold leg) sits above the 450 °C freeze point. "
        "An MSR-specific constraint with no PWR analogue: below that temperature, solids can "
        "precipitate. Evaluated at peak power — the binding case — because the cold leg is "
        "coldest where the core heat rise is widest. Lower pump flow widens that rise and "
        "tightens this margin."
    ),
    "msr_availability_factor": (
        "Could the plant run? Near-100% because an MSR has no refuelling outage — fuel is "
        "made up online and never discharged. The only planned downtime is the graphite "
        "replacement window. Contrast a PWR, whose availability is dominated by a ~30-day "
        "outage every ~18 months."
    ),
    "msr_capacity_factor": (
        "Did the plant run at rated power? At baseload this matches availability (near-100%, "
        "no refuelling outage). Under load following the shortfall is deliberate grid "
        "curtailment — the unit stays available. Open Plant availability for the AF vs CF chart."
    ),
    "msr_graphite_life": (
        "Remaining graphite life before the next replacement. Neutron exposure accumulates in "
        "proportion to power, so sustained load following lengthens moderator life and can "
        "remove replacement outages entirely over 30 years."
    ),
    "msr_vessel_dbtt": (
        "Vessel steel toughness shift from neutron damage. Same idea as light-water reactor "
        "vessel embrittlement, with a smaller coefficient — the MSR vessel sees a softer, "
        "lower flux."
    ),
    "msr_corrosion": (
        "Cumulative chromium leaching from the Hastelloy vessel alloy. Redox is held at its "
        "setpoint, so the rate is set by salt temperature — which self-regulation keeps nearly "
        "constant. It therefore accrues on the calendar: unlike neutron exposure, load "
        "following does not slow it."
    ),
    "msr_burnup": (
        "Energy extracted per tonne of heavy metal. Informational, not a limit: liquid fuel "
        "is continuously cleaned and never discharged, so there is no cladding or fission-gas "
        "constraint to alarm against. Sailing past a PWR's discharge burnup is the design intent."
    ),
    "msr_lifetime_energy": (
        "Cumulative net electrical energy through the selected year, from burnup × your "
        "power-cycle efficiency. Fills toward the projected end-of-life output at the current power."
    ),
    "msr_life_remaining": "Years left in the 30-year design life at the selected plant year.",
    "msr_cum_cf": (
        "Average capacity factor since startup. Under load following this is grid-curtailed "
        "by choice, not lost availability."
    ),
    "msr_co2": "Coal displacement through the selected plant year, at 0.82 Mt CO₂ per TWh.",

    # ── MSR — lifetime charts ─────────────────────────────────────────────────
    "msr_burnup_chart": (
        "Cumulative burnup. The story is what is absent: no beginning/end-of-cycle sawtooth "
        "and no boron letdown curve, because online makeup holds excess reactivity flat and "
        "the fuel is never discharged. Compare the PWR's fuel-cycle chart, which resets every "
        "~18 months."
    ),
    "msr_corrosion_chart": (
        "Hastelloy vessel corrosion depth — the one life-limiter load following cannot slow, "
        "because it is driven by salt temperature rather than by neutron exposure. Shaded "
        "bands are graphite-replacement windows."
    ),
    "msr_dbtt_chart": (
        "Vessel steel embrittlement (toughness shift) over plant life from neutron exposure."
    ),
    "msr_availability_chart": (
        "Availability vs capacity — two different questions. Green is what the plant could "
        "deliver; cyan is what it did. At baseload they coincide; under load following the "
        "gap is your own dispatch choice."
    ),
    "msr_graphite_sequence": (
        "The MSR's only planned outage. The moderator is swapped when neutron exposure hits "
        "its limit; the fuel salt is drained, held and returned — never discharged."
    ),

    # ── MSR — load-following day view [M-22] ──────────────────────────────────
    "msr_lf_day_view": (
        "The within-day manoeuvre the 30-year view averages away. Off-gas xenon is integrated "
        "over several repeating days so this is the settled periodic day."
    ),
    "msr_lf_xenon": (
        "Xenon poison over the manoeuvre. The dashed trace is the same day with off-gas off — "
        "the PWR-like chain — so the stripping system's contribution is shown, not asserted."
    ),
    "msr_lf_reactivity": (
        "Operator reactivity trim required. In self-regulating mode this is flat zero — "
        "temperature feedback pays for the entire manoeuvre. A PWR needs soluble boron plus "
        "rods for the same day."
    ),
    "msr_lf_temps": (
        "Core temperatures over the manoeuvre. Criticality holds the core average nearly "
        "flat, so the outlet and inlet legs fan out around it as power rises — and the cold "
        "leg stays far above the 450 °C salt freeze point."
    ),
    "msr_lf_daily_avg": "Energy-average power over the 12-3-6-3 day.",
    "msr_lf_foregone": "Electricity not produced by manoeuvring, versus flat baseload.",
    "msr_lf_rod_trim": (
        "Peak external reactivity the operator must insert. Zero in self-regulating mode. "
        "Under the MSRE's hold-outlet scheme it stays a very limited correction (< 150 pcm) — "
        "the contrast with a PWR's boron-and-rods juggling."
    ),
    "msr_lf_xe_swing": (
        "Xenon poison reactivity span over the day. Off-gas stripping holds this roughly 10× "
        "below the unstripped chain."
    ),
    "msr_lf_temp_swing": (
        "How far the core-average salt drifts over the manoeuvre. Small because criticality "
        "holds it — this is what self-regulating means quantitatively."
    ),
    "msr_lf_freeze_margin": (
        "Coldest primary salt above the 450 °C freeze point. An MSR-specific constraint a PWR "
        "has no analogue for. Tightest at high power and low flow, where the core heat rise "
        "is widest."
    ),

    # ── Side panels ─────────────────────────────────────────────────────────
    "theoretical_limits": "Design-basis safety and performance bounds from the physics spec.",
    "assumptions_panel": "Simplifying rules active for this reactor and view.",

    # ── Dashboard — timescale modes ─────────────────────────────────────────
    "mode_strategic": (
        "Plant-life view: aging, capacity factor, and when the next refuel is due."
    ),
    "mode_operational": (
        "Fuel-cycle view: boron, poisons, and day-to-day cycle management."
    ),
    "mode_transient": (
        "Real-time view: kinetics, safety margins, and short transients."
    ),
    "operational_kpis": (
        "Fuel-cycle snapshot: time since refuel, poisons, burnup, and days until the next outage."
    ),
    "transient_kpis": (
        "Live safety numbers from the last short-scale run — or placeholders until you simulate."
    ),
    "plant_age": "How old the plant is — shared anchor when switching between modes.",
    "run_simulation": "Run the simulation mode selected in the Control Center.",
    "control_center": "Inputs for the active simulation. Physics runs in the background.",

    # ── Dashboard — plant state ─────────────────────────────────────────────
    "temp_stack_panel": "Live temperature breakdown and DNBR at the timeline anchor.",
    "reactivity_coeff_panel": "Feedback coefficients at the current anchor operating point.",
    "alarm_panel": "Automatic checks against safety limits. Acknowledge to clear warnings.",
    "schematic_pwr": (
        "Illustrative core view derived from the 0D model — not a detailed engineering drawing."
    ),

    # ── Dashboard — charts (operational / strategic) ────────────────────────
    "xenon_chart": (
        "How xenon-135 reactivity changes after a power step — the classic load-follow challenge."
    ),
    "reactivity_waterfall": (
        "Stacked reactivity terms over time during a short-scale run."
    ),
    "decay_heat_chart": (
        "Heat still produced by radioactive decay after a reactor trip (shutdown)."
    ),
    "plant_lifetime_panel": (
        "Five-track plant-life summary: fuel cycles, capacity factor, aging, and fluence."
    ),
    "data_panel": "Browse tabular results from the last simulation run.",
}

HOW_TO_USE_STEPS: list[str] = [
    "**Pick a reactor.** From the homepage, open the **PWR**, **Molten Salt**, **Tokamak**, or "
    "**FRC** twin. You can switch to a different one at any time from the top of the sidebar.",
    "**Choose a timescale.** Each twin has two modes. **⚡ Transient** shows seconds to minutes — "
    "what happens when you move something. **📅 Lifetime** shows years to decades — how the plant "
    "wears out and what it earns.",
    "**Set the operating point.** The sidebar sliders drive everything on screen. They differ by "
    "reactor: the PWR has control rods and boron, the molten-salt reactor has pump flow and "
    "off-gas stripping, the tokamak has heating power and magnetic field, and the FRC has "
    "compression settings.",
    "**Transient mode** — the readouts and charts update live as you move a slider. Press "
    "**Run transient** to watch the next few minutes play out from that starting point.",
    "**Lifetime mode** — drag **Plant year** to travel through the plant's life and watch fuel, "
    "capacity factor, and material aging evolve. The whole life is re-solved at whatever power "
    "you set, so reducing power genuinely changes how the plant ages.",
    "**Try load following** (PWR and molten salt). Switch it on to make the plant chase a daily "
    "grid-demand cycle instead of running flat out, then open the **Load-following day** chart "
    "view. The two reactors handle it in opposite ways — that contrast is worth seeing.",
    "**Compare designs.** The molten-salt twin can overlay its uranium and thorium fuel cycles; "
    "the tokamak twin can overlay ITER against SPARC.",
    "**Hover the ? icons** on any readout, slider, or chart title for a short explanation of what "
    "that number means and where it comes from.",
]


def blurb(key: str) -> str:
    """Return help text for a UI key, or empty string if missing."""
    return BLURBS.get(key, "")


# Shared hover-? style — same pattern as KPI cards (native title=/help is unreliable).
_CHART_INFO_CSS = """
<style>
.nt-chart-title-row {
    display: flex;
    align-items: baseline;
    gap: 0.35rem;
    margin: 0.15rem 0 0.45rem 0;
    flex-wrap: wrap;
}
.nt-chart-title-text {
    font-size: 1.05rem;
    font-weight: 700;
    color: #e8eef5;
    line-height: 1.3;
}
.nt-chart-title-sub {
    font-size: 0.85rem;
    font-weight: 500;
    color: #7a8fa6;
    margin-left: 0.25rem;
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
.nt-chart-title-row:has(.nt-info-btn:focus) {
    position: relative;
    z-index: 80;
}
.nt-info-btn:focus .nt-hover-tip,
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
    transition: opacity 0.15s ease;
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
        f'<span class="nt-chart-title-sub">{html.escape(subtitle)}</span>'
        if subtitle
        else ""
    )
    info_btn = (
        f'<span class="nt-info-btn" tabindex="0" aria-label="Info">'
        f'?<span class="nt-hover-tip">{tip}</span></span>'
    )
    st.markdown(
        f'<div class="nt-chart-title-row">'
        f'<span class="nt-chart-title-text">{html.escape(title)}</span>'
        f'{sub_html}{info_btn}</div>',
        unsafe_allow_html=True,
    )
