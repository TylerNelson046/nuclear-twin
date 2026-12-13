NUCLEAR REACTOR DIGITAL TWIN
Implementation Specification  |  Revision 2.0
AI Coding Agent Reference Document
Reactors: PWR (60-yr lifetime)  |  Helion FRC (1-yr lifetime)

Changes from Revision 1.0
NEW/CHANGED Rev 2.0: Samarium-149 / Promethium-149 poisoning added to short-scale physics (Eqs I.1.6a-c)
NEW/CHANGED Rev 2.0: Refueling outage is now a full 30-day modeled sequence: shutdown → refueling → physics tests → startup ramp (Section I.3)
NEW/CHANGED Rev 2.0: Post-refueling startup ramp: 1%/hr power ascension rate, verified against NRC/nuclear-power.com sources
NEW/CHANGED Rev 2.0: Steam generator replaced with lumped η_SG(t) degradation parameter (Assumption A10)
NEW/CHANGED Rev 2.0: Helion energy conversion is a user-supplied η_direct parameter with UI disclaimer (Assumption A11)
NEW/CHANGED Rev 2.0: Helion 1-year lifetime simulation added with full timescale zoom (Section II.2)
NEW/CHANGED Rev 2.0: Plasma performance degradation over 1-year FRC lifetime (Z_eff, τ_E drift — Eqs II.2.7)
NEW/CHANGED Rev 2.0: User event injection system added: load following, flow rate, uprate, custom events (Section: User Event Injection System)
NEW/CHANGED Rev 2.0: Load following model added with PI control and boron/rod split logic
NEW/CHANGED Rev 2.0: Physics validity review table added — all equations annotated with grounding and known approximations
NEW/CHANGED Rev 2.0: Phase count: 7 → 8 phases (event injection is now Phase 4; Helion split into Phase 6 + Phase 7)

 
Project Overview
Build a multi-timescale digital twin simulation platform for two reactor types:
•	PWR — Generic large light-water reactor (point-model, not calibrated to AP1000/EPR). 60-year lifetime.
•	Helion FRC — Field-reversed configuration D-He3 fusion reactor (public physics only). 1-year core lifetime.

The platform supports interactive timescale zooming from seconds to 60 years (PWR) or 1 year (Helion). Short timescales resolve transient physics. Long timescales resolve degradation, efficiency evolution, and material aging.

Stack: Python · Streamlit · SciPy (Radau ODE solver) · NumPy · Plotly · SQLite (optional caching)

Global Assumptions & Simplifications
#	Assumption
A1	Zero-dimensional point model — no spatial flux distributions, no 3D geometry
A2	ODE integration via scipy.integrate.solve_ivp with method='Radau', rtol=1e-6, atol=1e-9
A3	Single homogeneous core region, uniform neutron flux
A4	Keepin 6-group U-235 parametrization for all delayed neutrons
A5	Feedback coefficients (Doppler, moderator) treated as constants across operating range
A6	D-He3 fuel mix at 50/50 by number density for Helion twin
A7	[superseded] Helion physics assumptions — see FaithfulHelionSpec.md (canonical `physics/helion/` core)
A8	Long-timescale calculations may freeze or interpolate short-timescale variables
A9	Short-timescale calculations treat material properties and burnup as constants
A10	Steam generator modeled as single lumped efficiency η_SG(t) — no explicit SG geometry or tube model
A11	[superseded] Helion η_direct / recovery — see FaithfulHelionSpec.md + HelionTwoModeSpec.md (user-supplied only; never hard-coded truth)
A12	Refueling outage = 30-day simulated sequence (shutdown + refueling + physics tests + startup ramp); NOT instantaneous
A13	Each refueling: 1/3 fuel replaced, burnup and Sm partially reset per mixing rule (Eq I.3.3a-c); SG tubes inspected
A14	Samarium-149 modeled via Pm-149/Sm-149 Bateman chain; stable after shutdown, builds up over ~2 weeks
A15	User events inject time-varying parameter modifications; do not alter underlying ODE structure

 
Timescale Architecture
Scale	Time Range	Primary Physics Active
MICRO	0–60 s	Full 6-group kinetics, thermal ODEs, Xe/I/Sm Bateman
MESO	1 min–48 h	Thermal transients, Xe/Sm poisoning onset, xenon peak
DAILY	2–30 d	Xe/Sm equilibrium (algebraic), burnup ODE, boron letdown
MONTHLY	1–24 mo	Fuel cycle management, refueling outage event, cumulative burnup
YEARLY	1–60 yr (PWR) / 1 yr (Helion)	Material aging, η_SG decay, dpa, RPV embrittlement

