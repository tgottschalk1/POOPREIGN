"""Which TAE hit / shot events of the DARK SOULS II roster actually resolve to damage and bullets.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_tae_audit.py [c5010 ...]

Only the `_pl` TAE is needed (hit 2200 / grab 2201 / direct damage 2202 / shot 2300 / shot-with-damage 2301), so this
runs without the model / animation extraction: it fetches `/timeact/chr/cNNNN00_pl.tae` into the mirror and dumps it
with `NrTool tae-dump ... SOTFS`. For every event it repeats exactly what `ds2_params.translate` does and records:

  * whether the event resolves at all (an unresolved event produces NO attack in Nightreign: the swing / shot is mute),
  * the damage split by DS2 attribute, per row of the childDamage chain, and whether the pre-2026-10-30
    "head row only" rule lost damage on it (`head_only_was_zero` / `head_only_lost_damage`),
  * for shots: the bullet row, whether it exists, and the damage row the converter would pair with it.

Output: logs/ds2_tae_audit/<chr>.json and a per-model summary line. Nothing is guessed; unresolved is reported.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ds2_attacks  # noqa: E402
from ds2_audit import ATTRIBUTE_NAME, damage_split  # noqa: E402
from ds2_common import MIRROR, ROOT, fetch, listing, nrtool, params, read_json, write_json  # noqa: E402

OUT = ROOT / "logs/ds2_tae_audit"
HIT_TYPES = (2200, 2201, 2202, 2300, 2301)


def tae_events(chr_id):
    """[{id, events}] of the character's _pl TAE (fetched and dumped on demand)."""
    cache = OUT / f"{chr_id}_pl.json"
    if not cache.exists():
        paths = listing(rf"^/timeact/chr/{chr_id}\d\d_pl\.tae$")
        if not paths:
            return None
        local = fetch(paths[0])
        cache.parent.mkdir(parents=True, exist_ok=True)
        nrtool("tae-dump", local.resolve(), "SOTFS", "--json", cache.resolve(), cwd=ROOT / "tools/smithbox")
    data = read_json(cache)
    return data if isinstance(data, list) else data.get("animations", data)


def chain_report(chain):
    """Per-row totals of a damage chain, and what the converter now takes from it.

    Since 2026-10-30 ds2_params.attack_row takes the per-channel maximum over the whole chain, so `converter_uses`
    equals `best`. `head_only` is kept because it is what the converter used BEFORE that fix and it is the number
    that tells you whether this chain was one of the ones that converted to zero damage (12 of the Looking Glass
    Knight's sword combos, the Ogre's 130000811)."""
    if not chain:
        return None
    totals = []
    for did, row in chain:
        rate = row.get("damageRate", 1)
        totals.append(round(sum(row.get(f"damage0{k}", 0) for k in (1, 2, 3)) * (rate if rate is not None else 1)))
    return {"rows": [c[0] for c in chain], "totals": totals, "converter_uses": max(totals), "best": max(totals),
            "head_only": totals[0], "head_only_lost_damage": totals[0] < max(totals),
            "head_only_was_zero": totals[0] == 0 and max(totals) > 0,
            "split": damage_split(chain)}


