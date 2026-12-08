"""ModeProfile — Faithful vs Exploration fidelity layer over the single Helion engine.

FaithfulHelionSpec.md §2b (driver→slider map), §2d (fixed/proprietary constants),
§7 (UI caveats), §8 (calibration anchors).

TARGET ARCHITECTURE: HelionTwoModeSpec.md (faithful/exploration modes, levers L1–L4).
This module still implements the PREDECESSOR polaris/experimental profiles with
η_DEC/E_cap/r_w exploration knobs. Do not extend that knob set — migrate per
HelionTwoModeSpec.md §6.1 when implementing Phase 12 / Step 8 UI work.

This module carries **ZERO physics**. It defines, per fidelity mode:
  (a) the realistic vs extended range of each §2b core slider,
  (b) which §2d constants are locked and to what value, and
  (c) for Experimental only, the §2d constants exposed as sliders with their
      plausible-engineering bounds.

Switching profile changes config / ranges / labels / markers only — never an
equation, never a codepath, never the state-vector index order. This invariant
is proven by the bit-for-bit gate test in tests/helion/test_mode_profiles.py:
the same engine, fed equalized resolved constants, must return identical state.

It is **orthogonal** to ``HelionRunMode`` (single-pulse / multi-pulse / lifetime):
a ModeProfile chooses fidelity (which constants are locked, how wide the sliders);
HelionRunMode chooses timescale. They compose freely.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping

import config as cfg
from helion_params import SinglePulseParams

# Float-comparison guard for envelope/range checks (numerical, not a physical constant).
_TOL = 1e-9

# The four §2d constants this layer governs. Keys match the engine's call-site
# kwargs: initial_state(r_w=, T_preheat_keV=), run_single_pulse(r_w=),
# compute_cycle_energy_budget(r_w=, E_cap=, eta_DEC=).
CONSTANT_KEYS: tuple[str, ...] = ("r_w", "E_cap", "eta_DEC", "T_preheat")

# The five §2b core sliders. Keys match SinglePulseParams field names exactly.
SLIDER_KEYS: tuple[str, ...] = (
    "fill_density",
    "magnet_strength",
    "pulse_speed",
    "pulse_offset",
    "compression_hold",
)

# HelionTwoModeSpec.md §3.2 Exploration levers + η_circuit (axis-2 circuit recovery [H-15]).
LEVER_KEYS: tuple[str, ...] = (
    "eta_recover",
    "f_rep",
    "ti_te_ratio",
    "breeding_enabled",
    "eta_circuit",
)


@dataclass(frozen=True)
class LeverSet:
    """The four HelionTwoModeSpec.md §3.2 Exploration levers (L1–L4).

    These are *parameters fed to the one engine*, never a forked codepath. Faithful
    Mode is exactly this set pinned to its config defaults (which equal the locked
    device values); Exploration Mode is the same set with levers free to move within
    their Helion-sourced bounds. A constants- AND levers-equalized Exploration run
    therefore reduces to Faithful bit-for-bit — the single-engine gate.

    L1 ``eta_recover``      → [H-15] recovery term; default == HELION_ETA_DEC (S1, S3).
    L2 ``f_rep``            → average-power / Mode-B accounting ONLY, never per-pulse
                              Q_eng (S7, S8).
    L3 ``ti_te_ratio``      → [H-9] override (S5, S6); WIRED → run_single_pulse holds the
                              dialed ratio through the burn (inactive at floor).
    L4 ``breeding_enabled`` → [H-14] Mode-C fuel cycle via ``run_lifetime(breeding_enabled=…)``.
    """

    eta_recover: float = float(cfg.ETA_RECOVER_DEFAULT)
    f_rep: float = float(cfg.F_REP_DEFAULT_HZ)
    ti_te_ratio: float = float(cfg.TI_TE_RATIO_FLOOR)
    breeding_enabled: bool = bool(cfg.BREEDING_ENABLED_DEFAULT)


class EnvelopeViolation(ValueError):
    """Raised when a Polaris-mode run is fed an out-of-envelope §2b slider value."""


@dataclass(frozen=True)
class SliderSpec:
    """Range + realistic-envelope band for one §2b core slider.

    In POLARIS the slider range ``[lo, hi]`` equals the published envelope, so any
    value outside it is rejected. In EXPERIMENTAL ``[lo, hi]`` is extended and
    ``[envelope_lo, envelope_hi]`` stays at the Polaris band, so values inside the
    extended range but outside the envelope are flagged "beyond published envelope".
    """

    key: str          # SinglePulseParams field name (§2b)
    label: str
    lo: float
    hi: float
    default: float
    envelope_lo: float
    envelope_hi: float
    unit: str = ""

    def in_range(self, value: float) -> bool:
        """True if ``value`` lies within the slider's own [lo, hi] range."""
        return (self.lo - _TOL) <= value <= (self.hi + _TOL)

    def beyond_envelope(self, value: float) -> bool:
        """True if ``value`` is outside the realistic published envelope band."""
        return value < (self.envelope_lo - _TOL) or value > (self.envelope_hi + _TOL)