Coupling Rules
SHORT (MICRO/MESO):
•	Neutron kinetics: full 6-group point kinetics ODEs [I.1.1]
•	Thermal: single-node heat balance ODE [I.1.4]
•	Xe/I/Sm: full Bateman chain ODEs [I.1.5, I.1.6]
•	Material properties and burnup: FROZEN at current long-scale values

LONG (DAILY+):
•	Neutron kinetics: quasi-static keff = 1; no transient ODEs
•	Thermal: steady-state energy balance algebraic
•	Xe equilibrium: analytic formula [I.2.2]
•	Sm equilibrium: analytic formula [I.2.3]
•	Burnup ODE active; material aging ODEs active at YEARLY

 
User Event Injection System
NEW/CHANGED Rev 2.0: New in Rev 2.0

Users schedule operational events that modify simulation input parameters at specified times. The physics ODEs are not altered — only the inputs to those ODEs change.

Event Type	Parameter Modified	Example
LOAD_FOLLOW	P_setpoint(t) — target power fraction	Year 10: daily 100%→80%→100% cycle
FLOW_RATE	ṁ(t) — coolant mass flow fraction	Year 25: flow drops to 95% of rated
ROD_STEP	ρ_ext(t) — external reactivity insertion	t=10s: +20 pcm rod withdrawal
BORON_CHANGE	B(t) — manual boron setpoint rate	Custom dilution rate adjustment
POWER_UPRATE	P_rated — licensed thermal power	Year 15: +5% uprate to 3570 MW
UNPLANNED_OUTAGE	Force P=0 for duration	Year 22: 14-day forced outage
CUSTOM	Any parameter by name + value	Inlet temp, initial enrichment, etc.

Load Following Model
When LOAD_FOLLOW event is active, a PI controller drives reactor power to the setpoint:
[LF.1]  ρ_ext(t) = K_P · [P_set(t) − P(t)]  +  K_I · ∫[P_set − P] dt

Large vs. small power changes use different control mechanisms:
•	If |ΔP| > 10% rated → boron adjustment (τ_boron ≈ 30 min) + rods
•	If |ΔP| ≤ 10% rated → rods only

Power defect (reactivity needed to go 0→100% power):
[LF.2]  ρ_power_defect = α_D · ΔT_fuel + α_mod · ΔT_mod   ≈ −1500 to −2000 pcm

 
Part I — PWR Physics Equations
I.1  Short-Timescale (MICRO / MESO)
I.1.1  Six-Group Point Kinetics
[I.1.1a]  dn/dt = [(ρ − β) / Λ] · n(t)  +  Σᵢ [λᵢ · Cᵢ(t)]
[I.1.1b]  dCᵢ/dt = [βᵢ / Λ] · n(t)  −  λᵢ · Cᵢ(t)     i = 1..6
[I.1.1c]  ρ(t) = ρ_ext + ρ_D + ρ_mod + ρ_Xe + ρ_Sm + ρ_boron

Group i	βᵢ	λᵢ (s⁻¹)
1	0.000215	0.0124
2	0.001424	0.0305
3	0.001274	0.111
4	0.002568	0.301
5	0.000748	1.14
6	0.000273	3.01
β_total = 0.006502   |   Λ = 2.0×10⁻⁵ s

I.1.2  Doppler Feedback
[I.1.2]  ρ_D(t) = α_D · [T_fuel(t) − T_fuel_ref]     α_D ≈ −2.5 pcm/°C,  T_ref = 600 °C
I.1.3  Moderator Temperature Feedback
[I.1.3]  ρ_mod(t) = α_mod · [T_mod(t) − T_mod_ref]   α_mod ≈ −20 pcm/°C, T_ref = 310 °C
I.1.4  Single-Node Thermal Model
[I.1.4a]  m_f · Cp_f · dT_f/dt = P(t) − (T_f − T_c) / R_fc
[I.1.4b]  m_c · Cp_c · dT_c/dt = (T_f − T_c) / R_fc − ṁ(t) · Cp_c · (T_c − T_in)
P(t) = P_0 · (n(t)/n_0),  Cp_f = 330 J/(kg·°C) [UO₂],  Cp_c = 5500 J/(kg·°C),  T_in = 290 °C
R_fc = lumped thermal resistance [°C/W] — single tunable parameter
ṁ(t) = time-varying when FLOW_RATE event active

