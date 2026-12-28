"""Offline generic weapon staging and audit. No install and no game process."""
import argparse
import json
import shutil

import mhw_weapon_moveset as mv
import mhw_melee_routes as routes
import weapon_mhw as build
import weapon_params
from soulstruct.containers import Binder

ROOT = mv.ROOT
WORK = mv.HUNTER / "melee_stage"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def check_graph(key, doc):
    graph = doc["graph"]
    start, nodes = graph["start"], graph["nodes"]
    reached, pending = set(), [start]
    estimated = measured = 0
    roles = set(mv.BASIC) | {"dodge"}
    require(nodes[start]["role"] == "idle_drawn" and nodes[start]["edges"], "empty idle")
    required = set(routes.ATTACK[key])
    while pending:
        name = pending.pop()
        if name in reached:
            continue
        reached.add(name)
        n = nodes[name]
        nid = int(name[1:].split("_")[0])
        r = n["role"]
        roles.add(r)
        clip = doc["motions"][r]
        src = clip["bank"], clip["motion"]
        offset = clip.get("from", 0)
        require(src[0] == f'wp{doc["wp"]:02d}' and
                mv.timelines(src[0])[1][src[1]].frames - offset == clip["frames"], f"{name}: source clip")
        windows = doc["attacks"].get(r, [])
        if nid in required:
            expected_motion = routes.CHAIN[key][nid] if name.endswith("_second") else routes.ATTACK[key][nid]
            struck = windows or offset  # an entry past the hit: the link motion before it carried the strike
            require(clip["motion"] == expected_motion and struck, f"{name}: missing attack")
        require(bool(windows) == n.get("attack", False), f"{name}: unexpected attack state")
        if windows:
            raw = [h for h in mv.hits(*src) if h["end"] > offset]
            require(windows == [[max(0, h["start"]-offset), h["end"]-offset] for h in raw] and
                    doc["weapon"]["motion_values"][r] == [h["mv"] for h in raw], f"{r}: source windows/MV")
            end = 0
            for a, b in windows:
                require(end <= a < b <= clip["frames"], f"{r}: invalid window")
                end = b
            # a link motion hands over at its end, so it needs no blend-out margin
            require(end <= clip["frames"] - (0 if n["auto"] == name or (n["auto"] != start and not n["edges"]) else 7) and clip.get("free_s", 999) + .001 >= end/60, f"{r}: early exit")
        tokens = set()
        for edge in n["edges"]:
            t = edge["in"]
            gate = mv.gate_of(key, edge.get("flags", [])) or ()
            require(mv.TOKEN.fullmatch(t) and (t, gate) not in tokens and not (gate and (t, ()) in tokens) and not (name == start and t in ("A", "RT^")),
                    f"{name}: shadowed/unsupported input {t}")
            tokens.add((t, gate))
            require(0 <= edge["at"] < clip["frames"]/60 - .12, f"{name}: late {edge}")
            require(bool(edge.get("lab")) != bool(edge.get("estimated")), f"{name}: timing provenance")
            if edge.get("estimated"):
                expected = .05 if name == start or clip.get("loop") or clip["motion"] == 5 or clip["motion"] in routes.HELD.get(key, ()) else round((min(windows[-1][1]+13, clip["frames"]-9) if windows else clip["frames"]*.6)/60, 3)
                require(edge["at"] == expected, f"{name}: fallback {edge} expected {expected}")
                estimated += 1
            else:
                measured += 1
            pending.append(edge["to"])
        if name != start:
            pending.append(n["auto"])
            # No-input completion must reach drawn idle, including from links.
            chain = set()
            cur = name
            while cur != start:
                require(cur not in chain, f"{name}: auto cycle")
                chain.add(cur)
                if nodes[cur]["auto"] == cur:  # repeats until an input or the stamina ends it
                    require(nodes[cur]["edges"], f"{name}: no way out")
                    break
                cur = nodes[cur]["auto"]
    require(reached == set(nodes), f"unreachable {set(nodes) - reached}")
    require(required <= {int(n[1:].split("_")[0]) for n in reached}, "missing FSM attacks")
    require(roles == set(doc["motions"]) and set(doc["attacks"]) == set(doc["weapon"]["motion_values"]) <= roles,
            "unused or missing role")
    return f'{len(roles)} clips, {len(nodes)} nodes, {len(required)} attack actions/{len(doc["attacks"])} roles, {measured} lab + {estimated} estimated'


def reserve(used, category, number, owner):
    k = category, number
    require(k not in used, f"{owner}: {k} conflicts with {used.get(k)}")
    used[k] = owner