@dataclass(frozen=True)
class ConstantSpec:
    """An Experimental-mode exposed §2d constant: locked value + explorable bounds.

    ``favorable`` records which extreme improves Q_eng so the UI can mark the
    "theoretical limit" at the right end (and so we never let the user trivially
    crank a constant to a meaningless win):
      - "high" → ``hi`` is the theoretical/engineering limit (e.g. η_DEC ceiling)
      - "low"  → ``lo`` is the limit (e.g. E_cap engineering floor)
      - "none" → no single favorable direction (e.g. r_w geometry — couples [H-2]/[H-4]
        pressure balance only; it is NOT a [H-11] confinement lever, see
        HelionTwoModeSpec.md §4 item 8)
    """

    key: str          # one of CONSTANT_KEYS
    label: str
    locked_value: float   # §2d Polaris fixed value (also the locked entry below)
    lo: float
    hi: float
    default: float        # Experimental starting value; used by the ghost-marker sweep
    favorable: str        # "high" | "low" | "none"
    limit_label: str      # what the favorable extreme represents
    unit: str = ""

    @property
    def theoretical_limit(self) -> float | None:
        """The favorable-extreme value the UI marks as the theoretical limit."""
        if self.favorable == "high":
            return self.hi
        if self.favorable == "low":
            return self.lo
        return None


@dataclass(frozen=True)
class ModeProfile:
    """One fidelity profile over the single Helion engine (§2b/§2d/§7)."""

    key: str
    name: str
    summary: str
    sliders: Mapping[str, SliderSpec]
    locked_constants: Mapping[str, float]               # all CONSTANT_KEYS present
    exposed_constants: Mapping[str, ConstantSpec] = field(default_factory=dict)
    # HelionTwoModeSpec.md §3.2 levers L1–L4. Both profiles default to the Faithful
    # locked values; only Exploration is meant to move them (via effective_levers
    # overrides). Carrying them on the profile keeps them on the existing input path.
    levers: LeverSet = field(default_factory=LeverSet)

    @property
    def is_experimental(self) -> bool:
        return bool(self.exposed_constants)


# ---------------------------------------------------------------------------
# Profile definitions — all numbers sourced from config.py (§2b/§2d/§8)
# ---------------------------------------------------------------------------

# §2d locked constants shared by both profiles (Polaris-class device values).
_LOCKED: dict[str, float] = {
    "r_w": float(cfg.HELION_R_W),
    "E_cap": float(cfg.HELION_E_CAP),
    "eta_DEC": float(cfg.HELION_ETA_DEC),
    "T_preheat": float(cfg.HELION_T_PREHEAT),
}


