"""Phase F — name-level reachability audit from ``app.py``.

Classifies every top-level function / class / UPPER_CASE constant in non-test
modules as PRODUCTION (reachable from app.py's import + call graph),
TEST-ONLY (referenced only from tests/), or DEAD.  Name-based and conservative
(literal getattr/hasattr names count as references; arbitrary strings do not).

Usage: ``python scripts/dead_code_audit.py [--list dead|test|all]``
"""
from __future__ import annotations

import ast
import sys
from collections import defaultdict
from pathlib import Path

import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from _files import py_files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _py_files() -> list[Path]:
    out = "\n".join(py_files())
    return [ROOT / p for p in out.split() if p]


def _mod_name(p: Path) -> str:
    rel = p.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def _refs(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif isinstance(n, ast.Attribute):
            names.add(n.attr)
        elif isinstance(n, ast.alias):
            names.add(n.name.split(".")[-1])
        elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ("getattr", "hasattr")
              and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)):
            names.add(n.args[1].value)  # dynamic dispatch by literal name
    return names


def _imported_modules(tree: ast.AST, cur: str, known: set[str]) -> set[str]:
    mods: set[str] = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                mods.add(a.name)
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                pkg = cur.split(".")[: -n.level] if n.level else []
                base = ".".join(pkg + ([base] if base else []))
            mods.add(base)
            for a in n.names:
                mods.add(f"{base}.{a.name}")
    out = set()
    for m in mods:
        # also pull in parent packages
        parts = m.split(".")
        for i in range(1, len(parts) + 1):
            c = ".".join(parts[:i])
            if c in known:
                out.add(c)
    return out


def analyse() -> dict:
    files = _py_files()
    trees = {}
    for p in files:
        try:
            trees[_mod_name(p)] = (p, ast.parse(p.read_text()))
        except SyntaxError:
            continue
    known = set(trees)
    prod_mods = {m for m, (p, _) in trees.items() if not p.relative_to(ROOT).parts[0] in ("tests", "scripts")
                 and not p.name.startswith("test_") and p.name != "conftest.py"}
    test_mods = {m for m in trees if m not in prod_mods}

    # reachable modules from app.py
    reach, stack = set(), ["app"]
    while stack:
        m = stack.pop()
        if m in reach or m not in trees:
            continue
        reach.add(m)
        stack.extend(_imported_modules(trees[m][1], m, known) & prod_mods)

    # defs per reachable/unreachable production module
    defs: dict[tuple[str, str], ast.AST] = {}
    module_level_refs: dict[str, set[str]] = {}
    for m in prod_mods:
        tree = trees[m][1]
        lvl: set[str] = set()
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                defs[(m, node.name)] = node
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                tgts = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in tgts:
                    if isinstance(t, ast.Name) and t.id.isupper():
                        defs[(m, t.id)] = node
                lvl |= _refs(node)
            else:
                lvl |= _refs(node)
        module_level_refs[m] = lvl

    by_name: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for key in defs:
        by_name[key[1]].append(key)

    live: set[str] = set()
    work = set()
    for m in reach:
        work |= module_level_refs[m]
    # entry points: names in app.py / module-level code of reachable modules
    while work:
        name = work.pop()
        if name in live:
            continue
        live.add(name)
        for key in by_name.get(name, []):
            if key[0] in reach:
                node = defs[key]
                # a def's own name does not count as a ref of itself
                work |= {r for r in _refs(node) if r not in live}

    test_refs: set[str] = set()
    for m in test_mods:
        test_refs |= _refs(trees[m][1])

    result = defaultdict(list)
    for (m, name), node in sorted(defs.items()):
        loc = node.end_lineno - node.lineno + 1 if hasattr(node, "end_lineno") else 1
        if m in reach and name in live:
            cls = "production"
        elif name in test_refs:
            cls = "test-only"
        else:
            cls = "dead"
        # Class used by name elsewhere in reachable modules counts via 'live'.
        result[cls].append((m, name, loc, m in reach))
    return {"reach": reach, "unreachable": sorted(prod_mods - reach), "result": result}


def main() -> None:
    which = "dead"
    if "--list" in sys.argv:
        which = sys.argv[sys.argv.index("--list") + 1]
    a = analyse()
    r = a["result"]
    print("unreachable production modules:", len(a["unreachable"]))
    for m in a["unreachable"]:
        print("  ", m)
    for k in ("production", "test-only", "dead"):
        print(f"{k}: {len(r[k])} defs, {sum(x[2] for x in r[k])} LOC")
    if which != "none":
        for k in ("dead", "test-only"):
            if which in (k, "all"):
                print(f"--- {k}")
                for m, n, loc, _ in r[k]:
                    print(f"{m}.{n} ({loc})")


if __name__ == "__main__":
    main()
