"""Shared, non-vacuous Python file discovery for the Phase F audit scripts.

``git ls-files`` alone is wrong in two ways: it silently returns nothing when there is no
``.git`` (guards then pass vacuously), and it omits untracked files (a new unused-import file
escapes the audit). This returns the UNION of tracked + untracked-not-ignored files when git
works, falls back to a filesystem walk when it does not, and raises if the result is implausibly
small.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", "build", "dist", ".pytest_cache", ".mypy_cache"}
MIN_EXPECTED = 100  # the repo has >170 .py files; fewer means discovery is broken


def _git(args: list[str]) -> list[str]:
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return []
    return r.stdout.split("\n") if r.returncode == 0 else []


def _walk() -> set[str]:
    out: set[str] = set()
    for p in ROOT.rglob("*.py"):
        rel = p.relative_to(ROOT)
        if any(part in _SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        out.add(rel.as_posix())
    return out


def py_files(*, require_min: int = MIN_EXPECTED) -> list[str]:
    """Repo-relative ``.py`` paths that exist on disk (tracked ∪ untracked ∪ walk fallback)."""
    found = {f for f in _git(["ls-files", "*.py"]) + _git(["ls-files", "--others", "--exclude-standard", "*.py"]) if f}
    found = {f for f in found if (ROOT / f).is_file()}
    if len(found) < require_min:  # no .git, or git unusable: do not trust a tiny list — walk the tree
        found |= _walk()
    if len(found) < require_min:
        raise RuntimeError(f"python file discovery found only {len(found)} files (< {require_min}); audits would be vacuous")
    return sorted(found)