I.1.5  Xenon-135 / Iodine-135 (Bateman)
[I.1.5a]  dI/dt  = γ_I · Σ_f · φ(t)  −  λ_I · I(t)
[I.1.5b]  dXe/dt = γ_Xe · Σ_f · φ(t) + λ_I · I(t) − λ_Xe · Xe(t) − σ_Xe · φ · Xe
[I.1.5c]  ρ_Xe(t) = −K_Xe · Xe(t)     K_Xe ≈ 3.0×10⁻²⁴ pcm·cm³
γ_I = 0.0639,  γ_Xe = 0.00228,  λ_I = 2.87×10⁻⁵ s⁻¹,  λ_Xe = 2.09×10⁻⁵ s⁻¹,  σ_Xe = 2.6×10⁻¹⁸ cm²

I.1.6  Samarium-149 / Promethium-149 (Bateman)  ★ NEW
NEW/CHANGED Rev 2.0: Sm-149 is STABLE — does not decay after shutdown. Builds up from Pm decay over ~2 weeks.
[I.1.6a]  dPm/dt = γ_Pm · Σ_f · φ(t)  −  λ_Pm · Pm(t)
[I.1.6b]  dSm/dt = λ_Pm · Pm(t)  −  σ_Sm · φ(t) · Sm(t)
[I.1.6c]  ρ_Sm(t) = −K_Sm · Sm(t)     K_Sm ≈ 2.0×10⁻²⁵ pcm·cm³
γ_Pm = 0.0111,  λ_Pm = 3.626×10⁻⁶ s⁻¹ (t½ = 53.1 h),  σ_Sm = 4.1×10⁻²⁰ cm²
⚠  At power equilibrium: Sm_eq = γ_Pm·Σ_f/σ_Sm ≈ −700 pcm, independent of flux level (model target)
⚠  After shutdown: Pm continues decaying → Sm builds asymptotically to −937.19 pcm (−937.17 pcm at 30 days) in the live Bateman model

I.1.7  Soluble Boron Reactivity
[I.1.7]  ρ_boron(t) = −MTC_B · [B(t) − B_ref]     MTC_B ≈ −10 pcm/ppm

I.2  Long-Timescale (DAILY / MONTHLY / YEARLY)
I.2.1  Fuel Burnup
[I.2.1a]  dBU/dt = P_th(t) / (M_U · E_fission_per_kg)    [MWd/tU per day]
[I.2.1b]  dN_U235/dt = −σ_f_U235 · φ_avg · N_U235
[I.2.1c]  dN_Pu239/dt = σ_c_U238 · φ_avg · N_U238 − λ_Pu · N_Pu239 − σ_f_Pu · φ · N_Pu239
I.2.2  Xenon Equilibrium (Daily+)
[I.2.2]  Xe_eq = (γ_I + γ_Xe) · Σ_f · φ  /  (λ_Xe + σ_Xe · φ)
I.2.3  Samarium Equilibrium (Daily+)
[I.2.3]  Sm_eq = γ_Pm · Σ_f / σ_Sm          (independent of flux level)
I.2.4  Boron Letdown
[I.2.4]  B(t) = B_BOC · [1 − BU(t) / BU_EOC]    B_BOC = 1200 ppm,  BU_EOC = 45000 MWd/tU
I.2.5  Thermal Efficiency (Lumped η_SG)  ★ CHANGED
NEW/CHANGED Rev 2.0: Steam generator no longer modeled explicitly — replaced by lumped η_SG(t) per Assumption A10
[I.2.5a]  η_actual(t) = η_Carnot_0 · η_turbine · η_generator · η_SG(t)
          η_Carnot_0 = 1 − T_cold/T_hot = 1 − 305/550 ≈ 0.445
[I.2.5b]  P_elec(t) = P_th(t) · η_actual(t)
[I.2.5c]  At reduced flow: η_SG → η_SG · (ṁ/ṁ_rated)^0.3
η_turbine = 0.88,  η_generator = 0.985,  η_SG_initial = 0.82  →  η_actual_initial ≈ 0.33

 
I.3  Refueling Outage Model  ★ NEW/CHANGED
NEW/CHANGED Rev 2.0: Refueling is a 30-day simulated sequence. NOT instantaneous. All physics continue during outage.

