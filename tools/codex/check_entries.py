"""Checks data/codex/entries.json, the texts of the in-game codex menu.

Run: tools/.venv/Scripts/python.exe tools/codex/check_entries.py [--registry <enemies.json>]
Edit the entries by hand; this only reads. Exit code 1 when something is wrong.

"spawn" must be spawnable in the registry of the playable Daybreak build (default ../PoopreignDaybreak/data/enemies.json,
788 entries: it also has the lotf.* and daybreak.* rows) or in this repo's data/enemies.json.
"also" (optional) lists the other registry ids of the same creature: weapon variants, phases, partners, and our own import
where the Daybreak build uses Daybreak's version.
"""
import argparse
import collections
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENEMY_GROUPS = ("nightreign daybreak eldenring ds1 ds2 ds3 bloodborne sekiro lotf mhw ror2 hd2 minecraft valheim "
                "hollowknight silksong terraria memes").split()
WEAPON_GROUPS = "mhw nightwatch strikes minecraft valheim eldenring base".split()
TEXT_MAX, WHERE_MAX, NAME_MAX = 220, 100, 60
ENEMY_KEYS = {"id", "group", "name", "kind", "where", "text", "spawn"}
WEAPON_KEYS = {"id", "group", "name", "where", "text"}


def load(path):
    return json.loads(pathlib.Path(path).read_text(encoding="utf-8"))


def registry(path):
    return {e["id"]: e for e in load(path)["entries"]} if pathlib.Path(path).exists() else {}


def weapon_keys():
    """The keys ImportedWeapons (src/lab/lab.cpp) builds, before awards.json filters them."""
    folder = ROOT / "data/weapons"
    keys = {w["key"] for w in load(folder / "er_weapons.json")["weapons"]}
    for f in folder.glob("*.json"):
        doc = load(f)
        if isinstance(doc, dict) and isinstance(doc.get("weapon"), dict):
            keys |= {f.stem} | {v["key"] for v in doc.get("variants", [])}
    keys |= {v["key"] for v in load(folder / "variants.json")["weapons"]}
    return keys | {k for k, c in load(ROOT / "data/nightwatch_callins.json")["callins"].items() if c.get("award")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--registry", default=str(ROOT.parent / "PoopreignDaybreak/data/enemies.json"))
    args = ap.parse_args()
    repo, live = registry(ROOT / "data/enemies.json"), registry(args.registry)
    if not live:
        print("note: no playable registry at", args.registry, "- lotf.* and daybreak.* ids cannot be checked")
    known = {**repo, **live}
    doc, bad = load(ROOT / "data/codex/entries.json"), []
    if doc.get("schema") != 1 or set(doc) != {"schema", "groups", "enemies", "weapons"}:
        bad.append("top level: wrong schema or keys")
    groups = [g["key"] for g in doc["groups"]]
    for g in doc["groups"]:
        if set(g) != {"key", "name", "about"} or not all(g.values()):
            bad.append(f"group {g.get('key')}: wrong keys or empty")
        if g["key"] not in ENEMY_GROUPS + WEAPON_GROUPS:
            bad.append(f"group {g['key']}: unknown")
    bad += [f"group {k}: twice" for k, n in collections.Counter(groups).items() if n > 1]

    covered = collections.Counter()
    for part, keys, allowed in (("enemies", ENEMY_KEYS, ENEMY_GROUPS), ("weapons", WEAPON_KEYS, WEAPON_GROUPS)):
        bad += [f"{part} {i}: twice" for i, n in collections.Counter(e["id"] for e in doc[part]).items() if n > 1]
        for e in doc[part]:
            who = f"{part} {e.get('id')}"
            if set(e) - {"also"} != keys or ("also" in e and part == "weapons"):
                bad.append(f"{who}: wrong keys {sorted(set(e) ^ keys)}")
                continue
            if e["group"] not in allowed or e["group"] not in groups:
                bad.append(f"{who}: unknown group {e['group']}")
            for key, limit in (("name", NAME_MAX), ("where", WHERE_MAX), ("text", TEXT_MAX)):
                if not e[key] or len(e[key]) > limit:
                    bad.append(f"{who}: {key} has {len(e[key])} characters (1 to {limit})")
                if not e[key].isascii():
                    bad.append(f"{who}: {key} is not plain ASCII")
            if part == "enemies":
                if e["kind"] not in ("boss", "enemy"):
                    bad.append(f"{who}: kind {e['kind']}")
                if e["spawn"] is not None and not known.get(e["spawn"], {}).get("spawnable"):
                    if live or not e["spawn"].startswith(("lotf.", "daybreak.", "hd2.dropship")):
                        bad.append(f"{who}: spawn {e['spawn']} is not a spawnable registry id")
                if live and e["spawn"] and e["spawn"] not in live:
                    bad.append(f"{who}: spawn {e['spawn']} is not in the playable build")
                covered.update({e["id"], *e.get("also", []), *([e["spawn"]] if e["spawn"] else [])})
                bad += [f"{who}: also {a} is in no registry" for a in e.get("also", []) if live and a not in known]
                if e["group"] in ("hollowknight", "silksong", "terraria") and not (ROOT / f"data/arenas/{e['id']}.json").exists():
                    bad.append(f"{who}: no such arena")
    bad += [f"{i}: listed by {n} entries" for i, n in covered.items() if n > 1]
    bad += [f"arena {f.stem}: no entry" for f in (ROOT / "data/arenas").glob("*.json") if f.stem not in covered]
    have, want = {w["id"] for w in doc["weapons"] if w["group"] != "base"}, weapon_keys()
    bad += [f"weapon {k}: not a key of ImportedWeapons" for k in sorted(have - want)]
    bad += [f"weapon {k}: no entry" for k in sorted(want - have)]

    for part in ("enemies", "weapons"):
        count = collections.Counter(e["group"] for e in doc[part])
        print(f"{part}: {len(doc[part])} |", ", ".join(f"{g} {count[g]}" for g in groups if count[g]))
    missing = [i for i, e in known.items() if e.get("spawnable") and i not in covered]
    print(f"spawnable but not covered: {len(missing)}")
    for i in missing:
        print("  ", i, "|", known[i].get("display_name"))
    for line in bad:
        print("PROBLEM", line)
    print("OK" if not bad else f"{len(bad)} problems")
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