def _polaris_sliders() -> dict[str, SliderSpec]:
    """Mode 1 sliders: range == published envelope (§8)."""
    return {
        "fill_density": SliderSpec(
            "fill_density", "Fill density (n₀ factor)",
            cfg.HELION_POLARIS_FILL_LO, cfg.HELION_POLARIS_FILL_HI,
            cfg.HELION_FILL_DENSITY_NOMINAL,
            cfg.HELION_POLARIS_FILL_LO, cfg.HELION_POLARIS_FILL_HI, "—",
        ),
        "magnet_strength": SliderSpec(
            "magnet_strength", "Magnet strength B_w,peak",
            cfg.HELION_POLARIS_B_W_PEAK_LO, cfg.HELION_POLARIS_B_W_PEAK_HI,
            cfg.HELION_B_W_PEAK_NOMINAL,
            cfg.HELION_POLARIS_B_W_PEAK_LO, cfg.HELION_POLARIS_B_W_PEAK_HI, "T",
        ),
        "pulse_speed": SliderSpec(
            "pulse_speed", "Pulse speed v_merge",
            cfg.HELION_POLARIS_V_MERGE_LO, cfg.HELION_POLARIS_V_MERGE_HI,
            cfg.HELION_V_MERGE_NOMINAL,
            cfg.HELION_POLARIS_V_MERGE_LO, cfg.HELION_POLARIS_V_MERGE_HI, "m/s",
        ),
        "pulse_offset": SliderSpec(
            "pulse_offset", "Pulse offset f_merge",
            cfg.HELION_POLARIS_F_MERGE_LO, cfg.HELION_POLARIS_F_MERGE_HI,
            cfg.HELION_F_MERGE_NOMINAL,
            cfg.HELION_POLARIS_F_MERGE_LO, cfg.HELION_POLARIS_F_MERGE_HI, "—",
        ),
        "compression_hold": SliderSpec(
            "compression_hold", "Compression hold t_hold",
            cfg.HELION_POLARIS_T_HOLD_LO, cfg.HELION_POLARIS_T_HOLD_HI,
            cfg.HELION_T_HOLD_NOMINAL,
            cfg.HELION_POLARIS_T_HOLD_LO, cfg.HELION_POLARIS_T_HOLD_HI, "s",
        ),
    }


def _experimental_sliders() -> dict[str, SliderSpec]:
    """Mode 2 sliders: extended range, envelope band stays at the Polaris values."""
    return {
        "fill_density": SliderSpec(
            "fill_density", "Fill density (n₀ factor)",
            cfg.HELION_EXP_FILL_LO, cfg.HELION_EXP_FILL_HI,
            cfg.HELION_FILL_DENSITY_NOMINAL,
            cfg.HELION_POLARIS_FILL_LO, cfg.HELION_POLARIS_FILL_HI, "—",
        ),
        "magnet_strength": SliderSpec(
            "magnet_strength", "Magnet strength B_w,peak",
            cfg.HELION_EXP_B_W_PEAK_LO, cfg.HELION_EXP_B_W_PEAK_HI,
            cfg.HELION_B_W_PEAK_NOMINAL,
            cfg.HELION_POLARIS_B_W_PEAK_LO, cfg.HELION_POLARIS_B_W_PEAK_HI, "T",
        ),
        "pulse_speed": SliderSpec(
            "pulse_speed", "Pulse speed v_merge",
            cfg.HELION_EXP_V_MERGE_LO, cfg.HELION_EXP_V_MERGE_HI,
            cfg.HELION_V_MERGE_NOMINAL,
            cfg.HELION_POLARIS_V_MERGE_LO, cfg.HELION_POLARIS_V_MERGE_HI, "m/s",
        ),
        "pulse_offset": SliderSpec(
            "pulse_offset", "Pulse offset f_merge",
            cfg.HELION_EXP_F_MERGE_LO, cfg.HELION_EXP_F_MERGE_HI,
            cfg.HELION_F_MERGE_NOMINAL,
            cfg.HELION_POLARIS_F_MERGE_LO, cfg.HELION_POLARIS_F_MERGE_HI, "—",
        ),
        "compression_hold": SliderSpec(
            "compression_hold", "Compression hold t_hold",
            cfg.HELION_EXP_T_HOLD_LO, cfg.HELION_EXP_T_HOLD_HI,
            cfg.HELION_T_HOLD_NOMINAL,
            cfg.HELION_POLARIS_T_HOLD_LO, cfg.HELION_POLARIS_T_HOLD_HI, "s",
        ),
    }


