"""Give variant clips (1003xxx / 2003xxx / ...) the source cooldowns their base clip has.

    python tools/ds3/fix_variant_cooldowns.py [--dry] [bosses/...ai.json ...]

DS3 goals call SetCoolTime with the base animation id (3004) and the engine applies it to whichever animation group
the variant plays (2003004). ds3_ai.py copied the goal's keys as written, but BossController looks cooldowns up by the
exact clip it played (boss_ai.cpp PlayAttack / cooldownLeft_), so no variant enemy ever had a working cooldown: one clip
could take 56-96 % of every pick (Ghru talisman 2003004, owner 2026-12-08 "sits there doing nothing for a bit").
For every attack clip >= 1000000 whose base id has a cooldown (and weight) and whose own id has none, the variant id
gets the same values. Idempotent; prints what it changed.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def fix(path, dry=False):
    a = json.loads(path.read_text(encoding="utf-8"))
    cd, cw = a.get("source_cooldowns") or {}, a.get("source_cooldown_weights") or {}
    added = []
    for key_id, att in a.get("attacks", {}).items():
        clip = (att.get("animation") or int(key_id)) if isinstance(att, dict) else 0
        if clip < 1000000:
            continue
        base, key = str(clip % 1000000), str(clip)
        if base in cd and key not in cd:
            cd[key] = cd[base]
            if base in cw and key not in cw:
                cw[key] = cw[base]
            added.append(key)
    if added and not dry:
        a["source_cooldowns"], a["source_cooldown_weights"] = cd, cw
        path.write_text(json.dumps(a, indent=2), encoding="utf-8")
    return sorted(set(added))


if __name__ == "__main__":
    dry = "--dry" in sys.argv
    paths = [Path(p) for p in sys.argv[1:] if not p.startswith("--")] or sorted(ROOT.glob("bosses/*/*/ai*.json"))
    total = 0
    for p in paths:
        added = fix(p, dry)
        if added:
            total += 1
            print(f"{p.relative_to(ROOT) if p.is_absolute() else p}: {', '.join(added)}")
    print(f"{total} tables {'would change' if dry else 'changed'}")
