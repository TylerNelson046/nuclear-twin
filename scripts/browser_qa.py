"""Desktop browser QA at 1440x900 — real headless Chrome over CDP against the real Streamlit app.

AppTest is not pixel QA; this script is. It serves ``scripts/qa_app.py`` (app.py with preset session state),
drives headless Google Chrome via the DevTools protocol, scrolls each surface top-to-bottom taking
viewport screenshots, and writes ``docs/gates/phase-f-qa/manifest.json`` with the commit, viewport and the
DOM facts the screenshots are evidence for (Plotly axis ranges, legend-inside-canvas, tooltip visibility,
Streamlit exception count, raw-HTML leakage).

Usage:  python scripts/browser_qa.py            (needs Google Chrome on macOS; ~3 min)
"""
from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from tornado.websocket import websocket_connect

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "docs" / "gates" / "phase-f-qa"
APP_PORT, DBG_PORT = 8597, 9337
W, H = 1440, 900
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
MAIN = "document.querySelector('[data-testid=\"stMain\"]')"
_SCEN = "document.querySelector('.st-key-btn_scenario_%s button').click()"

# (name, ?qa= state, JS action after first idle | None, focus-shot kind | None, extra check)
JOBS = [
    ("home", "home", None, None, None),
    ("pwr_live_hero", "pwr_live", None, None, "tooltip"),
    ("pwr_scenario_scram", "pwr_snap", _SCEN % "scram", None, None),
    ("pwr_scenario_rod_ejection", "pwr_snap", _SCEN % "rod_ejection", None, None),
    ("pwr_extreme_prompt_supercritical", "pwr_super", None, None, None),
    ("pwr_extreme_invalid_domain", "pwr_invalid", None, None, None),
    ("pwr_extreme_deep_subcritical", "pwr_deep_sub", None, None, None),
    ("msr", "msr", None, None, None),
    ("tokamak_iter", "tok_iter", None, None, None),
    ("tokamak_limit_bar_extreme", "tok_iter_extreme", None, "tok_bar", None),
    ("tokamak_sparc_solo", "tok_sparc", None, None, None),
    ("tokamak_compare", "tok_cmp", None, None, None),
    ("helion", "helion", None, "helion_legend", None),
    ("compare_all", "compare_all", None, None, None),
]

_PLOTLY_FACTS = """(()=>{return [...document.querySelectorAll('.js-plotly-plot')].map((g,i)=>{
  const fl=g._fullLayout||{}; const y=fl.yaxis&&fl.yaxis.range; const lg=g.querySelector('.legend');
  const svg=g.querySelector('.main-svg'); let inside=null;
  if(lg&&svg){const a=lg.getBoundingClientRect(), b=svg.getBoundingClientRect();
    inside = a.top>=b.top-0.5 && a.bottom<=b.bottom+0.5 && a.left>=b.left-0.5 && a.right<=b.right+0.5;}
  return {i, height: fl.height, yrange: y?[+y[0].toFixed(3),+y[1].toFixed(3)]:null, showlegend: !!fl.showlegend,
          legend_inside_canvas: inside, bar: (g.data||[]).some(d=>d.type==='bar')};});})()"""
_FOCUS = {
    "helion_legend": "[...document.querySelectorAll('.js-plotly-plot')].find(g=>g._fullLayout&&g._fullLayout.showlegend&&g._fullLayout.height<260&&g.querySelector('.legend'))",
    "tok_bar": "[...document.querySelectorAll('.js-plotly-plot')].find(g=>g.data&&g.data.some(d=>d.type==='bar')&&g._fullLayout.yaxis.range[1]>1.3)",
}


class Tab:
    def __init__(self) -> None:
        self.i = 0

    async def open(self) -> None:
        req = urllib.request.Request(f"http://127.0.0.1:{DBG_PORT}/json/new?about:blank", method="PUT")
        info = json.load(urllib.request.urlopen(req, timeout=10))
        self.ws = await websocket_connect(info["webSocketDebuggerUrl"], max_message_size=64 * 1024 * 1024)
        await self.send("Page.enable")
        await self.send("Runtime.enable")
        await self.send("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)

    async def send(self, method: str, **params):
        self.i += 1
        mid = self.i
        await self.ws.write_message(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.read_message())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})

    async def js(self, expr: str):
        r = await self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    async def idle(self, timeout: int = 150) -> bool:
        for _ in range(timeout * 2):
            await asyncio.sleep(0.5)
            st = await self.js(f"""(()=>{{const r=document.querySelector('[data-testid="stStatusWidget"]');
              const sk=document.querySelectorAll('[data-testid="stSkeleton"]').length; const m={MAIN};
              return {{running: !!r, sk, len: m? m.innerText.length:0}};}})()""")
            if st and not st["running"] and st["sk"] == 0 and st["len"] > 400:
                await asyncio.sleep(2.5)
                return True
        return False

    async def shot(self, path: Path) -> None:
        r = await self.send("Page.captureScreenshot", format="png")
        path.write_bytes(base64.b64decode(r["data"]))