def _experimental_exposed() -> dict[str, ConstantSpec]:
    """Mode 2 only: the three §2d constants unlocked as bounded sliders (§7 disclaimer)."""
    return {
        "eta_DEC": ConstantSpec(
            "eta_DEC", "Direct-conversion efficiency η_DEC",
            float(cfg.HELION_ETA_DEC),
            cfg.HELION_EXP_ETA_DEC_LO, cfg.HELION_EXP_ETA_DEC_HI,
            cfg.HELION_EXP_ETA_DEC_DEFAULT,
            favorable="high",
            limit_label="thermodynamic / direct-EM-conversion ceiling",
            unit="—",
        ),
        "E_cap": ConstantSpec(
            "E_cap", "Capacitor energy/pulse E_cap",
            float(cfg.HELION_E_CAP),
            cfg.HELION_EXP_E_CAP_LO, cfg.HELION_EXP_E_CAP_HI,
            cfg.HELION_EXP_E_CAP_DEFAULT,
            favorable="low",
            limit_label="aggressive capacitor-bank engineering floor",
            unit="J",
        ),
        "r_w": ConstantSpec(
            "r_w", "Wall / coil radius r_w",
            float(cfg.HELION_R_W),
            cfg.HELION_EXP_R_W_LO, cfg.HELION_EXP_R_W_HI,
            cfg.HELION_EXP_R_W_DEFAULT,
            favorable="none",
            limit_label="plausible device-geometry range",
            unit="m",
        ),
    }


POLARIS: ModeProfile = ModeProfile(
    key="polaris",
    name="Polaris (D-He³)",
    summary=(
        "Faithful Polaris-class device model. The five §2b sliders are bounded to "
        "the published/realistic envelope (§8) and η_DEC, E_cap, r_w, T_preheat are "
        "locked to device-rated values (§2d). Net power (Q_eng < 1) is the expected, "
        "honest outcome across the entire realistic envelope."
    ),
    sliders=_polaris_sliders(),
    locked_constants=dict(_LOCKED),
)

EXPERIMENTAL: ModeProfile = ModeProfile(
    key="experimental",
    name="Experimental",
    summary=(
        "Identical physics with extended slider ranges and three normally-locked §2d "
        "constants (η_DEC, E_cap, r_w) exposed within plausible-engineering bounds. "
        "Explore what reaching Q_eng > 1 requires. Results are exploratory, NOT "
        "predictions about the real device (§7)."
    ),
    sliders=_experimental_sliders(),
    locked_constants=dict(_LOCKED),
    exposed_constants=_experimental_exposed(),
)

# Phase 7 naming: the live UI now speaks in Faithful / Exploration terms.
# Keep the legacy profile objects as aliases so older tests/imports do not break while
# the narrative layer and new tests use the product vocabulary.
FAITHFUL: ModeProfile = POLARIS
EXPLORATION: ModeProfile = EXPERIMENTAL

