# ui/layout.py — Dashboard shell: header, KPI strip, theoretical limits.

from __future__ import annotations


import streamlit as st

from config import (
    DNBR_LIMIT,
    FUEL_CENTERLINE_TEMP_LIMIT_C,
    FUEL_MELT_TEMP_C,
    K_EFF_TRIP,
    PORV_SETPOINT_PSIA,
    REACTOR_TRIP_SETPOINT_PSIA,
    SHUTDOWN_MARGIN_MIN_PCM,
    T_FUEL_REF,
)
from models.pwr import efficiency as eff_model
from ui.theme import inject_dark_theme


def _pwr_limit_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """PWR theoretical limits grouped by topic (physics.constants / config)."""
    eta_c = eff_model.carnot_efficiency() * 100.0
    return [
        (
            "Cycle & Efficiency",
            [
                ("Carnot Efficiency", f"{eta_c:.1f}%"),
            ],
        ),
        (
            "Thermal & Fuel",
            [
                ("Fuel Centerline Limit", f"{FUEL_CENTERLINE_TEMP_LIMIT_C:.0f} °C"),
                ("Fuel Melt", f"{FUEL_MELT_TEMP_C:.0f} °C"),
                ("Doppler T_ref (cold)", f"{T_FUEL_REF:.0f} °C"),
            ],
        ),
        (
            "Safety & CHF",
            [
                ("DNBR Limit", f"{DNBR_LIMIT:.2f} [-]"),
                ("k_eff Trip Setpoint", f"{K_EFF_TRIP:.3f} [-]"),
                ("Shutdown Margin Minimum", f"{SHUTDOWN_MARGIN_MIN_PCM:.0f} pcm"),
            ],
        ),
        (
            "Pressure & Protection",
            [
                ("PORV setpoint", f"{PORV_SETPOINT_PSIA:.0f} psia"),
                ("Reactor Trip Pressure", f"{REACTOR_TRIP_SETPOINT_PSIA:.0f} psia"),
            ],
        ),
    ]


def _count_limit_rows(groups: list[tuple[str, list[tuple[str, str]]]]) -> int:
    return sum(len(rows) for _, rows in groups)


def _render_limits_panel(
    groups: list[tuple[str, list[tuple[str, str]]]],
    *,
    expander_label: str,
    key: str,
) -> None:
    """Grouped theoretical limits inside a collapsed expander."""
    # Streamlit ≤1.54 expander has no `key=` — label uniqueness is enough here.
    _ = key
    with st.expander(expander_label, expanded=False):
        parts: list[str] = []
        for group_title, rows in groups:
            parts.append(f'<div class="limit-group"><div class="limit-group-title">{group_title}</div>')
            for label, value in rows:
                parts.append(
                    f'<div class="limit-line">'
                    f'<span class="limit-label">{label}:</span> '
                    f'<span class="limit-value">{value}</span>'
                    f"</div>"
                )
            parts.append("</div>")
        parts.append(
            '<p style="font-size:0.68rem;color:#7a8fa6;margin:0.5rem 0 0;line-height:1.35;">'
            "Design and safety reference values — not live simulation outputs.</p>"
        )
        st.markdown("".join(parts), unsafe_allow_html=True)


def render_theoretical_limits_pwr(*, key_suffix: str = "pwr") -> None:
    """Static PWR theoretical limits in a grouped, collapsible panel."""
    groups = _pwr_limit_groups()
    n = _count_limit_rows(groups)
    _render_limits_panel(
        groups,
        expander_label=f"⚠ Theoretical Limits ({n})",
        key=f"limits_{key_suffix}",
    )


def _helion_limit_groups() -> list[tuple[str, list[tuple[str, str]]]]:
    """Helion FRC design limits from config.py (illustrative, not proprietary)."""
    from config import (
        DPA_COIL_LIMIT,
        HELION_B_MAX_T,
        HELION_T_BURN_KEV,
        HELION_Z_EFF_0,
    )
    from physics.helion.reactivity import sigma_v_dhe3

    sv_dhe3_100_keV = sigma_v_dhe3(100.0)

    return [
        (
            "Plasma & Compression",
            [
                ("Design burn temperature", f"{HELION_T_BURN_KEV:.0f} keV"),
                ("Peak magnet field (β=1 limit)", f"{HELION_B_MAX_T:.0f} T"),
                ("Initial Z_eff (50/50 D–He³)", f"{HELION_Z_EFF_0:.2f} [-]"),
            ],
        ),
        (
            "Reactivity & Fuel",
            [
                ("D–He³ reactivity @ 100 keV", f"{sv_dhe3_100_keV:.2e} cm³/s"),
                ("Fuel mix", "50/50 D–He³ (fixed)"),
                ("Model type", "Point model"),
            ],
        ),
        (
            "Materials",
            [
                ("First-wall DPA limit", f"{DPA_COIL_LIMIT:.0f} dpa"),
                ("Instability / MHD modes", "Not modeled"),
            ],
        ),
    ]


def render_theoretical_limits_helion(*, key_suffix: str = "helion") -> None:
    """Static Helion theoretical limits in a grouped, collapsible panel."""
    groups = _helion_limit_groups()
    n = _count_limit_rows(groups)
    _render_limits_panel(
        groups,
        expander_label=f"⚠ Theoretical Limits ({n})",
        key=f"limits_{key_suffix}",
    )


def render_side_reference_panels(reactor: str, section: str) -> None:
    """Theoretical limits only — assumptions live on the homepage."""
    inject_dark_theme()
    key_suffix = f"{reactor}_{section}".lower().replace(" ", "_")
    tag = "Helion" if reactor.upper().startswith("HELION") or reactor == "Helion" else "PWR"
    if tag == "Helion":
        render_theoretical_limits_helion(key_suffix=key_suffix)
    else:
        render_theoretical_limits_pwr(key_suffix=key_suffix)


