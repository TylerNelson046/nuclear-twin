"""Generate docs/CARD_INVENTORY.md — every card the live app builds, as rendered.

Captures the real ``KPICard`` objects by wrapping ``render_kpi_grid`` while Streamlit AppTest drives
each surface through ``app.py`` (default, scenario, extreme, solo and Compare variants), so the
inventory is production output, not a hand-kept list. For each card it records the *exact* numeric
thresholds (``.10g`` — 1.002004 is never truncated), the kind, the status function that produced the
badge (the factory that built the card), direction + inclusivity, and the strings the card actually
prints (``kl-number`` / ``kl-limit-readout`` from ``_build_card_html``). Informational/performance
cards are not status inputs: warn/trip print as "—", never a fake 0.

``render()`` returns the document text; ``main()`` writes it. ``tests/test_phase_f_cleanup.py``
re-renders it and fails on drift.

Usage: python scripts/card_inventory.py
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

import ui.app_sections  # noqa: E402,F401  (imports every dashboard module)
import ui.kpi_card as kc  # noqa: E402
from conftest import make_app_test  # noqa: E402

_PWR_SCEN = ("scram", "rod_ejection", "lofa", "boron_dilution", "sbo")

# (title, reactor, session_state, widget actions run after the first render)
SURFACES: list[tuple[str, str, dict, list[tuple[str, str]]]] = [
    ("PWR — Live Plant (default)", "PWR", {}, []),
    ("PWR — Snapshot (default)", "PWR", {"pwr_view_mode": "snapshot"}, []),
    *[(f"PWR — Snapshot + scenario `{k}`", "PWR", {"pwr_view_mode": "snapshot"}, [("button", f"btn_scenario_{k}")])
      for k in _PWR_SCEN],
    ("PWR — Snapshot, prompt-supercritical (power 100 %, boron 0 ppm, flow 100 %, rods 0 %)", "PWR",
     {"pwr_view_mode": "snapshot", "power_pct": 100, "pwr_boron_ppm": 0, "coolant_flow_pct": 100,
      "rod_insertion_pct": 0}, []),
    ("PWR — Snapshot, invalid domain (power 100 %, boron 2000 ppm, flow 20 %)", "PWR",
     {"pwr_view_mode": "snapshot", "power_pct": 100, "pwr_boron_ppm": 2000, "coolant_flow_pct": 20,
      "rod_insertion_pct": 0}, []),
    ("PWR — Snapshot, deep-subcritical (power 0 %, boron 2000 ppm, flow 100 %, rods 100 %)", "PWR",
     {"pwr_view_mode": "snapshot", "power_pct": 0, "pwr_boron_ppm": 2000, "coolant_flow_pct": 100,
      "rod_insertion_pct": 100}, []),
    ("MSR — enriched U (default)", "MSR", {}, []),
    ("MSR — thorium (U-233 kinetics)", "MSR", {"msr_fuel_cycle": "THORIUM"}, []),
    ("MSR — Compare cycles (both fuel cycles)", "MSR", {"msr_fuel_cycle": "COMPARE"}, []),
    ("Tokamak — ITER", "Tokamak", {"tok_machine": "ITER"}, []),
    ("Tokamak — SPARC (solo)", "Tokamak", {"tok_machine": "SPARC"}, []),
    ("Tokamak — Compare both", "Tokamak", {"tok_machine": "COMPARE"}, []),
    ("Helion — Mode 1 Run the pulse (default Faithful)", "Helion", {}, []),
]

_captured: list = []
_origins: dict[int, str] = {}
_orig_grid = kc.render_kpi_grid
_orig_post = kc.KPICard.__post_init__


def _post(self) -> None:  # record the factory that built each card (the status function's owner)
    f = sys._getframe(2)
    while f is not None and f.f_code.co_filename.endswith("kpi_card.py") and f.f_code.co_name.startswith("_"):
        f = f.f_back
    _origins[id(self)] = f"{Path(f.f_code.co_filename).stem}.{f.f_code.co_name}" if f else "?"
    _orig_post(self)


def _wrap(cards, *a, **k):
    _captured.extend(cards)
    return _orig_grid(cards, *a, **k)


def _install() -> None:
    kc.KPICard.__post_init__ = _post
    for mod in list(sys.modules.values()):
        if getattr(mod, "render_kpi_grid", None) is _orig_grid:
            mod.render_kpi_grid = _wrap


def _uninstall() -> None:
    kc.KPICard.__post_init__ = _orig_post
    for mod in list(sys.modules.values()):
        if getattr(mod, "render_kpi_grid", None) is _wrap:
            mod.render_kpi_grid = _orig_grid


def _g(v) -> str:
    return "—" if v is None else format(float(v), ".10g")


def _printed(c) -> tuple[str, str]:
    html = kc._build_card_html(c)
    num = re.search(r'class="kl-number[^"]*">([^<]*)<', html)
    lim = re.search(r'class="kl-limit-readout">(.*?)</div>', html, re.S)
    clean = lambda s: " ".join(re.sub(r"<[^>]+>", "", s).split()) if s else "(none)"  # noqa: E731
    return clean(num.group(1) if num else ""), clean(lim.group(1) if lim else "")


def _badge(c) -> str:
    m = re.search(r'class="kl-badge[^"]*">(.*?)</span>', kc._build_card_html(c), re.S)
    return " ".join(re.sub(r"<[^>]+>", "", m.group(1)).split()) if m else "(no badge)"


def _status_rule(c) -> str:
    if c.value_override is not None:
        return f"N/A state (value_override={c.value_override!r}); info badge, not a status"
    if c.kind is not kc.CardKind.SAFETY:
        return "not a status input (informational/performance badge only)"
    if c.status_override is not None:
        return _two_sided_rule(c)
    if c.direction == "lower_is_safer":
        return "plain bar rule (KPICard._status_from_bar): TRIP if v ≥ trip; WARNING if v ≥ warn; else NORMAL"
    return "plain bar rule (KPICard._status_from_bar): TRIP if v ≤ trip; WARNING if v ≤ warn; else NORMAL"


def _rho_bands(to_k: bool) -> str:
    """Exact Decision-3 bands, printed from the production constants (reactivity_status_from_rho_pcm)."""
    t, w, sc, sd = (kc.REACTIVITY_TRIP_PCM, kc.REACTIVITY_WARN_PCM, kc.REACTIVITY_SUBCRITICAL_PCM,
                    kc.REACTIVITY_SHUTDOWN_PCM)
    f = (lambda r: f"{1.0 / (1.0 - r / 1e5):.10g}") if to_k else (lambda r: f"{r:+g} pcm")  # noqa: E731
    v = "k" if to_k else "ρ"
    return (f"two-sided, reactivity_status_from_rho_pcm: TRIP {v} > {f(t)}; WARNING {f(w)} < {v} ≤ {f(t)}; "
            f"NORMAL {f(sc)} ≤ {v} ≤ {f(w)}; SUBCRITICAL {f(sd)} < {v} < {f(sc)}; SHUTDOWN {v} ≤ {f(sd)}"
            + (" (k mapped via ρ=(k−1)/k)" if to_k else ""))


def _two_sided_rule(c) -> str:
    if c.label == "Net Reactivity":
        return _rho_bands(False)
    if c.label == "k-effective":
        return _rho_bands(True)
    return f"status_override set by the factory (not a plain bar rule); label {c.label!r}"


def _bar_ticks(c) -> str:
    """Warn/limit ticks that the margin bar draws on non-status cards (they never set the badge)."""
    if c.kind is kc.CardKind.SAFETY or not c.show_margin_bar or c.value_override is not None:
        return "—"
    w, l = float(c.warning_threshold), float(c.limit)
    if w == 0.0 and l == 0.0:
        return "—"
    unit = f" {c.unit}" if c.unit else ""
    lim = f"limit tick {_g(l)}{unit}" if l != 0.0 else "limit tick at the bar origin (0)"
    wrn = f"warn tick {_g(w)}{unit}" if w != 0.0 else "warn tick at the bar origin (0)"
    return f"bar ticks only (non-status): {wrn}; {lim}"


def _row(c) -> str:
    num, lim = _printed(c)
    safety = c.kind is kc.CardKind.SAFETY
    warn, trip = (_g(c.warning_threshold), _g(c.limit)) if safety else ("—", "—")
    role = c.limit_display_label if c.limit_display_label is not None else "limit"
    printed_role = f"{role} {_g(c.limit_display if c.limit_display is not None else c.limit)}" if safety else "—"
    desc = " ".join(str(c.description).split())[:90].replace("|", "/")
    return (f"| {c.label} | {c.kind.name.lower()} | {num} {c.unit} | {_badge(c)} | "
            f"{_origins.get(id(c), '?')} | {c.direction.replace('_', ' ')} | {_status_rule(c)} | "
            f"{warn} | {trip} | {role if safety else '—'} | {lim} | {_bar_ticks(c)} | {desc} |")


_HEAD = ("| Card | Kind | Printed value | Badge as rendered | Built by (status source) | Direction | Status rule | "
         "Warn (exact) | Trip/limit (exact) | Threshold role | Printed threshold line | Bar ticks on non-status cards | Description |")
_SEP = "|---|---|---|---|---|---|---|---|---|---|---|---|---|"


def _run(reactor: str, state: dict, actions: list[tuple[str, str]]):
    _captured.clear()
    _origins.clear()
    at = make_app_test(default_timeout=300)
    at.session_state["app_view"] = reactor
    at.session_state["active_reactor"] = reactor
    at.session_state["scenario_cache"] = {}
    for k, v in state.items():
        at.session_state[k] = v
    _install()
    at.run()
    if actions:
        _captured.clear()  # keep only the post-action render, not default + scenario cards together
        _origins.clear()
    for kind, key in actions:
        getattr(at, kind)(key=key).click().run()
    return at


_HELION_Q = {
    "Q sci (fusion ÷ heating)": "[H-17] Q_sci = fusion power / plasma heating (Faithful ledger)",
    "Fusion shortfall vs breakeven": "1 / Q_sci (derived from [H-17]); ~N× short of Q_sci = 1",
    "Q eng (recovered ÷ input)": "[H-15] Q_eng = recovered energy / E_cap (Faithful ledger, η_circuit = 0)",
    # Phase G.5 Mode 2 readout (ui.helion_pulse_lab)
    "IF · live Q_eng": "conditional Q_eng at current Mode 2 dials — not a model prediction",
    "Combined ceiling": "gap method — five dials at most favorable; exact computed Q_eng",
    "Distance to breakeven": "max(0, 1 − live Q_eng)",
}


def _helion_metric_row(m, *, eq: dict, disp: dict) -> str:
    key = disp.get(m.label)
    if key is not None:
        return (f"| {m.label} | informational readout (st.metric) | {m.value} | {eq.get(key, '—')} | "
                "none — no status, no limit, no warn/trip (value + unit only) |")
    if m.label in _HELION_Q:
        return (f"| {m.label} | informational readout (st.metric, helion_sections / pulse_lab) | {m.value} | "
                f"{_HELION_Q[m.label]} | none for the value; Q_sci = 1 / Q_eng = 1 are reference lines "
                "(breakeven / net power), not limits or trips |")
    if "ΔQ eng" in m.label or m.label.startswith("IF ·"):
        return (f"| {m.label} | conditional counterfactual (Mode 2 / Exploration) | {m.value} | "
                "Phase G.5 Mode 2 dials on the same engine | "
                "reference only: net-power line Q_eng = 1 (ui.helion_gap.NET_POWER_Q_ENG); not a limit |")
    return f"| {m.label} | UNCLASSIFIED | {m.value} | — | — |"


def helion_contract_rows() -> list[str]:
    """Helion readouts: Mode 1 record metrics + Mode 2 live metrics + Mode 1 KPICards."""
    from ui import helion_panel as hp
    from ui.helion_pulse_lab import MODE_GAP

    eq = dict(hp.KPI_EQUATION_MAP)
    disp = {v[0]: k for k, v in hp.HELION_KPI_DISPLAY_BY_KEY.items()}
    rows: list[str] = []

    at1 = _run("Helion", {}, [])
    mode1_metrics = list(at1.metric)
    mode1_cards = list(_captured)
    if not mode1_cards:
        rows.append(
            "| Mode 1 Pulse Lab KPICards | generator could not capture render_kpi_grid cards "
            "on the Helion Mode 1 surface | — | — | — |"
        )
    else:
        for c in mode1_cards:
            num, _lim = _printed(c)
            rows.append(
                f"| {c.label} | Mode 1 KPICard ({c.kind.name.lower()}) | {num} {c.unit} | "
                f"ui.helion_pulse_lab._mode1_kpi_cards | none for the value; "
                "Q_eng card uses breakeven reference 1, not a safety trip |"
            )
    for m in mode1_metrics:
        rows.append(_helion_metric_row(m, eq=eq, disp=disp))

    at2 = _run("Helion", {"helion_lab_mode": MODE_GAP}, [])
    mode2_only = [m for m in at2.metric if m.label in _HELION_Q or str(m.label).startswith("IF ·")]
    if not mode2_only:
        rows.append(
            "| Mode 2 Pulse Lab metrics | generator could not see Mode 2 st.metric readouts "
            "on the Helion Mode 2 surface | — | — | — |"
        )
    else:
        for m in mode2_only:
            rows.append(_helion_metric_row(m, eq=eq, disp=disp))
    return rows


def render() -> str:
    try:
        return _render()
    finally:
        _uninstall()


def _render() -> str:
    out = [
        "# CARD_INVENTORY.md — every card as rendered (generated)",
        "",
        "Generated by `scripts/card_inventory.py` from the production `KPICard` objects; a drift test",
        "(`tests/test_phase_f_cleanup.py`) re-renders this file and fails if it differs. Thresholds are exact",
        "(`.10g`); `—` means the card is not a status input (informational/performance) — never a fake 0.",
        "Plain safety cards use `KPICard._status_from_bar` (stated per row: lower-is-safer trips at v ≥ trip, warns at v ≥ warn;",
        "higher-is-safer trips at v ≤ trip, warns at v ≤ warn). Net-ρ / k_eff are NOT plain: their *Status rule* column prints",
        "the exact two-sided bands and inclusivity (e.g. 497.5 pcm is WARNING, +200 is NORMAL, −1000 is SHUTDOWN).",
        "Performance/informational cards never set a status; where the margin bar still draws warn/limit ticks",
        "(e.g. MSR thermal power) they are listed in *Bar ticks on non-status cards*.",
        "Scenario surfaces list only the cards rendered *after* the scenario button click.",
        "",
    ]
    n_cards = 0
    for title, reactor, state, actions in SURFACES:
        at = _run(reactor, state, actions)
        assert not at.exception, (title, [str(e)[:200] for e in at.exception])
        out += [f"## {title}", "", _HEAD, _SEP]
        seen: list[str] = []
        for c in _captured:
            r = _row(c)
            if r not in seen:  # only exact-duplicate rows (an identical card rendered twice) collapse
                seen.append(r)
        if not seen:
            banner = " ".join(str(w.value) for w in at.warning)[:140]
            assert banner, f"{title}: no cards and no banner — surface is silently empty"
            out.append("| _no KPICards: the surface renders the invalid-domain banner instead_ | | | | | | "
                       f"| | | | {banner.replace('|', '/')} | |")
        out += seen + [""]
        n_cards += len(seen)
    from ui.reactor_cards import REACTORS

    out += ["## Homepage — reactor cards (whole card is one navigation button, not KPICards)", "",
            "| Card | One line | Click target | Value/status/threshold |", "|---|---|---|---|"]
    for k, info in REACTORS.items():
        out.append(f"| {info['name']} | {' '.join(str(info['line']).split())} | `home_open_{k}` (whole card) | "
                   "none — static text; no status, no limit |")
    out += ["", "## Helion — Mode 1 KPICards + record `st.metric` + Mode 2 readout metrics", "",
            "Mode 1 playhead cards are `KPICard`s (`render_kpi_grid`). Mode 2 live Q / combined / "
            "distance are `st.metric`. Record ledger metrics remain `st.metric`. If a surface "
            "cannot be captured, the table says so explicitly rather than omitting it.", "",
            "| Metric | Kind | Value (default Faithful pulse) | Source equation | Threshold |", "|---|---|---|---|---|"]
    out += helion_contract_rows() + [""]
    from ui.layout import _helion_limit_groups, _pwr_limit_groups

    for name, groups in (("PWR", _pwr_limit_groups()), ("Helion", _helion_limit_groups())):
        out += [f"## Theoretical Limits panel — {name} (name → value/source text as rendered)", ""]
        for gtitle, rows in groups:
            out.append(f"**{gtitle}**")
            out += [f"- {a} → {' '.join(str(b).split())[:140]}" for a, b in rows]
            out.append("")
    from ui.reactor_comparison import build_comparison, cascade_rows, design_point_rows

    profs = build_comparison()
    for title, rows in (("Compare — design-point rows", design_point_rows(profs)),
                        ("Compare — cascade (primary power → grid)", cascade_rows(profs))):
        out += [f"## {title} (row label → per-family text: " + " · ".join(p.key for p in profs) + ")", ""]
        for label, cells in rows:
            out.append("- " + label + " → " + " · ".join(" ".join(re.sub(r"<[^>]+>", " ", str(c)).split())
                                                         for c in cells))
        out.append("")
    out.append(f"_Total KPICard rows across surfaces: {n_cards}._")
    return "\n".join(out) + "\n"


def main() -> None:
    text = render()
    (REPO / "docs" / "CARD_INVENTORY.md").write_text(text, encoding="utf-8")
    print("wrote docs/CARD_INVENTORY.md", sum(1 for ln in text.splitlines() if ln.startswith("| ")), "table rows")


if __name__ == "__main__":
    main()