# ---------------------------------------------------------------------------
# ORION-CLASS PROJECTION — Helion 8th-gen commercial device (mechanism-identical)
# ---------------------------------------------------------------------------
# Orion is Polaris SCALED (research pass): same FRC formation → merge → adiabatic
# compression → expansion → Faraday-induction recovery chain, so the full [H-n] set
# applies UNMODIFIED. An Orion profile is a RE-PARAMETERIZATION, not new physics — the
# SAME single engine fed the scaled §2d device constants (r_w, E_cap) from config's
# ORION_* block. Like POLARIS/EXPERIMENTAL, it carries ZERO physics; no Orion-specific
# equation, codepath, or state-vector index exists.
#
# Larger r_w is the lever by which Orion's scale enters the physics: r_w flows through
# effective_constants → run_mode_a → initial_state / run_single_pulse, entering the
# [H-2] average-β and [H-4] pressure balance, which move r_s and the [H-11] confinement
# trajectory. That r_w moves the state vector is already proven for the shared engine by
# tests/helion/test_constant_threading.py::test_changing_r_w_moves_trajectory.
#
# η_DEC is deliberately NOT given an Orion value: it stays the shared proprietary
# placeholder HELION_ETA_DEC that the user η_direct slider / L1 η_recover lever overrides
# (CLAUDE.md §5.7; the config ORION_* block defines no Orion η_direct by design).
#
# "twice the size of Polaris" is public but AMBIGUOUS (length vs volume). Both
# interpretations are carried as SELECTABLE profiles (never a hardcoded pick); the toggle
# chooses which ORION_* (r_w, E_cap) pair the locked constant set resolves to.


@dataclass(frozen=True)
class OrionSizeInterp:
    """One resolution of Helion's ambiguous 'twice the size of Polaris' statement.

    Carries the scaled §2d device constants for that interpretation (config ORION_*):
    r_w drives the trajectory via [H-2]/[H-4]; E_cap feeds the Q_eng budget downstream.
    """

    key: str
    label: str
    r_w: float       # scaled wall/coil radius [m] — config ORION_R_W_*
    E_cap: float     # volume-scaled capacitor energy/pulse [J] — config ORION_E_CAP_*


# The size-interpretation toggle (user-selectable; not hardcoded). Values come straight
# from config's ORION_* block — no literals here.
ORION_SIZE_INTERPRETATIONS: dict[str, OrionSizeInterp] = {
    "linear_2x": OrionSizeInterp(
        "linear_2x", "length ×2 (self-similar → volume ×8)",
        float(cfg.ORION_R_W_LINEAR_2X), float(cfg.ORION_E_CAP_LINEAR_2X_J),
    ),
    "volume_2x": OrionSizeInterp(
        "volume_2x", "volume ×2 (→ linear ×1.26)",
        float(cfg.ORION_R_W_VOL_2X), float(cfg.ORION_E_CAP_VOL_2X_J),
    ),
}
ORION_SIZE_KEYS: tuple[str, ...] = tuple(ORION_SIZE_INTERPRETATIONS)


def _orion_locked(interp: OrionSizeInterp) -> dict[str, float]:
    """§2d locked constants for an Orion projection.

    Starts from the shared Polaris-class ``_LOCKED`` device constants and replaces only
    r_w and E_cap with the scaled ORION_* values for ``interp``. eta_DEC and T_preheat
    stay at their Polaris-shared placeholders — η_DEC is owned by the user slider / L1
    lever, never given an Orion number (CLAUDE.md §5.7).
    """
    locked = dict(_LOCKED)
    locked["r_w"] = float(interp.r_w)
    locked["E_cap"] = float(interp.E_cap)
    return locked