I.3.1  Outage Schedule
Phase	Days	What Happens
1 — Shutdown	0–2	P → 0; reactor shuts down; Xe builds up then decays; Sm begins building
2 — Refueling	2–22	P = 0; fuel shuffled (1/3 new); SG tube inspection; boron reset; Sm continues building from Pm
3 — Physics Tests	22–24	Reactor reaches hot zero power; physics tests at < 5% power for 48 h
4 — Power Ascension	24–30	Power ramp at 1%/hr limit → 100% by day ~30

I.3.2  Shutdown Xe/Sm Behavior
•	Xe peaks 6–10 hours post-shutdown from I-135 decay, then decays away over ~50 hours
•	Sm builds up over ~2 weeks (all Pm-149 decays to stable Sm-149)
•	Xe_shutdown and Sm_shutdown are outputs of full Bateman ODEs [I.1.5, I.1.6] with φ = 0

I.3.3  Fuel Replacement Reset Rules
[I.3.3a]  BU_new = (2/3) · BU_prev + (1/3) · 0.0
[I.3.3b]  B(t_BOC) = B_BOC = 1200 ppm
[I.3.3c]  Sm(t_BOC) = (2/3) · Sm_eq_prev + (1/3) · 0.0
⚠  Fuel assemblies are the only components replaced in every outage. Steam generator tubes are inspected; degraded ones are plugged. Full SG replacement is a ~20-year major event (user-configurable).

I.3.4  Post-Refueling Power Ascension Ramp
Rate limited to 1%/hr of rated power to minimize fuel cladding strain (NRC Technical Specifications):
[I.3.4]  dP_set/dt = r_ramp · P_rated     r_ramp = 1%/hr = 2.78×10⁻⁶ s⁻¹
PI controller drives kinetics ODE to follow ramp via ρ_ext. Turbine synchronization at ~30% power. Full power achieved in ~96 hours from criticality.

I.4  Material Degradation (YEARLY)
I.4.1  RPV Radiation Embrittlement
[I.4.1a]  d(fluence)/dt = φ_RPV(t)    φ_RPV ≈ φ_core × 10⁻⁴
[I.4.1b]  ΔDBTT(t) = CF · f(Cu,Ni) · fluence(t)^0.3028    [°C]
Default: Cu = 0.1 wt%, Ni = 0.6 wt% → CF ≈ 110 °C / [10²⁰ n/cm²]^0.3028

I.4.2  Secondary System Efficiency Degradation (Lumped η_SG)  ★ CHANGED
[I.4.2a]  dη_SG/dt = −k_SG · η_SG(t)     k_SG ≈ 5×10⁻⁴ /yr  (→ ~3% drop over 60 yr)
[I.4.2b]  At refueling outage: η_SG+ = η_SG- · (1 − Δf_plug × 0.5)
Steam generator full replacement event (user-configurable, ~year 20) resets η_SG → 0.95 × η_SG_initial

I.4.3  Fuel Cladding Oxidation
[I.4.3a]  δ_ox(t) = A_ox · t^(1/3)    [μm]     A_ox ≈ 0.8 μm/day^(1/3)
[I.4.3b]  H_pickup(t) = f_H · δ_ox(t)    [wppm, f_H ≈ 10 wppm/μm]
Failure criterion: δ_ox > 100 μm OR H_pickup > 600 wppm. Cladding replaced with fuel at refueling.

I.4.4  Concrete Biological Shield Aging
[I.4.4]  f'_c(t) = f'_c_0 · exp(−k_rad · fluence_γ(t))    [MPa]

 
Part II — Helion FRC Fusion Reactor Physics Equations

> NOTE (2026-06): Part II below is the legacy single-temperature Helion model (frozen `helion/` package). The active Helion physics core (`physics/helion/`) follows `FaithfulHelionSpec.md`, which splits T_i and T_e. See `FaithfulHelionSpec.md` §3.4 [H-9] **Correction (2026-06)**: the slow-equipartition ("1–100 ms ≫ pulse") justification for a high T_i/T_e ratio is density-scoped and does NOT hold at compressed burn density (~10²³ m⁻³), where τ_eq ~ µs collapses the ratio. That is a 0D-framework limitation and a reproduction of the contested R7/Lackner point — not a verdict on the real device.

