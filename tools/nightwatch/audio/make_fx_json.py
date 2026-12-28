"""Writes data/nightwatch_fx.json. Sounds: every value is one file; 'variants' lists the variations of a name (pick one at random)."""
import json, sys
# --v2: only puts the sounds of synth2.py into data/guns_v2/nightwatch_fx.json; everything else in it (native effects) stays as it is
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); import synth
P = "audio/nightwatch/"; sounds, variants = {}, {}
if "--v2" in sys.argv:
    import synth2; f = synth2.OUT.parents[2] / "data/guns_v2/nightwatch_fx.json"; doc = json.loads(f.read_text(encoding="utf8"))
    for n in synth2.SOUNDS:
        fs = [P + x + ".wav" for x in synth2.files(n)]; sounds[n] = fs[0]
        if len(fs) > 1: variants[n] = fs; sounds |= {x: P + x + ".wav" for x in synth2.files(n)}
    for w in synth2.SHOT: sounds[w + "_reload"] = sounds[f"{w}_reload_{synth2.STEPS[0]}"]
    gun = lambda n: n.startswith(tuple(w + "_" for w in synth2.SHOT))           # sounds of others (the strikes' st_*) stay
    sounds = {n: v for n, v in doc["sounds"].items() if not gun(n)} | sounds; variants = {n: v for n, v in doc["variants"].items() if not gun(n)} | variants
    doc |= {"sounds": sounds, "variants": variants, "reload_steps": {w: [f"{w}_reload_{s}" for s in synth2.STEPS] for w in synth2.SHOT}}
    if "--out" in sys.argv: f = Path(sys.argv[sys.argv.index("--out") + 1])
    f.write_text(json.dumps(doc, indent=1), encoding="utf8"); print(f, len(sounds), "sounds; kept", [k for k in doc if k not in ("sounds", "variants", "reload_steps")]); sys.exit()
for n in synth.SOUNDS:
    fs = synth.files(n); sounds[n] = P + fs[0] + ".wav"
    if len(fs) > 1:
        variants[n] = [P + f + ".wav" for f in fs]
        for f in fs: sounds[f] = P + f + ".wav"
RELOAD = {"nw_cinderhail": ["out", "in", "wind"], "nw_gravebloom": ["in", "one", "out"], "nw_longvigil": ["open", "lens", "close"], "nw_kilnmouth": ["open", "load", "close"]}
for w, steps in RELOAD.items(): sounds[w + "_reload"] = sounds[f"{w}_reload_{steps[0]}"]
fx = {
    "nw_cinderhail_shot": 515000, "nw_cinderhail_tracer": 334088, "nw_cinderhail_hit": 480020,
    "nw_gravebloom_shot": 515010, "nw_gravebloom_tracer": 334088, "nw_gravebloom_hit": 480020,
    "nw_longvigil_shot": 515010, "nw_longvigil_tracer": 675715, "nw_longvigil_hit": 300523, "nw_longvigil_charge": 334004, "nw_longvigil_charged_hit": 524102,
    "nw_kilnmouth_shot": 334012, "nw_kilnmouth_tracer": 300121, "nw_kilnmouth_hit": 300125,
    "beacon_throw": 303071, "beacon_land": 440512, "beacon_light": 303078, "warning": 440092, "warning_edge": 675715,
    "blast_small": 300125, "blast_big": 524028, "blast_big_edge": 300125,
    "lantern_light": 303078, "lantern_shot": 675715, "lantern_hit": 480020, "lantern_muzzle": 515000, "hearth_loop": 302132,
}
doc = {"comment": "Part F, written by tools/nightwatch/audio/make_fx_json.py. sounds: file relative to mod/. fx: Nightreign's own effect ids, all in the always-loaded common bank.",
       "sounds": sounds, "variants": variants, "reload_steps": {w: [f"{w}_reload_{s}" for s in v] for w, v in RELOAD.items()}, "fx": fx,
       "fx_layout": {"blast_big": "524028 at the centre plus 5 x blast_big_edge on a 3.5 m circle, 0.03 s apart: no amber native blast is 6 m wide without a full-screen glow",
                     "warning": "440092 (about 3 m) at the centre plus 12 x warning_edge on the 6 m circle; respawn nothing, both loop until stopped"}}
(synth.OUT.parents[2] / "data/nightwatch_fx.json").write_text(json.dumps(doc, indent=1), encoding="utf8"); print(len(sounds), "sounds", len(fx), "effects")
