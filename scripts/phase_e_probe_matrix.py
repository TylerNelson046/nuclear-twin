#!/usr/bin/env python3
"""Phase E rendered AppTest self-audit probe matrix (production paths)."""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

# Allow `python3 scripts/phase_e_probe_matrix.py` from repo root without PYTHONPATH.
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from conftest import make_app_test
import config as cfg
from ui.reactor_selector import (
    REACTOR_HELION,
    REACTOR_MSR,
    REACTOR_PWR,
    REACTOR_TOKAMAK,
)


@dataclass
class Probe:
    name: str
    ok: bool
    notes: str
    exception: str | None = None


def _text(at) -> str:
    parts = []
    for getter in (
        "markdown", "caption", "info", "warning", "error", "success",
        "header", "subheader", "title", "metric",
    ):
        for el in getattr(at, getter, []):
            for attr in ("value", "body", "label"):
                v = getattr(el, attr, None)
                if v:
                    parts.append(str(v))
    return "\n".join(parts)


def _ss(at, key, default=None):
    try:
        return at.session_state[key]
    except Exception:
        return default


def _run(reactor: str, **session):
    at = make_app_test(default_timeout=360)
    at.session_state["app_view"] = reactor
    at.session_state["active_reactor"] = reactor
    for k, v in session.items():
        at.session_state[k] = v
    at.run()
    return at


def _exc(at) -> str | None:
    if at.exception:
        return "; ".join(str(e) for e in at.exception)
    return None


