"""chr stream, part 1: which numbers move, the regulation rows and the DLL's json files."""
import json, re
from chr_common import *  # noqa: F401,F403

# A kept model moves when Daybreak ships any file for its number (chr, action script, sfx, sound bank) or when it shares
# a behaviour variation with one that moves (c5001 with c5000, c5402 with c5400).
MOVE = ("c2240 c2250 c2710 c5000 c5001 c5020 c5060 c5270 c5350 c5370 c5400 c5401 c5402 c6300 c8200 c8300 c8320 c8330 c8360 c8400 "
        "c8410 c8500 c9525 c9526 c9527").split()
MODELS = {m: f"c{6900+i}" for i, m in enumerate(MOVE)}   # numbers never shift: a dropped character only leaves a gap
_kept = {e["model"] for e in CONTENT["keep"]}
MOVE = [m for m in MOVE if m in _kept]; MODELS = {m: MODELS[m] for m in MOVE}
SPEFFECT = {6013000: 6991300}          # Mist Noble's hit effect
BULLET = {92710000: 96902000}          # Crystal Golem
CLONES = (960, 980)                    # NpcParam clones of the old encounters (id // 10**6): rebuilt by stream encounters


def num(m): return int(m[1:])


def specs():
    src = collections.defaultdict(set)
    for p in (ROOT/"extracted/sekiro/roster_specs").glob("*.json"):
        for r in json.loads(p.read_text(encoding="utf8")).get("rows", []): src[r.get("param"), r.get("id")].add(p.stem)
    return src


