"""Phase F — stdlib-only undefined-name / unused-import audit (no pyflakes dependency).

``python scripts/name_audit.py`` prints findings; ``audit(path)`` returns them.
Undefined names are the latent-NameError class (e.g. the old ``ui/layout.py`` hit).
"""
from __future__ import annotations

import ast
import builtins
import subprocess
import symtable
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_BUILTINS = set(dir(builtins)) | {"__file__", "__name__", "__doc__", "__path__"}


def _module_names(table: symtable.SymbolTable) -> set[str]:
    return {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported() or s.is_namespace()}


def _undefined(path: Path) -> list[str]:
    src = path.read_text()
    top = symtable.symtable(src, str(path), "exec")
    defined = _module_names(top)
    out: list[str] = []

    def walk(t: symtable.SymbolTable) -> None:
        for s in t.get_symbols():
            if t is not top and s.is_global() and s.is_referenced():
                n = s.get_name()
                if n not in defined and n not in _BUILTINS:
                    out.append(f"{path.relative_to(ROOT)}: undefined name {n!r} in {t.get_name()}()")
        for c in t.get_children():
            walk(c)

    walk(top)
    return out


def _unused_imports(path: Path) -> list[str]:
    if path.name == "__init__.py":
        return []
    tree = ast.parse(path.read_text())
    imported: dict[str, int] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imported[(a.asname or a.name).split(".")[0]] = n.lineno
        elif isinstance(n, ast.ImportFrom) and n.module != "__future__":
            for a in n.names:
                imported[a.asname or a.name] = n.lineno
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.value.id for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)}
    # names in string annotations / __all__
    used |= {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    return [f"{path.relative_to(ROOT)}:{ln}: unused import {name!r}"
            for name, ln in sorted(imported.items(), key=lambda kv: kv[1]) if name not in used]


def audit(path: Path) -> dict[str, list[str]]:
    return {"undefined": _undefined(path), "unused_imports": _unused_imports(path)}


def audit_repo(include_tests: bool = False) -> dict[str, list[str]]:
    files = subprocess.run(["git", "ls-files", "*.py"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    res: dict[str, list[str]] = {"undefined": [], "unused_imports": []}
    for f in files:
        if not include_tests and f.startswith("tests/"):
            continue
        r = audit(ROOT / f)
        for k in res:
            res[k].extend(r[k])
    return res


if __name__ == "__main__":
    r = audit_repo("--tests" in sys.argv)
    for k, v in r.items():
        print(f"{k}: {len(v)}")
        for line in v:
            print("  ", line)