def audit(chr_id, behaviours):
    bullets = params("EnemyBulletParam")
    anims = tae_events(chr_id)
    if anims is None:
        return {"chr": chr_id, "error": "no _pl TAE in the archives"}
    events = []
    for anim in anims:
        for e in anim.get("events", []):
            if e["type"] not in HIT_TYPES:
                continue
            entry = {"anim": anim["id"], "type": e["type"], "start": e.get("start"), "end": e.get("end"),
                     "per_behaviour": []}
            for b in behaviours:
                if e["type"] == 2202:
                    chain = ds2_attacks.damage_chain(int(e["params"]["Player Damage ID"]))
                    entry["per_behaviour"].append({"behaviour": b, "resolved": bool(chain), "chain": chain_report(chain)})
                    continue
                if e["type"] == 2301:
                    bid, did = int(e["params"]["ID 1"]), int(e["params"]["ID 2"])
                    chain = ds2_attacks.damage_chain(did)
                    entry["per_behaviour"].append({"behaviour": b, "resolved": bid in bullets, "bullet": bid,
                                                  "bullet_exists": bid in bullets, "damage_id": did,
                                                  "chain": chain_report(chain)})
                    continue
                r = ds2_attacks.resolve(b, anim["id"], e if e["type"] != 2201 else
                                        {"type": 2200, "params": {"ID": e["params"].get("f0", "0")}})
                if e["type"] in (2200, 2201):
                    chain = r.get("grab", []) if e["type"] == 2201 else r.get("damage", [])
                    entry["per_behaviour"].append({"behaviour": b, "kind": r.get("kind"), "resolved": bool(chain),
                                                  "chain": chain_report(chain), "range": r.get("range")})
                else:
                    # the converter pairs BulletId<slot> with the action's DamageId<slot> (combos expose no bullet)
                    slot = int(e.get("params", {}).get("f0", 0))
                    act = ds2_attacks.action(b, anim["id"])
                    bid = r.get("bullet", -1)
                    did = act[3].get(f"DamageId{slot:02d}", -1) if act and act[0] == "action" else -1
                    chain = ds2_attacks.damage_chain(did)
                    entry["per_behaviour"].append({"behaviour": b, "kind": r.get("kind"), "slot": slot,
                                                  "bullet": bid, "bullet_exists": bid in bullets,
                                                  "resolved": bid in bullets, "damage_id": did,
                                                  "damage_resolved": bool(chain), "chain": chain_report(chain),
                                                  "range": r.get("range")})
            events.append(entry)
    return {"chr": chr_id, "behaviours": behaviours, "events": events}


def summarise(data):
    s = {"events": 0, "unresolved": 0, "shots": 0, "shots_no_bullet": 0, "shots_no_damage": 0,
         "head_only_was_zero": 0, "head_only_lost_damage": 0, "grabs": 0}
    for e in data.get("events", []):
        s["events"] += 1
        best = max(e["per_behaviour"], key=lambda r: bool(r.get("resolved")), default=None)
        if not best or not best.get("resolved"):
            s["unresolved"] += 1
        if e["type"] == 2201:
            s["grabs"] += 1
        if e["type"] in (2300, 2301):
            s["shots"] += 1
            if not any(r.get("bullet_exists") for r in e["per_behaviour"]):
                s["shots_no_bullet"] += 1
            elif not any((r.get("chain") or {}).get("best") for r in e["per_behaviour"]):
                s["shots_no_damage"] += 1
        for r in e["per_behaviour"]:
            c = r.get("chain") or {}
            s["head_only_was_zero"] += bool(c.get("head_only_was_zero"))
            s["head_only_lost_damage"] += bool(c.get("head_only_lost_damage"))
    return s


def main(only):
    roster = read_json(ROOT / "data/ds2_roster.json")
    enemies, weapons = params("EnemyParam"), params("EnemyEquipWeaponParam")
    OUT.mkdir(parents=True, exist_ok=True)
    overall = {}
    for model in roster["models"]:
        chr_id = model["chr"]
        if only and chr_id not in only:
            continue
        behaviours = sorted({weapons[enemies[v["npc"]][f"equipWeaponAId0{k}"]]["behaviorId"]
                             for v in model["variants"] if v["npc"] in enemies for k in range(6)
                             if enemies[v["npc"]].get(f"equipWeaponAId0{k}", 0) in weapons})
        data = audit(chr_id, behaviours)
        write_json(OUT / f"{chr_id}.json", data)
        s = summarise(data)
        overall[chr_id] = s
        print(f"{chr_id} {model['dst']} {s}")
    write_json(OUT / "summary.json", overall)


if __name__ == "__main__":
    main(set(sys.argv[1:]))