def check_ids():
    native = weapon_params.Native()
    used = {}
    previous = read(weapon_params.OWN_SPEC)["rows"] if weapon_params.OWN_SPEC.exists() else []
    # Keep ER rows. Remove only prior MHW rows associated with the same rebuild.
    prior = {r["id"]: r["set"]["equipModelId"] for r in previous if r["param"] == "EquipParamWeapon"
             and r["name"].startswith("MHW import")}
    for r in previous:
        if r["name"].startswith("MHW ") or (r["param"] == "ItemLotParam_map" and r["id"] in prior) or (
                r["param"] == "SpEffectParam" and r["id"] in {66990599 if m == 9100 else 66990580 + (m-9100) for m in prior.values()}):
            continue
        used[r["param"], r["id"]] = "prior import"
    variants = ROOT/"data/weapons/variants.json"  # share their base weapon's icon / behavior ids on purpose
    shared = {v["id"] for v in read(variants)["weapons"]} if variants.exists() else set()
    for rid in native.table("EquipParamWeapon").rows:
        if rid not in prior and rid not in shared:
            row = native.decode("EquipParamWeapon", rid)
            for tag in ["equipModelId", "iconId", "behaviorVariationId"]:
                used[tag, row[tag]] = rid
    for i, _ in enumerate(read(ROOT/"data/weapons/er_weapons.json")["weapons"]):
        used["award", 9990500+i] = "ER"
    for aid, _ in build.switch_anims():
        used["anim", aid] = "switch"
    for path in build.datafiles():
        build.use(path)
        doc = read(path)
        w = doc["weapon"]
        for kind, val in [("equipModelId", w["model"]), ("iconId", w["icon"]["id"]),
                          ("behaviorVariationId", w["variation"]), ("award", w["award_event"])]:
            reserve(used, kind, val, path.name)
        for r in build.params():
            if path != build.GS_DATA:
                require(not native.has(r["param"], r["id"]), f'{path.name}: native {r["param"]} {r["id"]}')
                require(r["copy_from"] in native.table(r["param"]).rows, f"missing donor {r}")
                if r["param"] == "WepAbsorpPosParam":
                    paired = build.PAIRED_ABSORP if w.get("paired_style") else {}
                    require(all(r["set"].get(k) == v for k, v in paired.items()), "second piece not drawn")
                    require([v for k, v in r["set"].items() if k not in paired] == [-1]*8, "hang dummies enabled")
            reserve(used, r["param"], r["id"], path.name)
        for role, raw in doc["motions"].items():
            s = build.spec_of(raw)
            aid = s.get("id", doc["anim_base"] + doc["bank_offset"][s["bank"]] + s["motion"])
            if path == build.GS_DATA:
                used["anim", aid] = path.name
            else:
                reserve(used, "anim", aid, path.name)
        for rel, part in build.parts().items():
            if (ROOT/"mod"/rel).exists():
                require(prior.get(w["id"]) == w["model"], f"model already installed {rel}")
    build.use(build.GS_DATA)


def stage(key, generate):
    path = ROOT/f"data/weapons/mhw_{key}.json"
    build.use(path)
    doc = read(path)
    summary = check_graph(key, doc)
    w = doc["weapon"]
    spec = mv.WEAPONS[key]
    require(w["model"] == spec["model"] and bool(spec.get("left")) == (w.get("paired_style") == 3), "model/style")
    for part in build.parts().values():
        entries = {e.entry_id: e for e in Binder.from_path(part).entries}
        require(100 in entries and 200 in entries and (201 in entries) == bool(spec.get("left")), f"bad part {part}")
    if spec.get("left"):
        require(entries[200].data != entries[201].data, "left part duplicates main")
    work = WORK/key
    if generate:
        work.mkdir(parents=True, exist_ok=True)
        info = build.clips(work)
        source = ROOT/"extracted/weapons/source/NR/chr/c0000.anibnd.dcx"
        anibnd = work/source.name
        shutil.copy2(source, anibnd)
        donor = work/"nr_a23.tae"
        build.run("binder-get", source, 5000023, donor)
        build.tae(work, anibnd, info, donor, with_switch=False, pack=False)
        build.icon_images(work)
        (work/"rows.json").write_text(json.dumps(build.params(), indent=1))
    dump = work/"check.json"
    build.run("tae-dump", work/"a00_mhw.tae", "NR", "--json", dump, "--ids", f'^{doc["anim_base"]//10000}[0-9]{{4}}$')
    tae = {a["id"]: a for a in json.loads(dump.read_text(encoding="utf-8-sig"))}
    require(len(tae) == len(doc["motions"]), "unexpected TAE ids")
    require(read(work/"rows.json") == build.params(), "stale rows")
    looping = {r[0]: r[4] for r in build.roles()}
    for role, clip in doc["motions"].items():
        bank, motion = clip["bank"], clip["motion"]
        loop, offset = looping[role], clip.get("from", 0)  # MHW's own loop flag unless the data says otherwise
        aid = clip.get("id", doc["anim_base"] + doc["bank_offset"][bank] + motion)
        f = work/"clips/c0000_a00_hi"/f"a000_{aid}.hkx"
        require(f.stat().st_size > 100 and f.read_bytes() == (build.CACHE/f.name).read_bytes(), f"missing/stale {f}")
        meta = read(build.CACHE/f.with_suffix(".json").name)
        require((meta["bank"], meta["motion"], meta["start"], meta["loop"]) == (bank,motion,offset,loop), f"stale {role}")
        events = tae[aid]["events"]
        require(any(e["type"] == 0 and e["params"]["Jump Table ID"].startswith("7(") and
                    e["start"] == 0 and e["end"] >= meta["duration"] for e in events), f"{role}: JT7")
        if role in ("draw","sheathe"):
            require(any(e["type"] == 710 and e["params"]["Right Hand"] == "True" and
                        (not spec.get("left") or e["params"]["Left Hand"] == "True")
                        for e in events), f"{role}: hide")
        windows = [[round(e["start"]*60, 3),round(e["end"]*60, 3)] for e in events if e["type"] == 1]
        require(windows == doc["attacks"].get(role, []), f"{role}: TAE windows")
        require(all(int(e["params"]["Behavior Judge ID"]) == build.judge_of(role)
                    for e in events if e["type"] == 1), f"{role}: attack judge")
    print(f"{key}: {summary} OK", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("keys", nargs="*")
    parser.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    check_ids()
    for key in args.keys or routes.ATTACK:
        stage(key, args.stage)
