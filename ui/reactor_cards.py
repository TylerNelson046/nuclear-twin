# ui/reactor_cards.py — Homepage reactor cards: family name + one line each.

from __future__ import annotations


from physics import constants as PC

REACTORS = {
    "PWR": {
        "name": "Pressurized Water Reactor",
        "line": (
            f"Run a {PC.rated_thermal_power_MWth:,.0f} MWth pressurized-water reactor live — "
            "rods, boron, pumps, SCRAM, even a leak."
        ),
    },
    "MSR": {
        "name": "Molten Salt Reactor",
        "line": (
            "Liquid-fuel reactor where the fuel itself circulates — xenon off-gassing, "
            "online refueling, thorium option."
        ),
    },
    "Tokamak": {
        "name": "Tokamak (Magnetic Fusion)",
        "line": "ITER and SPARC side by side — 0D power balance, confinement scaling, POPCON.",
    },
    "Helion": {
        "name": "Field-Reversed Configuration",
        "line": "Fire one Helion-class fusion pulse — then see what it would take to break even.",
    },
}
