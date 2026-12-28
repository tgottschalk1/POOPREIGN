"""Add the measured close-range reach ('close_ok', tools/ds3/attack_reach.py) to existing DS3 AI tables.

    tools/.venv/Scripts/python.exe tools/ds3/refresh_close_reach.py [roster key ...]

For every DS3 roster model: re-measures its attacks on the newest built model (attack_reach's cache is keyed by model and
script hash), then patches the installed tables (bosses/DarkSouls3/<folder>/ai*.json) and the newest staged build's
install_payload.json (so --install-staged keeps it). No model or param is rebuilt; nothing in mod/ changes.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
import attack_reach  # noqa: E402
from ds3_common import OUT, ROOT, read_json  # noqa: E402


def patch_table(table, reach):
    n = 0
    for a in table.get("attacks", {}).values():
        r = reach.get(str(a.get("animation")))
        if r and r.get("max") is not None:
            close = bool(r.get("close"))
            if a.get("close_ok") != close:
                a["close_ok"] = close
                n += 1
    return n


def main(keys):
    roster = read_json(ROOT / "data/ds3_roster.json")
    total = 0
    for m in roster["models"]:
        if keys and m["key"] not in keys:
            continue
        builds = sorted((OUT / "build").glob(f"{m['dst']}-*"))
        builds = [b for b in builds if (b / f"{m['dst']}.flver").exists()]
        if not builds:
            print(f"{m['key']}: no built model, skipped")
            continue
        work = builds[-1]
        payload_path = work / "install_payload.json"
        payload = json.loads(payload_path.read_text()) if payload_path.exists() else None
        changed = 0
        for v in m["variants"]:
            reach = attack_reach.analyse(m["chr"], v["npc"], None, work / f"{m['dst']}.flver")
            folder = ROOT / "bosses/DarkSouls3" / v["folder"]
            for path in sorted(folder.glob("ai*.json")):
                table = json.loads(path.read_text())
                n = patch_table(table, reach)
                if n:
                    path.write_text(json.dumps(table, indent=2) + "\n")
                    changed += n
            if payload and v["id"] in payload.get("definitions", {}):
                d = payload["definitions"][v["id"]]
                changed += patch_table(d[2], reach)
                for t in d[3].values():
                    changed += patch_table(t, reach)
        if payload:
            payload_path.write_text(json.dumps(payload, indent=1) + "\n")
        print(f"{m['key']} ({m['dst']}): {changed} attack(s) updated", flush=True)
        total += changed
    print(f"total {total}")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