def build(db, ours, van):
    src, dropped = specs(), set(CONTENT["drop_models"])
    new = lambda t: [i for i in ours.raw(t) if i not in van.raw(t)]
    free = lambda t, i: not any(i in r.raw(t) for r in (db, ours, van))
    dbnew = lambda t: {i for i in db.raw(t) if i not in van.raw(t)}
    foreign = lambda t, i: bool(src[(t, i)]) and src[(t, i)] <= dropped       # the lead never takes these
    rows, edit, drop, maps = [], [], [], {}

    # --- NpcParam / NpcThinkParam: 69NN0000 (one kept definition per model; two share c5001's rows)
    npc, think, spawn_ids = {}, {}, {}
    for e in CONTENT["keep"]:
        if e["model"] not in MODELS: continue
        n = num(MODELS[e["model"]])*10000
        npc[e["npc"]] = n; think[e["think"]] = n
        spawn_ids[e["id"]] = dict(model=MODELS[e["model"]], npc_param=n, think_param=n, old=dict(model=e["model"], npc_param=e["npc"], think_param=e["think"]))
    for e in CONTENT["keep"]:     # a model of its own that uses a moved character's rows (Iudex Gundyr phase 2)
        if e["model"] in MODELS or e.get("npc") not in npc: continue
        spawn_ids[e["id"]] = dict(model=e["model"], npc_param=npc[e["npc"]], think_param=think.get(e["think"], e["think"]), old=dict(model=e["model"], npc_param=e["npc"], think_param=e["think"]))
    assert len(set(npc.values())) == len(npc) == len(MODELS), "one NpcParam row per moved model expected"
    maps["NpcParam"], maps["NpcThinkParam"] = npc, think

    # --- behaviour variations: 69NN0, only where Daybreak put rows of its own into the variation
    shared = collections.defaultdict(list)
    for m in MOVE:
        old = next(o for o, n in npc.items() if n == num(MODELS[m])*10000)
        shared[ours.row("NpcParam", old)["behaviorVariationId"]].append(m)
    theirs = {(i-2*10**8)//1000 for i in dbnew("BehaviorParam") if 2*10**8 <= i < 3*10**8}
    var = {v: num(MODELS[ms[0]])*10 for v, ms in shared.items() if v in theirs}
    beh = {i: 2*10**8+var[(i-2*10**8)//1000]*1000+i % 1000 for i in new("BehaviorParam") if (i-2*10**8)//1000 in var}
    maps["BehaviorParam"] = beh

    # --- attacks whose id Daybreak uses: 69NNxxx
    atk = {}
    db_atk = db.raw("AtkParam_Npc")
    for i in new("AtkParam_Npc"):
        m = f"c{i//1000}"
        if m in MODELS and i in db_atk and db_atk[i] != ours.raw("AtkParam_Npc")[i] and not src[("AtkParam_Npc", i)]:
            atk[i] = num(MODELS[m])*1000+i % 1000
    maps["AtkParam_Npc"], maps["Bullet"], maps["SpEffectParam"] = atk, dict(BULLET), dict(SPEFFECT)

    # --- grabs: AtkChrId / DefChrId and ids Daybreak uses. defAnimId (71xxx -> 79xxx) of rows that keep their id is set by
    # the lead's regulation merge (weapons/throw_anims.json); only the rows moved here carry it themselves.
    f = ROOT/"extracted/daybreak/weapons/throw_anims.json"
    anim = {int(a): b for a, b in json.loads(f.read_text(encoding="utf8"))["defAnimId"].items()} if f.exists() else {71000+k*10: 79000+k*10 for k in range(11)}
    throw, chrs = {}, {num(a): num(b) for a, b in MODELS.items()}
    for i in new("ThrowParam"):
        if foreign("ThrowParam", i): continue
        r = ours.row("ThrowParam", i); s = {}
        for k in ("AtkChrId", "DefChrId"):
            if r[k] in chrs: s[k] = chrs[r[k]]
        if i in db.raw("ThrowParam") and db.raw("ThrowParam")[i] != ours.raw("ThrowParam")[i]:
            c = r["AtkChrId"] or r["DefChrId"]
            if c not in chrs: raise SystemExit(f"ThrowParam {i}: clash of an unmoved character {c}")
            if r["defAnimId"] in anim: s["defAnimId"] = anim[r["defAnimId"]]
            throw[i] = i//10**6*10**6+chrs[c]*100+i % 100; rows.append(dict(param="ThrowParam", id=throw[i], copy_from=i, **{"from": "ours"}, set=s))
        elif s: edit.append(dict(param="ThrowParam", id=i, set=s))
    maps["ThrowParam"] = throw

    # --- emit
    put = lambda t, a, b, s: rows.append(dict(param=t, id=b, copy_from=a, **{"from": "ours"}, set=s))
    vf = lambda r: {"behaviorVariationId": var[r["behaviorVariationId"]]} if r["behaviorVariationId"] in var else {}
    for a, b in sorted(npc.items()): put("NpcParam", a, b, vf(ours.row("NpcParam", a)))
    for a, b in sorted(think.items()): put("NpcThinkParam", a, b, {})
    ref = {0: atk, 1: BULLET, 2: SPEFFECT}
    for a, b in sorted(beh.items()):
        r = ours.row("BehaviorParam", a); s = {"variationId": b//1000-2*10**5}
        if r["refId"] in ref[r["refType"]]: s["refId"] = ref[r["refType"]][r["refId"]]
        put("BehaviorParam", a, b, s)
    for a, b in sorted(atk.items()): put("AtkParam_Npc", a, b, {})
    for a, b in BULLET.items(): put("Bullet", a, b, {})
    for a, b in SPEFFECT.items(): put("SpEffectParam", a, b, {})
    # rows that stay but point at something that moved
    for i in new("BehaviorParam"):
        if i in beh or foreign("BehaviorParam", i): continue
        r = ours.row("BehaviorParam", i)
        if r["refType"] in ref and r["refId"] in ref[r["refType"]]: edit.append(dict(param="BehaviorParam", id=i, set={"refId": ref[r["refType"]][r["refId"]]}))
    for i in new("AtkParam_Npc"):
        if foreign("AtkParam_Npc", i): continue
        r = ours.row("AtkParam_Npc", i); s = {k: SPEFFECT[v] for k, v in r.items() if k.startswith("spEffectId") and v in SPEFFECT}
        if s:
            hit = [x for x in rows if x["param"] == "AtkParam_Npc" and x["copy_from"] == i]
            if hit: hit[0]["set"].update(s)
            else: edit.append(dict(param="AtkParam_Npc", id=i, set=s))
    # our other rows in the moved groups go: they would add behaviour to Daybreak's characters
    leftover = []
    for i in new("NpcParam"):
        if i in npc or i//10**6 in CLONES or foreign("NpcParam", i): continue
        r = ours.row("NpcParam", i)
        if r["behaviorVariationId"] in var: leftover.append(i)
    for t, ids in maps.items():
        gone = list(ids)+(leftover if t == "NpcParam" else [])
        drop += [dict(param=t, id=i) for i in sorted(gone) if i not in db.raw(t)]
    for r in rows:
        if not free(r["param"], r["id"]): raise SystemExit(f"{r['param']} {r['id']} is not free")
    keys = [(r["param"], r["id"]) for r in rows]
    assert len(keys) == len(set(keys))
    remap = dict(models=MODELS, npc=npc, think=think, behavior_variation=var, spawn=spawn_ids, params=maps, removed_npc=leftover,
                 throw_def_anim=anim, comment="old -> new. params: row id maps. drop in rows.json = our row is not carried under the old id; Daybreak's row stays.")
    return remap, dict(rows=rows, edit=edit, drop=drop)


def write_json(p, d, indent=1):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(d, indent=indent, ensure_ascii=False)+"\n", encoding="utf8")


def program_files(remap):
    """boss.json / params.json / scaling_runtime.json with the new numbers (what the DLL and the build tools read)."""
    done = []; remap["catalog_spawn"] = []     # entries whose spawn block is (also) in data/enemies.json
    cat = {e["id"]: e for e in json.loads((ROOT/"data/enemies.json").read_text(encoding="utf8"))["entries"]}
    kept = {e["id"] for e in CONTENT["keep"]}
    for id_, new in remap["spawn"].items():
        e = cat[id_]
        if "spawn" in e: remap["catalog_spawn"].append(id_)
        p = ROOT/e["definition"]; d = json.loads(re.sub(r"(?m)^\s*//.*$", "", p.read_text(encoding="utf-8-sig")))
        s = d["spawn"]; o = new["old"]
        if (s["model"], s["npc_param"], s["think_param"]) != (o["model"], o["npc_param"], o["think_param"]): raise SystemExit(f"{id_}: boss.json differs from content.json")
        s.update({k: new[k] for k in ("model", "npc_param", "think_param")})
        write_json(OUT/"root"/e["definition"], d, 2); done.append(e["definition"])
    p = ROOT/"data/scaling_runtime.json"; d = json.loads(p.read_text(encoding="utf8"))
    d["effects"] = [remap["params"]["SpEffectParam"].get(i, i) for i in d["effects"]]

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "npc" and v in remap["npc"] and x.get("registry") in kept: x[k] = remap["npc"][v]
                else: walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
    walk(d); write_json(OUT/"root/data/scaling_runtime.json", d); done.append("data/scaling_runtime.json")
    return done


def verify(remap, spec):
    """Simulate the merge and follow each moved character: NpcParam -> variation -> behaviour -> attack / bullet / effect."""
    db, ours, van = regs(); bad, n = [], collections.Counter()
    made = {(r["param"], r["id"]): r for r in spec["rows"]}; ed = {(r["param"], r["id"]): r["set"] for r in spec["edit"]}
    enc = lambda t, s, b: bytes(ours.table(t).schema.encode(s, b))
    def merged(t, i):
        if (t, i) in made: r = made[(t, i)]; b = enc(t, r["set"], ours.raw(t)[r["copy_from"]][0])
        elif i in db.raw(t): b = db.raw(t)[i][0]
        elif i in ours.raw(t): b = ours.raw(t)[i][0]
        else: return None
        return enc(t, ed[(t, i)], b) if (t, i) in ed else b
    back = {v: k for k, v in SPEFFECT.items()}
    for (t, i), r in made.items():      # only the named fields may differ from our row
        a, b = ours.row(t, r["copy_from"]), ours.table(t).schema.decode(merged(t, i)); n["rows"] += 1
        diff = {k: b[k] for k in a if a[k] != b[k]}
        if any(diff.get(k, r["set"].get(k)) != r["set"].get(k) for k in set(diff) | set(r["set"])) : bad.append(f"{t} {i}: {diff}")
    for old, new in remap["npc"].items():
        o = ours.row("NpcParam", old)["behaviorVariationId"]; v = ours.table("NpcParam").schema.decode(merged("NpcParam", new))["behaviorVariationId"]
        base, dst = 2*10**8+o*1000, 2*10**8+v*1000
        have = {i-base for i in ours.raw("BehaviorParam") if base <= i < base+1000}
        ids = set(db.raw("BehaviorParam")) | set(ours.raw("BehaviorParam")) | {i for t, i in made if t == "BehaviorParam"}
        if {i-dst for i in ids if dst <= i < dst+1000} != have: bad.append(f"NpcParam {new}: behaviours differ from {old}")
        for j in have:
            a = ours.row("BehaviorParam", base+j); b = ours.table("BehaviorParam").schema.decode(merged("BehaviorParam", dst+j)); n["behaviours"] += 1
            t = {0: "AtkParam_Npc", 1: "Bullet", 2: "SpEffectParam"}.get(a["refType"])
            if not t or a["refId"] not in ours.raw(t): n["no target in our file either"] += 1; continue
            x, y = ours.row(t, a["refId"]), merged(t, b["refId"])
            y = y and {k: back.get(w, w) if k.startswith("spEffectId") else w for k, w in ours.table(t).schema.decode(y).items()}
            if x != y: bad.append(f"{t}: {a['refId']} -> {b['refId']} (behaviour {dst+j}) is not our row")
    return bad, dict(n)


def main():
    remap, spec = build(*regs())
    files = program_files(remap)
    write_json(OUT/"remap.json", remap); write_json(OUT/"rows.json", spec)
    c = collections.Counter(r["param"] for r in spec["rows"])
    print("rows", dict(c), "| edit", dict(collections.Counter(r["param"] for r in spec["edit"])), "| drop", dict(collections.Counter(r["param"] for r in spec["drop"])))
    print("variations", remap["behavior_variation"], "removed npc", remap["removed_npc"]); print("json files", len(files), "spawn in enemies.json:", remap["catalog_spawn"])
    return remap, spec


if __name__ == "__main__": main()
