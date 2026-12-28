"""Independent read-only replay of the balance edits, including prior NPC clones."""
import sys
sys.dont_write_bytecode = True

from copy import deepcopy
from hashlib import sha256
from math import isclose

from balance_stream import DATA, TARGETS, validate, require, optional
from balance_measure import ROOT, WORK, OUT, SLOTS, BOSSES, reg, read, matches
import lotf_overlay


def check_rejections(summary, vanilla, targets, keep, hk):
    bosses = [s for s in summary if s["role"] in BOSSES and s["keys"][0] in keep]
    sample = bosses[0]

    def reject(group, ts, reason):
        try:
            validate(group, vanilla["samples"], ts, keep, vanilla["players"], hk)
        except ValueError as exc:
            require(reason in str(exc), (reason, str(exc)))
            return
        raise AssertionError(reason)

    reject([sample], {}, "actor_hp")
    reject([{**sample, "hp": 1}], targets, "Out of band")
    reject([{**sample, "hp": 1000000}], targets, "Out of band")
    troop = deepcopy(sample)
    troop["role"] = "enemy"
    for member in troop["actors"]:
        member["peak_hit"] = 0
    reject([troop, sample], targets, "Below strongest ordinary")
    print("Passed rejection tests for missing, low, high and weaker-than-ordinary targets")


def main():
    targets = read(TARGETS)["targets"]
    runtime = read(OUT/"root/data/scaling_runtime.json")
    audit = read(OUT/"audit.json")
    vanilla = read(OUT/"vanilla.json")
    for path, digest in audit["inputs"].items():
        require(sha256((ROOT/path).read_bytes()).hexdigest() == digest, f"Regenerate after {path}")
    keep = {r["id"]: r for r in (*read(DATA/"daybreak/content.json")["keep"], *lotf_overlay.kept())}
    hk = {"hk."+p.name for p in (ROOT/"mod/hollow_knight").iterdir() if p.is_dir()}
    require(targets.keys() == keep.keys() | hk == runtime["matchups"].keys(), "Roster mismatch")
    check_rejections(audit["fights"], vanilla, targets, keep, hk)
    for key in hk:
        rec = runtime["matchups"][key]
        require(isclose(rec["native_per_source_hp"]*rec["source_fight_hp"], targets[key]["fight_hp"]), key)
    ours, version = reg.tables(ROOT/"mod")
    db, _ = reg.tables(reg.DB)
    game, _ = reg.tables(reg.GAME)
    changes = read(OUT/"rows.json")
    applied = {}
    for name in ("NpcParam", "SpEffectParam"):
        schema = reg.schema_for(ROOT, "NR", name, version)
        source = reg.Raw(ours[name]).by_id
        dependency = reg.Raw(db[name]).by_id
        original = reg.Raw(game[name]).by_id
        merged = {i: r[2] for i, r in source.items() if i not in original and
                  not (name == "NpcParam" and i//10**6 in (960, 980))}
        merged.update({i: r[2] for i, r in dependency.items()})
        for stream in ("chr", "weapons", "lotf", "encounters", "hk", "balance"):
            data = optional(WORK/stream/"rows.json")
            for action in ("rows", "edit", "drop"):
                for r in data.get(action, []):
                    if r["param"] != name:
                        continue
                    i = r["id"]
                    if stream == "balance":
                        require(i not in original and i not in dependency, f"Foreign edit {name} {i}")
                        if action == "rows":
                            require(i not in merged, f"Duplicate ID {name} {i}")
                    if action == "drop":
                        merged.pop(i, None)
                        continue
                    parent = r.get("copy_from", i)
                    raw = source[parent][2] if r.get("from") == "ours" else merged[parent]
                    merged[i] = schema.encode(r.get("set", {}), raw)
        require(len(merged) <= 65535, f"PARAM overflow {name}")
        if name == "NpcParam":
            needed = {r["id"] for r in changes["edit"]}
        else:
            needed = {f[k] for f in applied["NpcParam"].values() for k in SLOTS if f[k] > 0}
        applied[name] = {i: schema.decode(merged[i]) for i in needed if i in merged}
    effects = applied["SpEffectParam"]
    placements = runtime["daybreak"]["placements"]
    for i, record in placements.items():
        f = applied["NpcParam"][int(i)]
        rates = matches.effect_rates(f, effects)
        require(abs(rates["maxHpRate"]*f["hp"]-record["actor_hp"]) < .001, i)
        if record["typical_hit"]:
            require(record["attack_effect"] in runtime["effects"], i)
            for k in matches.ATTACK_RATES:
                require(isclose(rates[k], record["attack_multiplier"], rel_tol=1e-5), (i, k))
    for key, record in targets.items():
        if "host_npc" in record:
            f = applied["NpcParam"][record["host_npc"]]
            require(isclose(matches.effective_hp(f, effects), record["fight_hp"]), key)
        for placement in record["placements"]:
            if key not in hk:
                require(placements[str(placement["npc"])] == placement, key)
    print(f"Passed {len(targets)} targets, {len(hk)} source conversions, {len(placements)} placements, "
          f"{len(changes['edit'])} encoded NPCs and {len(changes['rows'])} private effects")
    if audit["stale_drops"]:
        print("Stale encounter plan, rerun after runs rebuild:", audit["stale_drops"])


if __name__ == "__main__":
    main()

