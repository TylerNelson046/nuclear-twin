# ui/slider_help.py — slider wrapper that always discloses range and step (Phase F, F5).
#
# Streamlit natively prints the min/max at the track ends and the value in the thumb, but not
# the step size and not the unit of an unlabeled number. Every slider in the app goes through
# ``ranged_slider`` so its tooltip always ends with "Range a–b <unit> · step s". No physics.

from __future__ import annotations

import re
from typing import Any

import streamlit as st

_UNIT_RE = re.compile(r"\[([^\]]+)\]")


def _fmt(x: float) -> str:
    """Compact number format for the range/step note (no trailing zeros)."""
    return f"{float(x):.6g}"


def slider_note(label: str, min_value: Any, max_value: Any, value: Any, step: Any) -> str:
    """Return ``"Range lo–hi [unit] · step s"`` for a slider's tooltip.

    Args:
        label: slider label; a trailing ``[unit]`` token supplies the unit.
        min_value, max_value: slider bounds (display units).
        value: default value (used only to infer Streamlit's default step).
        step: explicit step or ``None`` (Streamlit default: 1 for ints, 0.01 for floats).
    """
    if step is None:
        all_int = all(isinstance(v, int) and not isinstance(v, bool) for v in (min_value, max_value, value))
        step = 1 if all_int else 0.01
    m = _UNIT_RE.search(label)
    unit = f" {m.group(0)}" if m and m.group(1).strip() not in {"—", "-"} else ""
    return f"Range {_fmt(min_value)}–{_fmt(max_value)}{unit} · step {_fmt(step)}"


def ranged_slider(
    label: str,
    min_value: Any = None,
    max_value: Any = None,
    value: Any = None,
    step: Any = None,
    *args: Any,
    help: str | None = None,
    **kwargs: Any,
) -> Any:
    """``st.slider`` whose tooltip always states range, unit and step."""
    note = slider_note(label, min_value, max_value, value, step)
    full_help = f"{help}\n\n*{note}*" if help else f"*{note}*"
    return st.slider(label, min_value, max_value, value, step, *args, help=full_help, **kwargs)
