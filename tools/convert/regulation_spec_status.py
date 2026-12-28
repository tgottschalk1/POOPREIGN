"""Which roster specification rows the installed regulation already carries (read-only).

    tools/.venv/Scripts/python.exe tools/convert/regulation_spec_status.py [spec-name-filter]

For every extracted/sekiro/roster_specs/c*.json row (the rows build_sekiro_regulation.py appends): "same" = the row
exists in mod/regulation.bin with every `set` field equal, "differs" = it exists with other values (a rebuilt
character whose rows are not installed yet), "missing" = not installed (a pending import - an unrestricted full
rebuild would install it). Writes logs/regulation_spec_status.json and prints one line per spec.
"""
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
SPECS = ROOT / "extracted/sekiro/roster_specs"


def installed(params, regulation):
    out = {}
    env = {**os.environ, "NR_REGULATION": str(regulation), "MSYS_NO_PATHCONV": "1"}
    with tempfile.TemporaryDirectory() as tmp:
        for p in sorted(params):
            path = Path(tmp) / f"{p}.json"
            r = subprocess.run([str(TOOL), "param-json", p, str(path)], cwd=ROOT, env=env, capture_output=True, text=True)
            if r.returncode:
                raise RuntimeError(f"param-json {p}: {(r.stdout + r.stderr)[-500:]}")
            out[p] = {row["id"]: row["fields"] for row in json.loads(path.read_text(encoding="utf-8"))["rows"]}
    return out


def equal(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-5, abs_tol=1e-5)
    return a == b


def main(flt=""):
    specs = sorted(s for s in SPECS.glob("c*.json") if flt in s.name)
    rows = {s.name: json.loads(s.read_text())["rows"] for s in specs}
    live = installed({r["param"] for rs in rows.values() for r in rs}, ROOT / "mod/regulation.bin")
    report = {}
    for name, rs in rows.items():
        st = {"same": 0, "differs": [], "missing": []}
        for r in rs:
            have = live[r["param"]].get(r["id"])
            if have is None:
                st["missing"].append(f"{r['param']} {r['id']}")
            elif all(k not in have or equal(have[k], v) for k, v in r.get("set", {}).items()):
                st["same"] += 1
            else:
                bad = [k for k, v in r.get("set", {}).items() if k in have and not equal(have[k], v)]
                st["differs"].append(f"{r['param']} {r['id']}: {', '.join(bad[:6])}")
        report[name] = st
        state = "INSTALLED" if not st["differs"] and not st["missing"] else "PENDING" if not st["same"] and not st["differs"] else "CHANGED"
        print(f"{name:22s} {state:9s} same {st['same']:4d} differs {len(st['differs']):4d} missing {len(st['missing']):4d}")
    (ROOT / "logs/regulation_spec_status.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