def make_orion_profile(size_interp: str) -> ModeProfile:
    """Build the Orion-class projection profile for one size interpretation.

    Faithful (no exposed constants → strict §2b envelope): the §2b sliders reuse the
    published Polaris envelope (mechanism-identical device) and the §2d constants are
    LOCKED to the scaled Orion values. Choosing between the two size interpretations is a
    user toggle over the registered ``orion_*`` profiles, never a hardcoded choice.

    Args:
        size_interp: one of ORION_SIZE_KEYS ("linear_2x" | "volume_2x").
    Returns:
        A ModeProfile that runs the single engine with scaled r_w / E_cap.
    """
    try:
        interp = ORION_SIZE_INTERPRETATIONS[size_interp]
    except KeyError as exc:
        raise KeyError(
            f"Unknown Orion size interpretation {size_interp!r}; "
            f"known: {', '.join(ORION_SIZE_KEYS)}"
        ) from exc
    return ModeProfile(
        key=f"orion_{interp.key}",
        name=f"Orion-Class Projection — {interp.label}",
        summary=(
            "Hypothetical Helion Orion (8th-gen commercial) projection: Polaris physics "
            "SCALED, not rewritten — the same single engine fed the scaled device "
            "constants r_w and E_cap from config's ORION_* block (all [H-n] equations "
            f"unmodified). '{interp.label}' resolves Helion's ambiguous 'twice the size "
            "of Polaris' statement. η_DEC is unmodeled/proprietary (user slider). This is "
            "an exploratory projection, NOT a prediction about the real device (§7)."
        ),
        sliders=_polaris_sliders(),
        locked_constants=_orion_locked(interp),
    )


ORION_LINEAR_2X: ModeProfile = make_orion_profile("linear_2x")
ORION_VOLUME_2X: ModeProfile = make_orion_profile("volume_2x")


PROFILES: dict[str, ModeProfile] = {
    POLARIS.key: POLARIS,
    EXPERIMENTAL.key: EXPERIMENTAL,
    "faithful": FAITHFUL,
    "exploration": EXPLORATION,
    ORION_LINEAR_2X.key: ORION_LINEAR_2X,
    ORION_VOLUME_2X.key: ORION_VOLUME_2X,
}
PROFILE_KEYS: tuple[str, ...] = tuple(PROFILES)


def get_profile(key: str) -> ModeProfile:
    """Return a fidelity profile by key."""
    try:
        return PROFILES[key]
    except KeyError as exc:
        raise KeyError(f"Unknown ModeProfile {key!r}; known: {', '.join(PROFILE_KEYS)}") from exc


