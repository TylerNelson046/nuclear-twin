"""Phase F — dead info-blurb key audit (D6). Lists BLURBS keys no production module can reach.

A key is LIVE if any non-blurb production module has a string constant equal to it, or an
f-string whose literal fragment is a prefix/suffix of it (dynamic key construction).
"""
from __future__ import annotations

import ast
from pathlib import Path

import sys as _sys
from pathlib import Path as _P
_sys.path.insert(0, str(_P(__file__).resolve().parent))
from _files import py_files  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def analyse() -> tuple[list[str], list[str]]:
    import sys

    sys.path.insert(0, str(ROOT))
    from ui.info_blurbs import BLURBS

    files = py_files()
    exact: set[str] = set()
    frags: set[str] = set()
    tests: set[str] = set()
    for f in files:
        if f == "ui/info_blurbs.py" or f.startswith("scripts/"):
            continue
        tree = ast.parse((ROOT / f).read_text())
        is_test = f.startswith("tests/")
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant) and isinstance(n.value, str):
                (tests if is_test else exact).add(n.value)
            elif isinstance(n, ast.JoinedStr) and not is_test:
                for v in n.values:
                    if isinstance(v, ast.Constant) and isinstance(v.value, str) and len(v.value) >= 4:
                        frags.add(v.value)
    dead, test_only = [], []
    for k in BLURBS:
        if k in exact or any(k.startswith(fr) or k.endswith(fr) for fr in frags):
            continue
        (test_only if k in tests else dead).append(k)
    return dead, test_only


if __name__ == "__main__":
    d, t = analyse()
    print("dead:", len(d), "test-only:", len(t))
    print(", ".join(d))
    print("TEST-ONLY:", ", ".join(t))