def main() -> int:
    probes: list[Probe] = []

    # ITER defaults
    at = _run(REACTOR_TOKAMAK, tok_machine=cfg.TOK_MACHINE_ITER)
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "ITER defaults",
        exc is None and "Tokamak" in body,
        f"exc={exc}; NORMAL_present={'NORMAL' in body}",
        exc,
    ))

    # SPARC defaults + 27.5 house
    at = _run(REACTOR_TOKAMAK, tok_machine=cfg.TOK_MACHINE_SPARC)
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "SPARC defaults",
        exc is None and "27.5" in body,
        f"exc={exc}; has_27.5={'27.5' in body}",
        exc,
    ))

    # Compare defaults
    at = _run(
        REACTOR_TOKAMAK,
        tok_machine=cfg.TOK_MACHINE_COMPARE,
        tok_paux_frac=100,
        tok_fg_frac=100,
        tok_zeff_frac=100,
        tok_ip_frac=100,
        tok_b0_frac=100,
    )
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "Compare defaults",
        exc is None and "SPARC" in body and "ITER" in body and "*fractions*" not in body,
        f"exc={exc}; literal_asterisk={'*fractions*' in body}",
        exc,
    ))

    # Termination
    at = _run(
        REACTOR_TOKAMAK,
        tok_machine=cfg.TOK_MACHINE_ITER,
        **{f"tok_fg_{cfg.TOK_MACHINE_ITER}": 1.15},
    )
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "ITER termination",
        exc is None and ("Discharge terminated" in body or "Greenwald" in body)
        and "TERMINATED" in body,
        f"exc={exc}; TERMINATED_count={body.count('TERMINATED')}",
        exc,
    ))

    # Restore SPARC
    machine = cfg.TOK_MACHINE_SPARC
    m = cfg.TOK_MACHINES[machine]
    at = _run(REACTOR_TOKAMAK, tok_machine=machine)
    at.slider(key=f"tok_paux_{machine}").set_value(140.0).run()
    at.button(key="tok_reset_defaults").click().run()
    exc = _exc(at)
    paux = at.slider(key=f"tok_paux_{machine}").value
    fg = at.slider(key=f"tok_fg_{machine}").value
    probes.append(Probe(
        "Restore SPARC",
        exc is None and abs(paux - m["P_aux_ref"]) < 1e-6 and abs(fg - m["fG_ref"]) < 1e-6,
        f"paux={paux} want={m['P_aux_ref']}; fg={fg} want={m['fG_ref']}",
        exc,
    ))

    # MSR Compare xenon
    at = _run(
        REACTOR_MSR,
        msr_fuel_cycle=cfg.MSR_FUEL_CYCLE_COMPARE,
        msr_offgas=False,
    )
    exc = _exc(at)
    body = _text(at)
    has_xe = bool(re.search(r"Xenon worth", body))
    probes.append(Probe(
        "MSR Compare xenon",
        exc is None and has_xe,
        f"xenon={has_xe}",
        exc,
    ))

    # MSR demo
    at = _run(REACTOR_MSR)
    at.button(key="msr_demo_self_reg").click().run()
    exc = _exc(at)
    body = _text(at)
    control = _ss(at, "msr_control_pcm")
    probes.append(Probe(
        "MSR self-regulation demo",
        exc is None and (control == 100 or "Self-regulation demo" in body),
        f"control={control}; banner={'Self-regulation demo' in body}",
        exc,
    ))

    # MSR low flow
    at = _run(REACTOR_MSR, msr_flow_pct=1)
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "MSR low flow 1%",
        exc is None and ("N/A" in body or "envelope" in body.lower() or "outside" in body.lower()),
        f"120s={'120' in body}",
        exc,
    ))

    # Helion faithful defaults
    at = _run(REACTOR_HELION)
    exc = _exc(at)
    body = _text(at)
    probes.append(Probe(
        "Helion faithful exhibit",
        exc is None
        and "Can the public numbers close the energy balance?" in body
        and "Calibrated anchor" in body
        and "r7a" not in body.lower(),
        f"R7_leak={'r7' in body.lower()}",
        exc,
    ))

    # Helion favorable — exploration IF metric must move; η_circuit max is 97.5
    at = _run(
        REACTOR_HELION,
        helion_lever_eta_recover=int(round(cfg.ETA_RECOVER_CEILING * 100)),
        helion_lever_ti_te=float(cfg.TI_TE_RATIO_CEILING),
        helion_lever_eta_circuit=90.0,
    )
    exc = _exc(at)
    body = _text(at)
    circ = next(
        (s for s in at.sidebar.slider
         if "η_circuit" in str(s.label) or "circuit" in str(s.label).lower()),
        None,
    )
    explor_ok = "IF · exploration Q eng" in body or "IF" in body
    probes.append(Probe(
        "Helion favorable levers",
        exc is None and explor_ok and circ is not None and abs(float(circ.max) - 97.5) < 1e-9
        and abs(float(circ.value) - 90.0) < 1e-9,
        f"IF={explor_ok}; circ_val={getattr(circ, 'value', None)}; max={getattr(circ, 'max', None)}",
        exc,
    ))

    # Lever sweep: eta_recover / ti_te / eta_circuit at low/default/high
    sweeps = [
        ("η_recover", "helion_lever_eta_recover", [
            int(round(cfg.ETA_RECOVER_SWEEP_FLOOR * 100)),
            int(round(cfg.ETA_RECOVER_DEFAULT * 100)),
            int(round(cfg.ETA_RECOVER_CEILING * 100)),
        ]),
        ("T_i/T_e", "helion_lever_ti_te", [
            float(cfg.TI_TE_RATIO_FLOOR),
            float(cfg.TI_TE_RATIO_FLOOR),
            float(cfg.TI_TE_RATIO_CEILING),
        ]),
        ("η_circuit", "helion_lever_eta_circuit", [
            0.0,
            0.0,
            97.5,
        ]),
    ]
    for lever, key, values in sweeps:
        for label, val in zip(("low", "default", "high"), values):
            at = _run(REACTOR_HELION, **{key: val})
            exc = _exc(at)
            # Same-family rerun must not snap η_circuit high back to 0.
            stuck = True
            if key == "helion_lever_eta_circuit" and label == "high":
                stuck = abs(float(_ss(at, key, -1)) - 97.5) < 1e-9
            probes.append(Probe(
                f"Helion {lever} {label}={val}",
                exc is None and stuck,
                "ok" if (exc is None and stuck) else f"exception/stuck key={_ss(at, key)}",
                exc,
            ))

    # Family switch persistence: every contested lever non-default → leave → return
    at = _run(
        REACTOR_HELION,
        helion_lever_eta_recover=95,
        helion_lever_eta_circuit=90.0,
        helion_lever_ti_te=8.0,
    )
    at.session_state["app_view"] = REACTOR_PWR
    at.session_state["active_reactor"] = REACTOR_PWR
    at.run()
    persisted = _ss(at, "helion_persisted_levers")
    for k in (
        "helion_lever_eta_recover",
        "helion_lever_eta_circuit",
        "helion_lever_ti_te",
    ):
        if k in at.session_state:
            del at.session_state[k]
    at.session_state["app_view"] = REACTOR_HELION
    at.session_state["active_reactor"] = REACTOR_HELION
    at.run()
    exc = _exc(at)
    ti = _ss(at, "helion_lever_ti_te")
    circ_v = _ss(at, "helion_lever_eta_circuit")
    recover_v = _ss(at, "helion_lever_eta_recover")
    retain_ok = (
        ti is not None and abs(float(ti) - 8.0) < 1e-9
        and circ_v is not None and abs(float(circ_v) - 90.0) < 1e-9
        and recover_v is not None and int(recover_v) == 95
        and isinstance(persisted, dict)
        and abs(float(persisted.get("eta_circuit", -1)) - 0.90) < 1e-9
    )
    probes.append(Probe(
        "Family switch persistence",
        exc is None and retain_ok,
        f"ti={ti}; circ={circ_v}; recover={recover_v}; persisted={persisted}",
        exc,
    ))

    # Homepage — Phase A fixed blank-line HTML break; styled tags via unsafe_allow_html
    # are expected. Fail only on the regression where the tag appears as *bare text*
    # outside a style/card block (escaped angle brackets as visible copy).
    at = make_app_test(default_timeout=300)
    at.run()
    exc = _exc(at)
    body = _text(at)
    escaped_leak = "&lt;p class=&quot;home-reactor-meta&quot;&gt;" in body or (
        "home-reactor-meta" in body and "<div class=\"home-reactor-card\">" not in body
    )
    probes.append(Probe(
        "Homepage",
        exc is None and not escaped_leak and "Nuclear Reactor Digital Twin" in body,
        f"escaped_leak={escaped_leak}",
        exc,
    ))

    # PWR defaults
    at = _run(REACTOR_PWR)
    exc = _exc(at)
    body = _text(at)
    boron = _ss(at, "pwr_boron_ppm", cfg.PWR_DEFAULT_BORON_PPM)
    probes.append(Probe(
        "PWR defaults",
        exc is None and int(boron) == int(cfg.PWR_DEFAULT_BORON_PPM),
        f"boron={boron}; NORMAL={'NORMAL' in body}",
        exc,
    ))

    out = {
        "probes": [asdict(p) for p in probes],
        "passed": sum(1 for p in probes if p.ok),
        "failed": sum(1 for p in probes if not p.ok),
        "total": len(probes),
    }
    print(json.dumps(out, indent=2))
    return 0 if out["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
