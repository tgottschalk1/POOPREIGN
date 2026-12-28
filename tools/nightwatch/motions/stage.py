"""Late step: manifest.json + data/nightwatch_ids.json (+ docs/NIGHTWATCH_BULLETS.md when it exists) -> what the lead's stream needs.

    tools/.venv/Scripts/python.exe tools/nightwatch/motions/stage.py [--donor <original a00.tae>] [--test] [--v2]

Writes extracted/nightwatch/motions/tae_spec.json (NrTool tae-add-anims), graph_events.json (NrTool graph-event-add) and
clips_a00_hi/a000_<id>.hkx (NrTool nr-append-anims). --test applies the TAE spec to a scratch copy and reads the events back.

Invincibility: every directional roll of the game's own c0000 (a00 27100-27127) opens with type 0 "Jump Table" id 8
(Invincible), bytes 08000000 00000000 FFFFFFFF 06000000; it is copied from animation 27100, first type-0 event.
Bullet: taken from the first ```json block of docs/NIGHTWATCH_BULLETS.md that has a "tae_event" object
{"donor_anim", "donor_type", "donor_nth"?, "donor_tae"?, "patch_i32"?, "length"?}; left out while the file or block is missing."""
import argparse, json, re, shutil, subprocess, sys
import families
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; V2 = "--v2" in sys.argv; OUT = ROOT / ("extracted/nightwatch/motions_v2" if V2 else "extracted/nightwatch/motions"); IDS = ROOT / ("data/guns_v2/nightwatch_ids.json" if V2 else "data/nightwatch_ids.json"); TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
INVINCIBLE = "0800000000000000FFFFFFFF06000000"
SAFE = {**{f"dive_{k}": (.05, .35) for k in "fblr"}, "prone_roll_l": (.05, .30), "prone_roll_r": (.05, .30)}
# loops fire once per kick; lying down a single-shot gun leaves the loop after 0.11 s, so its later kicks fire a touch late
SHOTS = {"fire_auto": (0., .111, .222), "fire_heavy": (0.,), "prone_fire": (0., .135, .246), "fire_charged": (0.,), "prone_fire_charged": (0.,),
         "fire_pump": (0.,), "fire_bolt": (0.,), "fire_revolver": (0.,), "prone_bolt": (0.,), "prone_pump": (0.,)}
# launchers of docs/GUNS_V2.md: the DLL flies the only rocket and starts the native explosion where it bursts (gunner.cpp), so their clips fire nothing
SILENT = {"launcher"}
CHARGED = {"8": 101}   # judge of the fully charged Longvigil bullet
BLEND = {"loop": .2, "dive": .06, "prone_roll": .05, "fire": .04, "prone_fire": .04, "prone_bolt": .04, "prone_pump": .04}

def tool(*a):
    r = subprocess.run([str(TOOL), *map(str, a)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode: raise SystemExit(f"NrTool {a[0]}: {(r.stdout + r.stderr)[-800:]}")
    return r.stdout
def bullet():
    p = ROOT / "docs/NIGHTWATCH_BULLETS.md"
    if not p.exists(): return None, "docs/NIGHTWATCH_BULLETS.md is missing"
    for b in re.findall(r"```json\s*\n(.*?)```", p.read_text(encoding="utf-8"), re.S):
        try: d = json.loads(b)
        except ValueError: continue
        if isinstance(d, dict) and "tae_event" in d: return d["tae_event"], "docs/NIGHTWATCH_BULLETS.md"
    return None, "docs/NIGHTWATCH_BULLETS.md has no json block with tae_event"

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--donor", default=str(ROOT / "extracted/daybreak/weapons/work/in/orig_a00.tae")); ap.add_argument("--test", action="store_true"); ap.add_argument("--v2", action="store_true"); a = ap.parse_args()
    man = json.loads((OUT / "manifest.json").read_text())["clips"]; ids = {k: i for k, (_, _, i) in families.jobs(json.loads(IDS.read_text(encoding="utf-8"))).items()}
    if set(ids) != set(man): raise SystemExit(f"manifest and ids differ: {sorted(set(ids) ^ set(man))[:6]}: run make.py --hkx again")
    got = tool("tae-event-bytes", a.donor, 27100, 0).splitlines()[0]
    if not got.endswith(INVINCIBLE): raise SystemExit(f"native roll 27100 changed: {got}")
    shot, why = bullet(); anims, graph = [], []; dest = OUT / "clips_a00_hi"; dest.mkdir(exist_ok=True); [p.unlink() for p in dest.glob("a000_*.hkx")]
    ev = lambda t, s, e, anim, nth=0, tae=None, patch=None: {"type": t, "start": s, "end": e, "donor_tae": str(tae or a.donor), "donor_anim": anim, "donor_type": t, "donor_nth": nth, **({"patch_i32": patch} if patch else {})}
    for role, m in man.items():
        i = ids[role]; role, fam = (role.split("@") + [None])[:2]; name = f"a000_{i:06d}"
        if m["id"] != i: raise SystemExit(f"{role}: made for id {m['id']}, now {i}: run make.py --hkx again")
        blend = next((v for k, v in BLEND.items() if role.startswith(k)), BLEND["loop"] if m["loop"] else .1)
        events = [ev(0, 0., 100., 60492, 3), ev(16, 0., min(blend, m["duration"]), 29020)]      # 60492's 4th type-0 event: Jump Table 7, Disable Turning
        if role in ("idle", "aim"): events += [ev(0, 0., 100., 60492, 3, patch={"0": jt}) for jt in (87, 32)]   # weapon switch stays possible, as on the bowguns
        if role in SAFE: events.append(ev(0, *SAFE[role], 27100, 0))
        if shot and role in SHOTS and fam not in SILENT:
            for t in SHOTS[role]: events.append(ev(shot["donor_type"], t, t + shot.get("length", .033), shot["donor_anim"], shot.get("donor_nth", 0), ROOT / shot["donor_tae"] if shot.get("donor_tae") else None, CHARGED if role.endswith("_charged") else shot.get("patch_i32")))
        anims.append({"id": i, "file": name + ".hkt", "loop": m["loop"], "events": events}); graph.append({"id": i, "loop": m["loop"]}); shutil.copy2(OUT / "hkx" / f"{name}.hkx", dest / f"{name}.hkx")
    (OUT / "tae_spec.json").write_text(json.dumps({"anims": anims}, indent=1)); (OUT / "graph_events.json").write_text(json.dumps(graph))
    print(f"{len(anims)} animations; invincibility on {len(SAFE)}; bullets: {'on ' + ', '.join(SHOTS) if shot else 'left out, ' + why}")
    if a.test:
        out = OUT / "test_a00.tae"; print(tool("tae-add-anims", a.donor, OUT / "tae_spec.json", out).strip()); bad = 0
        for role, (s, e) in SAFE.items():
            hit = [l for l in tool("tae-event-bytes", out, ids[role], 0).splitlines() if INVINCIBLE in l]; ok = len(hit) == 1 and f"{s:.3f}-{e:.3f}" in hit[0]; bad += not ok; print("ok  " if ok else "FAIL", role, hit)
        out.unlink(); return bad
if __name__ == "__main__": sys.exit(main())
