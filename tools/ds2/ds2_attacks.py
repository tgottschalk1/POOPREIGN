"""DARK SOULS II attack data per clip: which damage / bullet rows a TAE hit (2200) or shot (2300) event uses.

Derived from the owner's data (Pursuer c3180, checked against every hit / shot event; see IMPORT_PROGRESS.md):
    attack clips are a<SS>_<GG>_<IIII> with SS = 65; the decade of GG picks the behaviour table of the enemy's
    behaviour id (EnemyEquipWeaponParam.behaviorId): 0x -> EnemyBehaviorParam, 1x -> EnemyBehaviorSecondParam,
    2x -> EnemyBehaviorThirdParam, action = GG % 10. EnemyComboBehaviorParam combos whose AttackMotionId == GG override
    it: a 2200 event's ID is the combo stage (AttackId0<ID+1>, AttackMoveId / AttackRange of that stage); the clip's
    variant digit (a65_GG_1vs0) picks among the combos' distinct stage rows.
    Otherwise 2200 ID -> action DamageId0<ID>, 2300 f0 -> action BulletId0<f0>.
    EnemyDamageParam rows chain through childDamage (several hit shapes per window).

    tools/.venv/Scripts/python.exe tools/ds2/ds2_attacks.py c3180 [behaviour id]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import SRC, params, read_json  # noqa: E402

TABLES = {0: "EnemyBehaviorParam", 1: "EnemyBehaviorSecondParam", 2: "EnemyBehaviorThirdParam"}


def group_of(anim_id):
    """(SS, GG) of a clip id."""
    return anim_id // 1000000, anim_id // 10000 % 100


def action(behavior, anim_id):
    """('combo', combo index, row) / ('action', table, index, fields) for an attack clip, or None."""
    ss, gg = group_of(anim_id)
    if ss != 65:
        return None
    combos = params("EnemyComboBehaviorParam").get(behavior, {})
    hits = [k for k in range(16) if combos.get(f"combo{k}AttackMotionId") == gg]
    if hits:
        return ("combo", hits, combos)
    table = TABLES.get(gg // 10)
    row = params(table).get(behavior, {}) if table else {}
    if not row:
        return None
    a = gg % 10
    return ("action", table, a, {k[len(f"action{a}"):]: v for k, v in row.items() if k.startswith(f"action{a}")}
            | {k.replace(f"Action{a}", ""): v for k, v in row.items() if k.startswith(f"fAction{a}")})


def behaviour_ids(chr_id):
    """Behaviour ids of every EnemyParam row of a model (through its equipped weapons)."""
    weapons = params("EnemyEquipWeaponParam")
    return sorted({weapons[e[f"equipWeaponAId0{k}"]]["behaviorId"] for e in params("EnemyParam").values()
                   if e["modelId"] == int(chr_id[1:]) for k in range(6) if e.get(f"equipWeaponAId0{k}", 0) in weapons})


def dash(chr_id, gg):
    """(speed m/s, timeout s) of the attack dash of motion group GG (its BladeDash clip a65_GG_1011), or None:
    the combo's first-stage AttackMoveId, else the behaviour action's AttackWalkMoveAttack -> EnemyAttackMoveParam."""
    moves = params("EnemyAttackMoveParam")
    for b in behaviour_ids(chr_id):
        combos = params("EnemyComboBehaviorParam").get(b, {})
        ids = [combos.get(f"combo{k}AttackMoveId01", 0) for k in range(16) if combos.get(f"combo{k}AttackMotionId") == gg]
        a = action(b, 65000000 + gg * 10000 + 1010)
        if a and a[0] == "action":
            ids.append(a[3].get("AttackWalkMoveAttack", 0))
        for m in ids:
            row = moves.get(m, {})
            if row.get("fAttackDashSpeed", 0) > 0:
                return row["fAttackDashSpeed"], row.get("fAttackTimeOut", 0)
    return None


def damage_chain(damage_id):
    rows, d = [], params("EnemyDamageParam")
    seen = set()
    while damage_id and damage_id > 0 and damage_id in d and damage_id not in seen:
        seen.add(damage_id)
        rows.append((damage_id, d[damage_id]))
        damage_id = d[damage_id].get("childDamage", 0)
    return rows


def resolve(behavior, anim_id, event):
    """{'damage': [(id, row)...], 'bullet': id, 'move': attack move id, 'range': m} for one 2200 / 2300 event."""
    a = action(behavior, anim_id)
    if not a:
        return {"error": "not an attack clip"}
    p = event.get("params", {})
    if a[0] == "combo":
        stage = int(p.get("ID", 0)) + 1
        combo = a[2]
        # clip a65_GG_1vs0 = stage s, variant v of the motion: variant v is the v-th distinct AttackId0<s> among the
        # combos using this motion, in combo order (Pursuer Attack_10_3_2 = combo1's 131800040, Attack_10_3_1 = 0030)
        variant = anim_id % 10000 // 100 % 10
        ids = list(dict.fromkeys(combo.get(f"combo{k}AttackId{stage:02d}", -1) for k in a[1]
                                 if combo.get(f"combo{k}AttackId{stage:02d}", -1) > 0))
        did = ids[min(variant, len(ids) - 1)] if ids else -1
        k = next((k for k in a[1] if combo.get(f"combo{k}AttackId{stage:02d}") == did), a[1][0])
        # A combo stage carries its own shot: EnemyComboBehaviorParam has combo<k>BulletId01-04 beside the AttackIds.
        # Without this a 2300 event inside a combo-claimed motion group resolved to no bullet at all and the shot was
        # dropped (Giant Lord 65101120 / 65111030, Sir Alonne 65121010).
        out = {"kind": "combo", "combos": a[1], "stage": stage, "damage": damage_chain(did) if event["type"] == 2200 else [],
               "damage_id": did, "move": combo.get(f"combo{k}AttackMoveId{stage:02d}", 0),
               "range": combo.get(f"combo{k}AttackRange{stage:02d}")}
        if event["type"] != 2200:
            out["bullet"] = combo.get(f"combo{k}BulletId{stage:02d}", -1)
        return out
    _, table, index, f = a
    out = {"kind": "action", "table": table, "action": index, "move": f.get("AttackWalkMoveAttack", 0), "range": f.get("AttackRange"),
           "invincible": f.get("AttackInvincible", 0), "reload": (f.get("ReloadTimeMin", 0), f.get("ReloadTimeMax", 0))}
    if event["type"] == 2200:
        out["damage"] = damage_chain(f.get(f"DamageId{int(p.get('ID', 0)):02d}", -1))
        grab = f.get(f"GrabDamageId{int(p.get('ID', 0)):02d}", -1)
        if grab and grab > 0:
            out["grab"] = damage_chain(grab)
    else:
        out["bullet"] = f.get(f"BulletId{int(p.get('f0', 0)):02d}", -1)
    return out


def main():
    chr_id = sys.argv[1]
    behavior = int(sys.argv[2]) if len(sys.argv) > 2 else int(chr_id[1:]) * 100
    bullets = params("EnemyBulletParam")
    ok = bad = 0
    for a in read_json(SRC / chr_id / "tae.json"):
        for e in a["events"]:
            if e["type"] not in (2200, 2300):
                continue
            r = resolve(behavior, a["id"], e)
            good = bool(r.get("damage")) if e["type"] == 2200 else r.get("bullet", -1) in bullets
            ok += good
            bad += not good
            dmg = [(i, row.get("damage01"), row.get("hitDummyPolyId"), row.get("radius"), row.get("length")) for i, row in r.get("damage", [])]
            print(f"{'OK ' if good else 'BAD'} {a['id']} {e['type']} {e['start']:.3f}-{e['end']:.3f} {r.get('kind')} "
                  f"{r.get('table', '')}{r.get('action', r.get('stage', ''))} dmg {dmg} bullet {r.get('bullet', '')} move {r.get('move')} range {r.get('range')}")
    print(f"{ok} resolved, {bad} unresolved")


if __name__ == "__main__":
    main()
