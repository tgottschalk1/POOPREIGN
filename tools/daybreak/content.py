"""Which of our imports the Daybreak addon keeps. Writes data/daybreak/content.json (see docs/DAYBREAK_ADDON_CONTRACT.md)."""
import json, re, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
# our model -> Daybreak's model of the same enemy (docs/DAYBREAK_OVERLAP.md: animation match or in-game name)
SAME = {"c8700":"c2030","c8701":"c2031","c8720":"c2110","c8730":"c2120","c8750":"c2190","c8820":"c4720","c8821":"c4721","c8830":"c4730",
        "c8850":"c5000","c8860":"c5020","c8870":"c5030","c8880":"c5050","c8881":"c5051","c8900":"c5130","c8930":"c5200","c8950":"c5230",
        "c8960":"c5300","c5089":"c5105","c7020":"c7020","c6320":"c1310","c6301":"c2240","c6319":"c2250","c6318":"c3110","c6341":"c3120",
        "c6348":"c6210","c6323":"c6220","c6324":"c6260","c6326":"c8200","c6304":"c8300","c6303":"c8330"}
BY_NAME = [(r"^ds3\.slave_knight_gael", "c6200"), (r"^ds3\.champion_gundyr", "c8400"), (r"^er\.fortissax", "c4511"), (r"^ds2\.burntivoryking", "c9500"),
           (r"^ds2\.darklurker", "c9515"), (r"^ds2\.lostsinner", "c9510"), (r"^ds2\.siralonne", "c9525"), (r"^ds1\.manus", "c8500"),
           # 2026-12-23: material names carry the source number (c5030 / c5290 / c2250), and Daybreak places all three
           (r"^ds2\.najka", "c9518"), (r"^ds1\.seath", "c8530"), (r"^ds1\.taurus_demon", "c9600")]
# Daybreak ships these characters but none of its maps (nor the game's) places them: ours stays, or nobody could meet the enemy.
# Yhorm (their c8410) is the same case. Hoarah Loux (c4721) stays theirs: he belongs to their Godfrey fight.
NEVER_PLACED = {"c3110", "c5020", "c5230", "c6260", "c8200"}
def load(entry):
    if "definition" not in entry: return entry
    d = json.loads(re.sub(r"(?m)^\s*//.*$", "", (ROOT/entry["definition"]).read_text(encoding="utf-8-sig"))); d.update(entry); return d
def main():
    keep, drop = [], []
    for e in json.loads((ROOT/"data/enemies.json").read_text(encoding="utf8"))["entries"]:
        d = load(e)
        if d.get("origin") != "import" or not d.get("spawn"): continue
        m = d["spawn"].get("model"); r = dict(id=d["id"], name=d.get("display_name"), game=d.get("source_game"), kind=d.get("kind"), model=m,
                 npc=d["spawn"].get("npc_param"), think=d["spawn"].get("think_param"), spawnable=bool(d.get("spawnable")), role=d.get("encounter_role"))
        same = SAME.get(m) or next((t for p, t in BY_NAME if re.search(p, d["id"])), None)
        if same in NEVER_PLACED: r["unplaced_in_daybreak"] = same; same = None
        if same: r["daybreak_model"] = same; drop.append(r)
        else: keep.append(r)
    kept_models = {r["model"] for r in keep}
    out = dict(keep=keep, drop=drop, drop_models=sorted({r["model"] for r in drop} - kept_models))
    (ROOT/"data/daybreak").mkdir(parents=True, exist_ok=True)
    (ROOT/"data/daybreak/content.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf8")
    print("keep", len(keep), "drop", len(drop), "drop models", out["drop_models"])
    print("shared model kept", sorted({r["model"] for r in drop} & kept_models)); print("dropped:", [r["id"] for r in drop])
    print(sorted(collections.Counter((r["game"], r["kind"]) for r in keep if r["spawnable"]).items()))
if __name__ == "__main__": main()