async def _tooltip(t: Tab, name: str) -> dict:
    await t.js(f"{MAIN}.scrollTo(0,0)")
    await asyncio.sleep(1)
    box = await t.js("""(()=>{const b=document.querySelector('.kl-info-btn'); if(!b) return null;
      const r=b.getBoundingClientRect(); return {x:r.x+r.width/2,y:r.y+r.height/2};})()""")
    if not box:
        return {"error": "no .kl-info-btn on page"}

    async def mouse(typ, x, y, **k):
        await t.send("Input.dispatchMouseEvent", type=typ, x=x, y=y, **k)

    vis = """(()=>{const tip=document.querySelector('.kl-hover-tip'); if(!tip) return null;
      const cs=getComputedStyle(tip); return cs.visibility+'/'+cs.opacity;})()"""
    await mouse("mouseMoved", box["x"], box["y"])
    await asyncio.sleep(0.6)
    hover = await t.js(vis)
    await t.shot(OUT / f"{name}__tooltip_hover.png")
    await mouse("mousePressed", box["x"], box["y"], button="left", clickCount=1)
    await mouse("mouseReleased", box["x"], box["y"], button="left", clickCount=1)
    await mouse("mouseMoved", 700, 600)
    await asyncio.sleep(1.0)
    after = await t.js(vis)
    await t.shot(OUT / f"{name}__tooltip_after_click_and_leave.png")
    return {"hover_visibility_opacity": hover, "after_click_and_leave": after}


async def _surface(name: str, qa: str, action: str | None, focus: str | None, extra: str | None) -> dict:
    t = Tab()
    await t.open()
    await t.send("Page.navigate", url=f"http://localhost:{APP_PORT}/?qa={qa}")
    ok = await t.idle()
    if action:
        await t.js(action)
        await asyncio.sleep(2)
        ok = ok and await t.idle()
    info: dict = {"qa_state": qa, "viewport": f"{W}x{H}", "idle": ok}
    if extra == "tooltip":
        info["tooltip"] = await _tooltip(t, name)
    scroll_h = await t.js(f"{MAIN}.scrollHeight")
    shots, y, k = [], 0, 0
    while True:  # top-to-bottom, one viewport per step (the "below the fold" evidence)
        await t.js(f"{MAIN}.scrollTo(0,{y})")
        await asyncio.sleep(1.3)
        fn = f"{name}__scroll{k:02d}.png"
        await t.shot(OUT / fn)
        shots.append({"file": fn, "scrollY": y})
        k += 1
        if y + H >= scroll_h or k >= 10:  # this shot already reached the bottom of the page
            break
        y = min(y + 760, max(scroll_h - H, 0))
    info.update(scrollHeight=scroll_h, shots=shots)
    if focus:
        found = await t.js(f"""(()=>{{const g={_FOCUS[focus]}; if(!g) return false;
          g.scrollIntoView({{block:'center'}}); return true;}})()""")
        await asyncio.sleep(1.2)
        info["focus"] = {"kind": focus, "found": bool(found)}
        if found:
            fn = f"{name}__focus_{focus}.png"
            await t.shot(OUT / fn)
            info["focus"]["file"] = fn
    info["plotly"] = await t.js(_PLOTLY_FACTS)
    info["streamlit_exceptions"] = await t.js("document.querySelectorAll('[data-testid=\"stException\"]').length")
    body = await t.js("document.body.innerText") or ""
    raw = await t.js("document.documentElement.innerHTML.includes('&lt;div') || /class=\"kl-/.test(document.body.innerText)")
    info["bad_visible_text"] = [w for w in ("Traceback", "NaN", "undefined", "[object Object]") if w in body]
    info["raw_html_leak"] = bool(raw)
    await t.send("Page.close")
    return info


async def _run() -> dict:
    out: dict = {}
    for name, qa, action, focus, extra in JOBS:
        print("surface", name, flush=True)
        out[name] = await _surface(name, qa, action, focus, extra)
    return out


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    prof = Path("/tmp/phase_f_qa_chrome")
    st = subprocess.Popen([sys.executable, "-m", "streamlit", "run", str(REPO / "scripts" / "qa_app.py"),
                           "--server.headless", "true", "--server.port", str(APP_PORT),
                           "--browser.gatherUsageStats", "false"], cwd=REPO,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ch = subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={DBG_PORT}",
                           f"--user-data-dir={prof}", f"--window-size={W},{H}", "--no-first-run", "about:blank"],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{DBG_PORT}/json/version", timeout=2)
                urllib.request.urlopen(f"http://localhost:{APP_PORT}/_stcore/health", timeout=2)
                break
            except Exception:
                time.sleep(1)
        facts = asyncio.run(_run())
    finally:
        ch.terminate()
        st.terminate()
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "--", ".", ":!docs/gates/phase-f-qa"], cwd=REPO,
                           capture_output=True, text=True).stdout.strip() != ""
    manifest = {"commit_under_test": head, "working_tree_dirty": dirty, "viewport": f"{W}x{H} (desktop)", "browser": "headless Google Chrome (CDP)",
                "note": "AppTest is not pixel QA; these are real-browser screenshots. Narrow/mobile widths not covered.",
                "surfaces": facts}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print("wrote", OUT / "manifest.json", sum(1 for _ in OUT.glob("*.png")), "screenshots")


if __name__ == "__main__":
    main()