II.1  Single Pulse Physics (~ms timescale)
II.1.1  D-He3 Fusion Reactivity (Bosch-Hale)
[II.1.1a]  θ = T / (1 − T·(C2 + T·(C4 + T·C6)) / (1 + T·(C3 + T·(C5 + T·C7))))
[II.1.1b]  ξ = (B_G² / (4θ))^(1/3)
[II.1.1c]  <σv>_DHe3 = C1 · θ · sqrt(ξ / (m_rc² · T³)) · exp(−3ξ)    [cm³/s]
[II.1.1d]  P_fus = (n/2)² · <σv>(T) · E_DHe3    [W/cm³],   E_DHe3 = 2.93×10⁻¹² J
Bosch-Hale coefficients: B_G = 68.7508, m_rc² = 1124656, C1=5.51036×10⁻¹⁰, C2=6.41918×10⁻³, C3=−2.02896×10⁻³, C4=−1.91080×10⁻⁵, C5=1.35776×10⁻⁴

II.1.2  Plasma Energy Balance (0-D)
[II.1.2a]  W_plasma = (3/2) · n · k_B · T · V_plasma    [J]
[II.1.2b]  dW/dt = P_heating(t) − P_loss_charged − P_brem(t) − W / τ_E(t)
[II.1.2c]  P_brem = C_brem · n² · Z_eff(t) · T^(1/2) · V_plasma    C_brem = 5.34×10⁻³⁷
II.1.3  Plasma Temperature (Fixed Volume)
[II.1.3]  dT/dt = [2 / (3 · n · k_B · V)] · P_net(t)
P_net = P_heating + P_fus_charged_deposited − P_brem − P_transport
II.1.4  Adiabatic Compression (γ = 5/3)
[II.1.4a]  T_final = T_initial · ε^(2/3)    where ε = V_initial / V_final
[II.1.4b]  n_final = n_initial · ε
Example: 10 keV → 100 keV requires ε ≈ 31.6. Applied as initial conditions for pulse ODE.

II.2  1-Year Lifetime Simulation  ★ NEW
NEW/CHANGED Rev 2.0: Helion FRC now supports full 1-year lifetime simulation with same timescale zoom hierarchy as PWR
II.2.1  He-3 and Deuterium Fuel Inventory
[II.2.1a]  dN_D/dt   = −n_D · n_He3 · <σv> · V · f_pulse(t) + Ṅ_D_supply
[II.2.1b]  dN_He3/dt = −n_D · n_He3 · <σv> · V · f_pulse(t) + Ṅ_He3_supply
[II.2.2]  Ṁ_He3 = R_pulse · N_fus_per_pulse · M_He3 / N_A    [g/s]
II.2.3  D-D Side Reactions
[II.2.3]  dN_T/dt = (n_D²/2) · <σv>_DD · V · f_pulse · 0.5
II.2.4  Energy Accounting
[II.2.4a]  E_fus_per_pulse = N_fus_per_pulse · E_DHe3
[II.2.4b]  E_elec_per_pulse = E_fus_per_pulse · η_direct − E_heating_per_pulse
[II.2.4c]  Q_eng = E_elec / E_heating
⚠  η_direct is a USER-SUPPLIED PARAMETER, default 0.0. UI must show: 'Helion direct energy conversion efficiency is proprietary. Enter a hypothetical value to explore scenarios.'
II.2.5  Average Power Output
[II.2.5]  P_avg = E_elec_per_pulse · R_pulse    [W]    (R_pulse = user parameter, default 1 Hz)
II.2.6  First Wall Neutron Damage (dpa)
[II.2.6a]  Γ_n_wall = P_DD_neutron / (4π · r_wall²)    [W/cm²]
[II.2.6b]  d(dpa)/dt = Γ_n_wall · σ_damage / E_damage
II.2.7  Plasma Performance Degradation Over 1-Year Life
[II.2.7a]  Z_eff(t) = Z_eff_0 + k_Zeff · dpa(t)     Z_eff_0 ≈ 1.67,  k_Zeff ≈ 0.1 per dpa
  NOTE (Rev 2.1 correction): Rev 2.0 used a 1.0 intercept, which assumes a pure-hydrogen
  plasma. For the 50/50 D(Z=1)/He-3(Z=2) mix (Assumption A6) the intrinsic effective charge
  is Z_eff_0 = ΣnᵢZᵢ² / ΣnᵢZᵢ = (½·1 + ½·4)/(½·1 + ½·2) = 5/3 ≈ 1.67 at zero wall damage.
  The k_Zeff·dpa term then adds sputtered-impurity influx on top of that baseline.
