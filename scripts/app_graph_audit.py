"""Phase F — strict app-reachability audit of production definitions.

Stricter than ``dead_code_audit.py`` (which counts any same-named reference anywhere as live):

* roots = module-level code of ``app.py``; a module's top-level code runs when it is imported by
  reachable code (module-level imports) or when a reachable function containing the import runs;
* a top-level function/class/constant is live only when a REACHABLE body references it through a
  resolved binding: a same-module name, ``from X import n`` (n resolved to X.n, following package
  re-exports), or ``alias.n`` where ``alias`` is an imported module/package;
* a bare ``import`` / ``from … import`` is NOT a use; ``if __name__ == "__main__":`` bodies are
  NOT roots; a same-named def in another module is NOT a use (no name-collision credit);
* attribute access on unknown objects (``obj.m``) is credited only to *methods* of classes, never to
  module-level functions.

``python scripts/app_graph_audit.py`` prints app-unreachable production defs split into
test-only (a test reaches them by resolved import) and dead.
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _files import py_files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _modname(rel: str) -> str:
    parts = rel[:-3].split("/")
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _is_main_guard(n: ast.AST) -> bool:
    return (isinstance(n, ast.If) and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Name)
            and n.test.left.id == "__name__")


class Graph:
    def __init__(self) -> None:
        files = py_files()
        self.src: dict[str, ast.Module] = {}
        self.prod: set[str] = set()
        for f in files:
            m = _modname(f)
            self.src[m] = ast.parse((ROOT / f).read_text())
            top = f.split("/")[0]
            if top not in ("tests", "scripts") and not f.startswith("test_") and f != "conftest.py":
                self.prod.add(m)
        self.defs: dict[str, dict[str, ast.AST]] = defaultdict(dict)
        self.methods: dict[str, list[tuple[str, str]]] = defaultdict(list)  # method name -> [(mod, class)]
        for m, tree in self.src.items():
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    self.defs[m][n.name] = n
                    if isinstance(n, ast.ClassDef):
                        for b in n.body:
                            if isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)):
                                self.methods[b.name].append((m, n.name))
                elif isinstance(n, (ast.Assign, ast.AnnAssign)):
                    tg = n.targets if isinstance(n, ast.Assign) else [n.target]
                    for t in tg:
                        if isinstance(t, ast.Name):
                            self.defs[m][t.id] = n
        self.bind = {m: self._bindings(m) for m in self.src}

    # name -> ("mod", modname) | ("def", modname, name)
    def _bindings(self, m: str) -> dict[str, tuple]:
        out: dict[str, tuple] = {}
        pkg = m.rsplit(".", 1)[0] if "." in m else ""
        is_pkg = (ROOT / m.replace(".", "/") / "__init__.py").exists()
        base_pkg = m if is_pkg else pkg
        for n in ast.walk(self.src[m]):
            if isinstance(n, ast.Import):
                for a in n.names:
                    if a.asname:
                        out[a.asname] = ("mod", a.name)
                    else:
                        out[a.name.split(".")[0]] = ("mod", a.name.split(".")[0])
            elif isinstance(n, ast.ImportFrom):
                base = n.module or ""
                if n.level:
                    parts = base_pkg.split(".") if base_pkg else []
                    parts = parts[: len(parts) - (n.level - 1)] if n.level > 1 else parts
                    base = ".".join(parts + ([base] if base else []))
                for a in n.names:
                    full = f"{base}.{a.name}" if base else a.name
                    out[a.asname or a.name] = ("mod", full) if full in self.src else ("def", base, a.name)
        return out

    def _resolve_def(self, mod: str, name: str, seen: set | None = None) -> tuple[str, str] | None:
        """Follow package re-exports to the module that defines ``name``."""
        seen = seen or set()
        if (mod, name) in seen or mod not in self.src:
            return None
        seen.add((mod, name))
        if name in self.defs.get(mod, {}):
            return (mod, name)
        b = self.bind.get(mod, {}).get(name)
        if b and b[0] == "def":
            return self._resolve_def(b[1], b[2], seen)
        return None

    def refs(self, node: ast.AST, mod: str, skip_defs: bool) -> tuple[set[tuple[str, str]], set[str], set[str]]:
        """(resolved defs, imported modules touched, attribute names used on unknown objects)."""
        defs: set[tuple[str, str]] = set()
        mods: set[str] = set()
        attrs: set[str] = set()
        local = self.defs.get(mod, {})
        bind = self.bind.get(mod, {})

        def visit(n: ast.AST) -> None:
            if skip_defs and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                for d in n.decorator_list:
                    visit(d)
                return
            if _is_main_guard(n):
                return
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                if isinstance(n, ast.Import):
                    mods.update(a.name for a in n.names)
                else:
                    b = n.module or ""
                    for k, v in bind.items():
                        pass
                    mods.add(b)
                    for a in n.names:
                        mods.add(f"{b}.{a.name}")
                return
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                if n.id in local:
                    defs.add((mod, n.id))
                b = bind.get(n.id)
                if b and b[0] == "def":
                    r = self._resolve_def(b[1], b[2])
                    if r:
                        defs.add(r)
                elif b and b[0] == "mod":
                    mods.add(b[1])
            elif isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load):
                chain = []
                cur: ast.AST = n
                while isinstance(cur, ast.Attribute):
                    chain.append(cur.attr)
                    cur = cur.value
                if isinstance(cur, ast.Name) and bind.get(cur.id, ("",))[0] == "mod":
                    modpath = bind[cur.id][1]
                    chain = chain[::-1]
                    # walk package path: alias.sub.func
                    i = 0
                    while i < len(chain) - 1 and f"{modpath}.{chain[i]}" in self.src:
                        modpath = f"{modpath}.{chain[i]}"
                        i += 1
                    mods.add(modpath)
                    r = self._resolve_def(modpath, chain[i]) if i < len(chain) else None
                    if r:
                        defs.add(r)
                else:
                    attrs.add(n.attr)
            for c in ast.iter_child_nodes(n):
                visit(c)

        visit(node)
        return defs, mods, attrs

    def analyse(self) -> dict:
        live: set[tuple[str, str]] = set()
        loaded: set[str] = set()
        work_mods = ["app"]
        work_defs: list[tuple[str, str]] = []
        live_attrs: set[str] = set()

        def load_mod(m: str) -> None:
            # importing a.b.c also runs packages a and a.b
            parts = m.split(".")
            for i in range(1, len(parts) + 1):
                c = ".".join(parts[:i])
                if c in self.src and c in self.prod and c not in loaded:
                    work_mods.append(c)

        while work_mods or work_defs:
            while work_mods:
                m = work_mods.pop()
                if m in loaded or m not in self.src:
                    continue
                loaded.add(m)
                d, ms, at = self.refs(self.src[m], m, skip_defs=True)  # module top-level code
                tree = self.src[m]
                for n in tree.body:  # class bodies/decorators of defs run at import too (decorators only)
                    pass
                work_defs.extend(x for x in d if x not in live)
                live_attrs |= at
                for x in ms:
                    load_mod(x)
            while work_defs:
                key = work_defs.pop()
                if key in live or key[0] not in self.prod:
                    continue
                live.add(key)
                load_mod(key[0])
                node = self.defs[key[0]][key[1]]
                d, ms, at = self.refs(node, key[0], skip_defs=False)
                work_defs.extend(x for x in d if x not in live)
                live_attrs |= at
                for x in ms:
                    load_mod(x)
            # methods credited by attribute name on unknown objects (classes only)
            for a in list(live_attrs):
                for mm, cls in self.methods.get(a, []):
                    if (mm, cls) not in live and mm in self.prod and mm in loaded:
                        work_defs.append((mm, cls))
        # test references (resolved the same way, from test modules' whole bodies)
        test_live: set[tuple[str, str]] = set()
        for m in self.src:
            if m in self.prod:
                continue
            d, _, at = self.refs(self.src[m], m, skip_defs=False)
            test_live |= d
        dead_all = []
        for m in sorted(self.prod):
            for name, node in self.defs[m].items():
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                if (m, name) in live:
                    continue
                loc = node.end_lineno - node.lineno + 1
                dead_all.append((m, name, loc, (m, name) in test_live))
        return {"unreachable_modules": sorted(self.prod - loaded), "unreached": dead_all,
                "n_defs": sum(1 for m in self.prod for n in self.defs[m].values()
                              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)))}


def analyse() -> dict:
    return Graph().analyse()


if __name__ == "__main__":
    a = analyse()
    print("production defs:", a["n_defs"], "| unreachable modules:", a["unreachable_modules"])
    t = [x for x in a["unreached"] if x[3]]
    d = [x for x in a["unreached"] if not x[3]]
    print(f"app-unreachable: {len(a['unreached'])}  (test-only {len(t)}, dead {len(d)})")
    for tag, rows in (("TEST-ONLY", t), ("DEAD", d)):
        print("---", tag)
        for m, n, loc, _ in rows:
            print(f"{m}.{n} ({loc})")
