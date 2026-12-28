"""Risk of Rain 2 entity states -> what an attack does, from the RoR2.dll IL scan (extracted/ror2/il_entitystates.json)
and the bundles' EntityStateConfiguration overrides.

    analyze("EntityStates.LemurianMonster.ChargeFireball", configs) -> {
        "steps": [{"state", "anims": [(layer, state name)], "kind": None|"melee"|"blast"|"projectile"|"bullet",
                   "fire_in": method, "hit_params": ["Bite.hitBoxActive"], "muzzles": [...], "hitbox_groups": [...],
                   "fields": {...}}, ...]}         # the state and the states it chains into (constructor calls)

Fields = .cctor/.ctor literal defaults along the base-class chain, overridden by EntityStateConfiguration values.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_il = None


def il():
    global _il
    if _il is None:
        _il = {t["name"]: t for t in json.loads((ROOT / "extracted/ror2/il_entitystates.json").read_text())["types"]}
    return _il


def chain(name):
    out = []
    while name in il():
        out.append(il()[name])
        name = il()[name]["base"]
    return out


def _num(v):
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        try:
            return float(v)
        except ValueError:
            return v
    return v


def fields(name, configs):
    values = {}
    for t in reversed(chain(name)):  # base first, derived overrides
        values.update(t["defaults"])
        cfg = configs.get(t["name"], {})
        values.update({k: _num(v) for k, v in cfg.items()})
    return values


FRAMEWORK = {"EntityStates.BaseState", "EntityStates.EntityState", "EntityStates.GenericCharacterMain", "EntityStates.BaseCharacterMain"}
PLAY = ("PlayAnimation", "PlayCrossfade", "PlayAnimationOnAnimator")
FIRE = {"OverlapAttack::Fire": "melee", "BlastAttack::Fire": "blast", "BulletAttack::Fire": "bullet",
        "ProjectileManager::FireProjectile": "projectile", "ProjectileManager::FireProjectileWithoutDamageType": "projectile",
        "ProjectileManager::FireProjectileServer": "projectile"}


def _resolve(tok, values):
    """String value of a token: literal, or a field holding a string / 'hash:Name'."""
    kind, val = tok[0], tok[1]
    if kind == "lit" and isinstance(val, str):
        return val
    if kind in ("ldsfld", "ldfld"):
        v = values.get(val.split("::")[-1])
        if isinstance(v, str):
            return v[5:] if v.startswith("hash:") else v
    return None


def methods(name):
    """Effective method streams (most derived override wins), with the declaring type."""
    seen, out = set(), []
    for t in chain(name):
        if t["name"] in FRAMEWORK:
            continue
        for m, stream in t["methods"].items():
            base = m.split("#")[0]
            if base in seen and base not in ("OnEnter", "FixedUpdate", "OnExit", "Update"):
                continue
            if base in seen:
                continue
            seen.add(base)
            out.append((t["name"], base, stream))
        # also keep base OnEnter when the derived one calls base.OnEnter (always in RoR2): include all levels
    extra = []
    for t in chain(name)[1:]:
        for m, stream in t["methods"].items():
            if m.split("#")[0] in ("OnEnter", "FixedUpdate") and t["name"].startswith("EntityStates.") and \
                    t["name"] not in ("EntityStates.EntityState", "EntityStates.BaseState"):
                extra.append((t["name"], m.split("#")[0], stream))
    return out + [e for e in extra if e not in out]


def step(name, configs):
    values = fields(name, configs)
    info = {"state": name, "anims": [], "rate_anims": [], "kind": None, "fire_in": None, "hit_params": [], "muzzles": [], "next": [],
            "hitbox_groups": [], "literals": [], "fields": {k: v for k, v in values.items() if isinstance(v, (int, float, str)) or (isinstance(v, dict) and "object" in v)}}
    for owner, method, stream in methods(name):
        recent = []
        for tok in stream:
            kind = tok[0]
            if kind in ("call", "new"):
                callee = tok[1]
                short = callee.split("::")[-1]
                strings = [s for s in (_resolve(t, values) for t in recent[-8:]) if s]
                if short in PLAY and strings:
                    rate = any(x.endswith("playbackRate") for x in strings)
                    strings = [x for x in strings if not x.endswith("playbackRate")] or strings
                    layer = strings[0] if len(strings) >= 2 else "Body"
                    state = strings[1] if len(strings) >= 2 else strings[0]
                    if not state.endswith("playbackRate"):
                        info["anims"].append((layer, state))
                        if rate:  # Unity stretches the clip over the state's duration (PlayAnimationOnAnimator)
                            info["rate_anims"].append(state)
                elif short == "GetFloat" and strings and strings[-1].endswith("hitBoxActive"):
                    info["hit_params"].append(strings[-1])
                elif short in ("FindChild", "SimpleMuzzleFlash", "FindChildIndex") and strings:
                    info["muzzles"].append(strings[-1])
                elif short in ("FindHitBoxGroup",) and strings:
                    info["hitbox_groups"].append(strings[-1])
                else:
                    for key, k in FIRE.items():
                        if callee.endswith(key):
                            info["kind"] = info["kind"] or k
                            info["fire_in"] = info["fire_in"] or method
                if kind == "new" and short == ".ctor":
                    t = callee.split("::")[0]
                    if t.startswith("EntityStates.") and t in il() and t != name and _is_state(t):
                        info["next"].append(t)
                recent = []
                continue
            recent.append(tok)
            if kind == "lit" and isinstance(tok[1], str):
                info["literals"].append(tok[1])
    # Configured string fields that name animations / hitbox groups (BasicMeleeAttack & co.)
    for k, v in values.items():
        if not isinstance(v, str) or v.startswith("hash:"):
            continue
        lk = k.lower()
        if lk in ("hitboxgroupname",):
            info["hitbox_groups"].append(v)
        if lk in ("hitboxactiveparameter", "hitboxactiveparametername"):
            info["hit_params"].append(v)
    if not info["hit_params"]:
        for layer, st in info["anims"]:
            info.setdefault("guess_params", []).append(f"{st}.hitBoxActive")
    info["muzzles"] = list(dict.fromkeys(info["muzzles"]))
    info["next"] = list(dict.fromkeys(info["next"]))
    return info


def _is_state(t):
    return any(c["name"] in ("EntityStates.EntityState",) for c in chain(t))


def analyze(name, configs, depth=4):
    steps, todo, seen = [], [name], set()
    while todo and len(steps) < depth:
        s = todo.pop(0)
        if s in seen:
            continue
        seen.add(s)
        info = step(s, configs)
        steps.append(info)
        todo.extend(n for n in info["next"] if n not in seen)
    return {"steps": steps}


if __name__ == "__main__":
    import sys
    for n in sys.argv[1:]:
        print(json.dumps(analyze(n, {}), indent=1)[:3000])
