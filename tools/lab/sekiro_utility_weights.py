"""Down-weight Sekiro openers that never hit (rolls, hops, leaps away) so the AI attacks instead of moving around.

    tools/.venv/Scripts/python.exe tools/lab/sekiro_utility_weights.py [--apply] [Folder ...]

Owner 2026-12-14: Senpou Rat "rolls around a whole lot, jumps over you a bunch"; Brown / Guardian Ape "attacks nothing
a lot getting far away". sekiro_ai.py keeps the maximum weight over the source goal's conditional branches and the
source distance / target-state conditions are approximated, so evasions the source only plays as reactions became
ordinary openers in every band (Rat: 55-65 % of all choices had no hit window at all).
Kinds come from the stationary miss audit (extracted/stationary_miss_audit/final_audit.json, kind
utility_no_hit_windows). A standalone utility opener (no combo) is divided by 4; one that chains into a follow-up
(move-then-attack strings such as the ape's dash-in) by 2. Idempotent: a table records the pass in owner_fixes and is
skipped afterwards. ai.json is a hashed native input: reinstall the regulation (bash tools/ror2/reinstall_regulation.sh).
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
TAG = "2026-12-14 sekiro_utility_weights"
AUDIT = ROOT / "extracted/stationary_miss_audit/final_audit.json"
# (standalone, chained) divisors; the Rat's rolls nearly all chain into a throw, so /2 left it rolling half the time
DIVISORS = {"SenpouRatAssassin": (8, 6)}


def main(args):
    apply = "--apply" in args
    only = {a for a in args if not a.startswith("--")}
    kinds = {}
    for t in json.loads(AUDIT.read_text())["tables"]:
        if "/Sekiro/" in t["path"]:
            kinds[t["path"]] = {a["key"]: a["kind"] for a in t.get("actions", [])}
    for path in sorted((ROOT / "bosses/Sekiro").glob("*/ai*.json")):
        rel = path.relative_to(ROOT).as_posix()
        if (only and path.parent.name not in only) or rel not in kinds:
            continue
        table = json.loads(path.read_text())
        if any(TAG in f for f in table.get("owner_fixes", [])):
            print(rel, "already done")
            continue
        attacks, k = table.get("attacks", {}), kinds[rel]
        changed, before, after = {}, [], []
        for band in table.get("bands", []):
            w = band["weights"]
            share = lambda ws: sum(v ** .5 for key, v in ws.items() if k.get(key) == "utility_no_hit_windows") / max(1e-9, sum(v ** .5 for v in ws.values()))
            before.append(share(w))
            new = dict(w)
            for key, v in w.items():
                if k.get(key) != "utility_no_hit_windows" or key not in attacks:
                    continue
                a = attacks[key]
                chained = bool(a.get("combo_branches")) or a.get("combo", -1) >= 0
                alone, chain = DIVISORS.get(path.parent.name, (4, 2))
                new[key] = max(1, round(v / (chain if chained else alone)))
                if new[key] != v:
                    changed[key] = (v, new[key])
            after.append(share(new))
            if apply:
                band["weights"] = new
        if not changed:
            continue
        print(f"{rel}: {len(changed)} openers; utility share per band "
              f"{[round(100 * b) for b in before]} -> {[round(100 * a) for a in after]} %")
        if apply:
            table.setdefault("owner_fixes", []).append(
                f"{TAG}: utility openers without hit windows (audit kind utility_no_hit_windows) /4 standalone, /2 when "
                f"they chain into a follow-up: {sorted(changed)}")
            path.write_text(json.dumps(table, indent=2) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