[II.2.7b]  τ_E(t) = τ_E_0 · (1 − k_tau · dpa(t))   k_tau ≈ 0.05 per dpa
⚠  Z_eff and τ_E degrade slowly, feeding back into plasma energy balance Eq II.1.2. These are empirical estimates — no validated public data for FRC wall erosion rates.

 
Physics Validity Review
All equations are derived from established physics. Approximations are documented below.

Equation	Physical Grounding	Approximation / Caveat
I.1.1 Point kinetics	Exact for 0D from neutron transport	Spatial flux effects neglected; valid for well-mixed core
I.1.2 Doppler feedback	Resonance integral theory; experimentally validated for UO₂	Constant α_D; real value varies with temperature range
I.1.3 Moderator feedback	Water density/cross-section physics; Dancoff correction	Constant α_mod; real value varies with boron concentration
I.1.4 Thermal nodes	First-law thermodynamics	Lumped R_fc ignores radial temperature profile in fuel pellet
I.1.5 Xe/I Bateman	Exact nuclear decay/transmutation equations	Lumped flux; no spatial xenon oscillations modeled
I.1.6 Sm/Pm Bateman	Exact nuclear decay/transmutation equations	Nd-149 approximated as direct Pm yield (valid: Nd t½ << Pm t½)
I.1.7 Boron worth	Linearization of 1/v absorber reactivity	Valid B < 2000 ppm; nonlinear at higher concentrations
I.2.1 Burnup	Neutron capture/fission first principles	Higher actinides beyond Pu-239 not tracked
I.2.4 Boron letdown	Empirical first-order approximation	Real letdown is slightly nonlinear
I.2.5 Rankine efficiency	Thermodynamics; Carnot × component efficiencies	Turbine efficiency held constant; varies with load in reality
I.3.4 Startup ramp	NRC/industry standard: 1%/hr post-refueling limit (fuel cladding strain)	Simplified ramp; real startup has physics test hold points
I.4.1 Embrittlement	Eason-Odette correlation; NRC-approved methodology	Simplified; full model is multi-variable
I.4.2 η_SG decay	Exponential approximation	Empirically motivated; not derived from first principles
I.4.3 Clad oxidation	Cubic rate law: validated for Zircaloy-4	Valid T < 650 K; breaks down at accident temperatures
II.1.1 Bosch-Hale	Published fit to experimental D-He3 cross-sections	Valid 50–500 keV; extrapolation outside range unreliable
II.1.2 Plasma balance	First-law energy balance; exact at 0D	τ_E is input parameter; actual FRC confinement not modeled
II.1.2c Bremsstrahlung	Classical radiation physics; standard plasma physics formula	Non-relativistic; valid T < 500 keV
II.1.4 Compression	Adiabatic ideal gas; valid for fast compression (t << τ_E)	Real FRC compression has finite losses; treated as lossless
II.2.7 Z_eff / τ_E decay	Empirical linear model	Placeholder; no validated public data for FRC wall erosion rates

 
Implementation Phases

Phase 0: Project Scaffold
Goal: Working Streamlit app, full directory structure, no physics
Validation: streamlit run app.py launches. Sidebar: PWR / Helion selector. Empty plots. No errors.

Full directory:
nuclear_twin/
├── app.py              models/pwr/kinetics.py     models/helion/reactivity.py
├── config.py           models/pwr/thermal.py      models/helion/plasma.py
├── requirements.txt    models/pwr/xenon.py        models/helion/compression.py
├── models/pwr/         models/pwr/samarium.py     models/helion/fuel.py
├── models/helion/      models/pwr/burnup.py       models/helion/energy.py
├── solvers/            models/pwr/efficiency.py   models/helion/materials.py
├── events/             models/pwr/refueling.py    solvers/short_scale.py
├── ui/                 models/pwr/materials.py    solvers/long_scale.py
└── cache/              events/scheduler.py        cache/baseline.py

