"""Accept a targeted re-record (record_roster.py --only) only where it really captured the forced action.

The recorder's "PLAYED" check sees the plugin's action event, which is logged when the action is forced even if MHW
then plays something else or animates it through a motion the animation hook never announces (Xeno'jiiva BACK_STEP /
LASER_JAB: phantom 0:278 / 0:283; Rajang STEP_FRONT: only WALK; Nergigante BACK_STEP: DISCOVER + punches). A wrong
sequence is worse than none (the build would play it as that move). This rebuilds the summary of the sessions before
`--since`, then takes a re-recorded action's new sequence only when one of its segments is the action itself
(action_name == the action's name); otherwise the old entry stays.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/accept_rerecord.py em023 --since 20261120 --names STEP_FRONT,HEAD_BUTT
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LAB = Path("C:/GameMashups/MHWRefLab")
OUT = ROOT / "extracted/mhw/reflab"
HERE = Path(__file__).resolve().parent


def summarize(paths, table, out):
    subprocess.run([sys.executable, str(HERE / "summarize.py"), *map(str, paths), "--names", table, "--hooked-only",
                    "--out", str(out)], check=True, capture_output=True)
    return json.loads(out.read_text())


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("em")
    ap.add_argument("--since", required=True, help="session stamp (yyyymmdd[-hhmmss]) of the re-record")
    ap.add_argument("--names", required=True)
    ap.add_argument("--table", help="names table (default <em>_lab)")
    a = ap.parse_args()
    table = a.table or f"{a.em}_lab"
    sessions = sorted((LAB / "records" / a.em).glob("session-*.jsonl"), key=lambda p: p.name)
    old_paths = [p for p in sessions if p.name[len("session-"):] < a.since]
    tmp = OUT / f"{a.em}_actions.before_rerecord.json"
    old = summarize(old_paths, table, tmp)
    new = json.loads((OUT / f"{a.em}_actions.json").read_text())
    want = {x.strip() for x in a.names.split(",") if x.strip()}
    merged = dict(old)
    for k, v in new.items():
        if k not in old:
            merged[k] = v
    report = {}
    for k, v in new.items():
        if v.get("name") not in want:
            continue
        own = any(s.get("action_name") == v["name"] for s in v.get("sequence") or [])
        if own:
            merged[k] = v
            report[v["name"]] = "accepted"
        else:
            if k in old:
                merged[k] = old[k]
            else:
                merged.pop(k, None)
            report[v["name"]] = "rejected (" + ", ".join(sorted({s.get("action_name", "?") for s in v.get("sequence") or []})[:4] or ["no motion"]) + ")"
    (OUT / f"{a.em}_actions.json").write_text(json.dumps(merged, indent=1))
    for n, r in sorted(report.items()):
        print(f"{a.em} {n}: {r}")


if __name__ == "__main__":
    main()
