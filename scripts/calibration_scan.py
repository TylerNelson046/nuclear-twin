"""Phase F — find vault constants whose own line / directly-preceding comment carries a calibration label."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TAG = re.compile(r"\[CAL\]|\bCALIBRAT|BACK-?FIT|\bANCHOR|\bEMPIRICAL|\bILLUSTRATIVE|\bAPPROXIMATION|criticality plug", re.I)
VAULT = ("config.py", "physics/constants.py")


def labelled() -> dict[str, str]:
    """name -> matching label text, for every top-level constant carrying a calibration tag."""
    out: dict[str, str] = {}
    for v in VAULT:
        src = (ROOT / v).read_text()
        lines = src.splitlines()
        for node in ast.parse(src).body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            tg = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in tg:
                if not (isinstance(t, ast.Name) and t.id.isupper()):
                    continue
                block = lines[node.lineno - 1: node.end_lineno]
                i = node.lineno - 2
                while i >= 0 and lines[i].lstrip().startswith("#"):
                    block.append(lines[i])
                    i -= 1
                m = TAG.search("\n".join(block))
                if m:
                    out[t.id] = m.group(0).upper()
    return out


if __name__ == "__main__":
    r = labelled()
    print(len(r))
    for k, v in sorted(r.items()):
        print(f"{k:40s} {v}")