Implementation Note (Rev 2.1) — actual Helion package layout
────────────────────────────────────────────────────────────
The PWR side follows the tree above (models/pwr/*, solvers/, ui/). The Helion
side was implemented as a self-contained sub-package rather than under
models/helion/*. The mapping from the spec names to the shipped modules is:

  models/helion/reactivity.py   →  helion/physics/reactivity.py   (Bosch-Hale D-He3 + D-D)
  models/helion/plasma.py       →  helion/physics/plasma.py       (energy-balance ODE)
                                    helion/physics/losses.py       (bremsstrahlung, transport)
                                    helion/physics/energy_balance.py (two-species power, merge)
  models/helion/compression.py  →  helion/physics/compression.py  (adiabatic + β)
  models/helion/fuel.py         →  helion/physics/fuel.py         (He-3/D inventory, D-D)
  models/helion/energy.py       →  helion/physics/energy.py       (Q_eng, P_avg, P_elec)
  models/helion/materials.py    →  helion/physics/materials.py    (dpa, Z_eff/τ_E)
  solvers/short_scale (Helion)  →  helion/core/pulse_solver.py    (8-state Radau pulse ODE)
  solvers/long_scale (Helion)   →  helion/core/lifetime_solver.py (4-state 1-yr quasi-static ODE)
  (mode orchestrators)          →  helion/modes/{single_pulse,multi_pulse,lifetime}.py
  config (Helion)               →  helion/config.py
  ui (Helion)                   →  helion/app/*

Helion state vectors (extend the spec's reference 3-state [W, N_D, N_He3]):
  • Pulse (short scale), length 8 — helion/core/pulse_solver.py:
      y = [W, N_D, N_He3, N_T, N_n, V, E_heat, E_elec]
      adds tritium, D-D neutrons, plasma volume (compression), and cumulative
      heating/recovered-electricity accounting so a full compress→burn→expand
      cycle and its energy ledger are resolved in one solve_ivp call.
  • Lifetime (long scale), length 4 — helion/core/lifetime_solver.py:
      y = [N_D_bulk, N_He3_bulk, N_T, dpa]

Phase 1: PWR Short-Scale Physics (MICRO/MESO)
Goal: 0–300 s simulation. Control rod step. Xe/Sm poisoning dynamics visible.
Validation: Step +20 pcm at t=10 s → power settles ~10% above initial. ρ_Xe_eq ≈ −2500 pcm. ρ_Sm_eq ≈ −700 pcm.
Post-shutdown Xe peak (model): −4,754.40 pcm at 8.50 h (project ceiling: 5,000 pcm;
peak scales strongly with pre-trip flux — see Lamarsh & Baratta Ch. 7; Duderstadt & Hamilton Ch. 15).
ODE state vector:
y = [n, C1, C2, C3, C4, C5, C6, T_fuel, T_cool, I, Xe, Pm, Sm]   # length 13

Phase 2: PWR Long-Scale + Refueling Outage (DAILY/MONTHLY)  ★ NEW
Goal: 18-month fuel cycle with realistic 30-day refueling outage and startup ramp
Validation: 540-day cycle: boron → ~0 ppm at EOC. CF ≈ 93–94% accounting for outage. Startup ramp ~96 h to full power.

Phase 3: PWR Material Aging (YEARLY, 60-Year)
Goal: 60-year simulation. Embrittlement, η_SG decay, capacity factor trend.
Validation: Year 40: ΔDBTT ≈ 20–80°C. η_SG degraded ~1.5–2% absolute. CF stable ~90–93%.

Phase 4: User Event Injection System  ★ NEW
Goal: Load following, flow rate changes, power uprates scheduled on the timeline.
Validation: LOAD_FOLLOW at yr 10 (80%→100%) shows Xe transient. FLOW_RATE 0.95 at yr 25 → P_elec drops ~1.5%.

Phase 5: Timescale Zoom Integration (PWR)
Goal: Year → month → day → hour → second zoom with correct equations at each level.
Validation: Zoom to yr 30 month 6 → boron reflects 30-yr cycle count. Zoom to second → rod step shows kinetics physics.

Phase 6: Helion Single Pulse + N-Pulse Physics
Goal: Single FRC pulse (~10 ms). Compression, ignition, burn. N-pulse mode at user rep rate.
Validation: At T=100 keV: <σv>_DHe3 ≈ 2.2×10⁻¹⁶ cm³/s (Bosch & Hale 1992, Table V).
  NOTE (Rev 2.1 correction): Rev 2.0 printed "3×10⁻¹⁷" — a typo (off by 10×). The
  published D-He3 Maxwellian reactivity at 100 keV is 2.24×10⁻¹⁶ cm³/s. The C1–C5-only
  fit used here (C6=C7=0, per the coefficient listing in II.1.1) returns 1.72×10⁻¹⁶ cm³/s,
  ~23% low; this is a known fit-truncation gap, flagged per CLAUDE.md §11. 10→100 keV requires ε ≈ 31.6.
y = [W_plasma, N_D, N_He3]   # spec/reference 3-state; the implementation integrates an
                             # extended 8-state pulse vector (see Implementation Note below)

Phase 7: Helion 1-Year Lifetime Simulation  ★ NEW
Goal: Full 1-year lifetime. Fuel consumption, dpa, Z_eff/τ_E degradation. Timescale zoom mirrors PWR.
Validation: He3 consumption rate consistent with fusion power. Z_eff rises from its 1.67 baseline (50/50 D-He3) as dpa accumulates. dpa stays below coil limit. Z_eff/τ_E degradation feeds back into the lifetime burn/dpa rates (Eq II.2.7 coupling).

Phase 8: Polish, Validation & Documentation
Goal: Unit tests, inline equation panel, physics validity table, CSV export, assumptions panel.
Validation: All physics functions validated against reference values in unit test suite.

 
Reference Constants Summary
Neutron Kinetics / Xe / Sm
BETA_GROUPS   = [0.000215, 0.001424, 0.001274, 0.002568, 0.000748, 0.000273]
LAMBDA_GROUPS = [0.0124, 0.0305, 0.111, 0.301, 1.14, 3.01]  # s⁻¹
BETA_TOTAL = 0.006502;   LAMBDA_PROMPT = 2.0e-5  # s
GAMMA_I = 0.0639;  GAMMA_XE = 0.00228;  LAMBDA_I = 2.87e-5;  LAMBDA_XE = 2.09e-5
SIGMA_XE = 2.6e-18  # cm²;  K_XE = 3.0e-24  # pcm·cm³
GAMMA_PM = 0.0111;  LAMBDA_PM = 3.626e-6  # s⁻¹
SIGMA_SM = 4.1e-20  # cm²;  K_SM = 2.0e-25  # pcm·cm³
PWR Thermal / Efficiency / Refueling
P_RATED_TH = 3400e6  # W;  T_FUEL_REF = 600.0  # °C;  T_MOD_REF = 310.0  # °C
ALPHA_DOPPLER = -2.5e-5  # Δk/k per °C;  ALPHA_MOD = -20e-5  # Δk/k per °C
CP_FUEL = 330.0;  CP_COOLANT = 5500.0;  T_INLET = 290.0;  MDOT_RATED = 18500.0  # kg/s
ETA_TURBINE = 0.88;  ETA_GENERATOR = 0.985;  ETA_SG_INIT = 0.82;  K_SG_DECAY = 5e-4/yr
T_HOT = 550.0;  T_COLD = 305.0  # K
B_BOC = 1200.0;  BU_EOC = 45000.0;  CYCLE_DAYS = 540;  OUTAGE_DAYS = 30
RAMP_RATE = 2.78e-6  # fraction per second (1%/hr)
D-He3 Bosch-Hale / Helion
B_G = 68.7508;  MRC2 = 1124656.0
C1=5.51036e-10; C2=6.41918e-3; C3=-2.02896e-3; C4=-1.91080e-5; C5=1.35776e-4
E_DHe3 = 2.93e-12  # J (18.3 MeV);  R_PULSE_DEFAULT = 1.0  # Hz
ETA_DIRECT_DEFAULT = 0.0  # user must set

Critical Notes for the Agent
Rule	Requirement
ODE Solver	Always use solve_ivp method='Radau', rtol=1e-6, atol=1e-9
Sm is STABLE	After shutdown, Sm cannot decrease until φ > 0 again. Handle φ=0 case explicitly.
Refueling is NOT instantaneous	Always simulate the full 4-phase outage sequence per Section I.3
Timescale isolation	Never mix timescale equation sets in one solve_ivp call
Reactivity units	Dimensionless Δk/k internally; ×10⁵ for pcm display only
Temperature units	°C for thermal, K for efficiency, keV for plasma — explicit in all function signatures
η_direct	NEVER hard-coded. User slider, default 0.0, with disclaimer in UI
Phase order	Phase 0 must be running before any physics code is written
Validation	Each Phase ends with print/assert against the test value stated in the phase box
Event system	User events inject time-varying parameters, not ODE structure modifications
Code comments	Every physics function cites its equation number from this document