def effective_constants(
    profile: ModeProfile,
    overrides: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Resolve the §2d constants {r_w, E_cap, eta_DEC, T_preheat} for ``profile``.

    Starts from the profile's locked values, applies each exposed constant's
    Experimental *default* (the handoff state the ghost marker previews), then
    applies any explicit ``overrides`` (e.g. live Mode-2 slider values).

    Args:
        profile:   fidelity profile.
        overrides: explicit constant values, keyed by CONSTANT_KEYS.
    Returns:
        dict with every CONSTANT_KEYS entry resolved to a float.
    """
    resolved: dict[str, float] = {k: float(v) for k, v in profile.locked_constants.items()}
    for key, spec in profile.exposed_constants.items():
        resolved[key] = float(spec.default)
    if overrides:
        for key, val in overrides.items():
            if key not in CONSTANT_KEYS:
                raise KeyError(f"Unknown constant override {key!r}; known: {CONSTANT_KEYS}")
            resolved[key] = float(val)
    return resolved


def effective_levers(
    profile: ModeProfile,
    overrides: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """Resolve §3.2 levers {eta_recover, f_rep, ti_te_ratio, breeding_enabled, eta_circuit}.

    Starts from the profile's ``levers`` (Faithful defaults on both profiles, so an
    un-overridden Exploration run equals Faithful), then applies any explicit
    ``overrides`` (e.g. live Exploration lever sliders). Carrying the resolved levers
    on the run result lets them ride the *existing* input path into the engine: L1
    ``eta_recover`` reaches the single [H-15] recovery term; L2 ``f_rep`` reaches the
    average-power accounting only; L3 ``ti_te_ratio`` reaches the [H-9] burn-hold
    override in ``run_single_pulse`` (inactive at floor → Faithful unchanged);
    ``eta_circuit`` reaches the resonant vacuum-field recovery term in
    ``cycle_budget_for``. It defaults to 0.0 (un-touched run == Faithful) but is honored
    on ALL profiles when supplied — see the SPEC DEPARTURE note in the body (project
    owner: circuit recovery drives net-energy gain, so the Polaris slider is live).

    Args:
        profile:   fidelity profile.
        overrides: explicit lever values, keyed by LEVER_KEYS.
    Returns:
        dict with every LEVER_KEYS entry resolved.
    """
    lv = profile.levers
    resolved: dict[str, float] = {
        "eta_recover": float(lv.eta_recover),
        "f_rep": float(lv.f_rep),
        "ti_te_ratio": float(lv.ti_te_ratio),
        "breeding_enabled": bool(lv.breeding_enabled),
        "eta_circuit": float(cfg.ETA_CIRCUIT_DEFAULT),
    }
    if overrides:
        for key, val in overrides.items():
            if key not in LEVER_KEYS:
                raise KeyError(f"Unknown lever override {key!r}; known: {LEVER_KEYS}")
            resolved[key] = bool(val) if key == "breeding_enabled" else float(val)
    # η_circuit ([H-15] §3.9 engineering circuit-recovery lever). It defaults to
    # ETA_CIRCUIT_DEFAULT (0.0), so an un-touched run stays byte-identical to Faithful;
    # when a slider/override supplies a value it now takes effect on EVERY profile,
    # clamped to [FLOOR, MAX].
    #
    # PRODUCT DECISION / SPEC DEPARTURE: FaithfulHelionSpec.md §3.9 pins η_circuit = 0 for
    # Polaris/Faithful as "non-negotiable" (vacuum-field transparency shown but NOT credited
    # as recovery). Per project owner, resonant circuit recovery is the physical basis of
    # net-energy gain, so the Polaris slider must drive the sim — the lock is intentionally
    # lifted here. (Future: may re-pin Polaris to a fixed demonstrated value, e.g. ~0.90.)
    # Clamp to the SLIDER bound (0.975), not the S10 demonstrated ceiling (0.95): the
    # Exploration slider is allowed a hair past what Helion has publicly demonstrated, and
    # the "beyond demonstrated ceiling" messaging (ETA_CIRCUIT_MAX) stays honest about it.
    resolved["eta_circuit"] = min(
        max(float(resolved["eta_circuit"]), float(cfg.ETA_CIRCUIT_FLOOR)),
        float(cfg.ETA_CIRCUIT_SLIDER_MAX),
    )
    return resolved


def validate_against_profile(
    profile: ModeProfile,
    params: SinglePulseParams,
    *,
    strict: bool = True,
) -> list[str]:
    """Profile-keyed §2b envelope check — a real validation step, not a UI bound.

    POLARIS: the slider range equals the published envelope, so any value outside
    it is an envelope violation. With ``strict`` this raises ``EnvelopeViolation``,
    so a Polaris run fed out-of-envelope values programmatically is rejected — never
    silently accepted.

    EXPERIMENTAL: values inside the extended range but beyond the published Polaris
    envelope are returned as "beyond published envelope" warning strings (not errors).

    Args:
        profile: active fidelity profile.
        params:  the §2b slider bundle to check.
        strict:  if True, raise on a hard range violation; else collect as a message.
    Returns:
        list of warning strings (empty when everything is inside the envelope).
    Raises:
        EnvelopeViolation: if strict and a value falls outside the profile range.
    """
    messages: list[str] = []
    for key, spec in profile.sliders.items():
        value = float(getattr(params, key))
        if not spec.in_range(value):
            msg = (
                f"{spec.label} = {value:g} {spec.unit} outside {profile.name} "
                f"range [{spec.lo:g}, {spec.hi:g}] {spec.unit}"
            )
            if strict:
                raise EnvelopeViolation(msg)
            messages.append(msg)
        elif spec.beyond_envelope(value):
            messages.append(
                f"{spec.label} = {value:g} {spec.unit} beyond published envelope "
                f"[{spec.envelope_lo:g}, {spec.envelope_hi:g}] {spec.unit} (§8)"
            )
    return messages
