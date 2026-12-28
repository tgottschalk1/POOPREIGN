"""Hollow Knight / Silksong fights in runs: which map holds which fight (docs/DAYBREAK_RUN_DESIGN.md).

    tools/.venv/Scripts/python.exe tools/daybreak/hk_arenas.py      (re)write data/daybreak/hk_arenas.json, keeping "ready" """
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/"data/daybreak/hk_arenas.json"
NIGHT1 = "hornet_sentinel failed_champion watcher_knights white_defender soul_tyrant grey_prince_zote great_nailsage_sly silksong_widow silksong_last_judge silksong_trobbio silksong_seth".split()
NIGHT2 = "pure_vessel nightmare_king_grimm absolute_radiance sisters_of_battle silksong_cogwork_dancers silksong_karmelita silksong_grand_mother_silk silksong_lost_lace".split()
EVERGAOL = {4660: ["lost_kin", "winged_nosk"], 4670: ["paintmaster_sheo", "silksong_savage_beastfly"], 4680: ["god_tamer", "silksong_moorwing"]}

# Terraria fights on the same decks (src/lab/terraria.*): key = arena file name. Pre-hardmode bosses are night 1, the rest night 2.
TERRARIA = {1: "king_slime eye_of_cthulhu eater_of_worlds brain_of_cthulhu queen_bee skeletron deerclops".split(),
            2: "queen_slime the_twins the_destroyer skeletron_prime plantera golem duke_fishron empress_of_light lunatic_cultist moon_lord".split()}
TERRARIA_MAPS = [*range(4872, 4880), *range(4881, 4890)]
FALLBACK = {1: "hornet_sentinel", 2: "pure_vessel"}   # fought on the same deck where tModLoader is missing


def terraria(key): return key.startswith("terraria_")


def file(key): return key if terraria(key) else "hollow_knight_"+key


def add_terraria(data):
    have = {e["boss"] for e in data["night"]}; keys = [(n, "terraria_"+k) for n, ks in TERRARIA.items() for k in ks]; assert len(keys) == len(TERRARIA_MAPS)
    data["night"] += [dict(map=m, night=n, boss=k, name=arena(k)["name"], ready=False) for m, (n, k) in zip(TERRARIA_MAPS, keys) if k not in have]
    return data


def arena(key):
    return json.loads((ROOT/f"data/arenas/{file(key)}.json").read_text(encoding="utf8"))


def load():
    return json.loads(OUT.read_text(encoding="utf8"))


def save(data):
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False)+"\n", encoding="utf8", newline="\n")


def main():
    old = load() if OUT.exists() else {}
    ready = {(e["map"], e["boss"]) for k in ("night", "evergaol") for e in old.get(k, []) if e.get("ready")}
    row = lambda number, key, **more: dict(map=number, **more, boss=key, name=arena(key)["name"], ready=(number, key) in ready)
    save(dict(night=[row(4850+i, k, night=n) for i, (n, k) in enumerate([(2, k) for k in NIGHT2]+[(1, k) for k in NIGHT1])],
              evergaol=[row(m, k) for m, keys in EVERGAOL.items() for k in keys]))
    d = add_terraria(load()); save(d); print(len(d["night"]), "night arenas,", len(d["evergaol"]), "evergaols")


if __name__ == "__main__": main()
