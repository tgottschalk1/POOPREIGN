"""Compare what an expedition really spawned (logs/poopreign_census.json, the DLL's census) with the POOPREIGN plan
(state/poopreign_run.json): every boss-class character of the census, named by Smithbox's NpcParam names, against
the planned field bosses and night bosses.

    tools/.venv/Scripts/python.exe tools/poopreign/check_census.py
"""
import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NAMES = ROOT / "tools/smithbox/Assets/PARAM/NR/Param Row Names/English/NpcParam.json"


def norm(text):
    return re.sub(r"[^a-z]", "", text.lower().split("(")[0].replace("of the king consort", "of radagon"))


def main():
    names = {e["ID"]: (e["Entries"][0] if e["Entries"] else "") for e in json.loads(NAMES.read_text(encoding="utf-8"))["Entries"]}
    census = json.loads((ROOT / "logs/poopreign_census.json").read_text())
    run = json.loads((ROOT / "state/poopreign_run.json").read_text())
    entries = {}
    for f in (ROOT / "data/poopreign/pools").glob("*.json"):
        for e in json.loads(f.read_text()).get("entries", []):
            entries.setdefault(e["id"], e)
    planned = collections.Counter(norm(entries[p["entry"]]["name"]) for p in run["plan"]["field_bosses"] if p["entry"] in entries)
    seen = collections.Counter()
    for c in census["chars"]:
        npc = c.get("raw58", [0] * 5)[4] if "raw58" in c else c["npc"]
        n = names.get(npc, "")
        if "(Field Boss" in n or "(Castle" in n and c["max_hp"] > 2500:
            seen[norm(n)] += 1
    ok = [n for n in seen if n in planned]
    bad = [n for n in seen if n not in planned]
    print(f"field bosses on the map: {sum(seen.values())} ({len(seen)} kinds); planned kinds: {len(planned)}")
    print("  planned and present:", sorted(ok))
    print("  present but NOT planned:", sorted(bad))
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
