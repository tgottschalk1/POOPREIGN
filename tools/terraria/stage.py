"""Stage the Terraria stream for the addon: extracted/daybreak/terraria/root/... (build_addon.py copies a stream's root/ over the addon).

Shipped: our bridge mod (.tmod), its enabled.json, the arena configs and data/terraria.json.
Never shipped: anything unpacked from Terraria. Textures, sounds, music and the worker's world are made on the player's PC,
from the player's own Terraria + tModLoader installs, in <addon>/terraria_worker (cache/, Worlds/)."""
import json, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/daybreak/terraria/root"
ALLOWED = {".json", ".tmod"}
LIGHT_FX, LIGHT_EFFECT, LIGHTS = 861651000, 99994800, (4,)   # effect file and SpEffect of the light around the player; strengths tried one id apart

def player_light(strengths=LIGHTS):
    """The game has no light high above the map: the character was pure black. It is packed with the arena's hidden host (c8451)."""
    work = OUT.parent/"work/light"; work.mkdir(parents=True, exist_ok=True)
    subprocess.run(["node", str(ROOT/"tools/terraria/player_light.mjs"), str(work), str(LIGHT_FX), *map(str, strengths)], check=True, cwd=ROOT)
    ids = [LIGHT_FX+i for i in range(len(strengths))]
    (work/"pack.json").write_text(json.dumps(dict(textures=[], effects=[dict(id=i, input=str(work/f"f{i:09}.fxr"), textures=[]) for i in ids])))
    vfx = ROOT/"extracted/build/c5370-20261005-121429-200198/native_vfx"; out = OUT/"mod/sfx/sfxbnd_c8451.ffxbnd.dcx"; out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([str(ROOT/"tools/NrTool/bin/out/NrTool.exe"), "fx-pack-dds", str(vfx/"template_binder/sfxbnd_c7500.ffxbnd.dcx"), str(work/"pack.json"), str(out),
                    str(work/"report.json"), str(vfx/"source_binder/sfxbnd_commoneffects.ffxbnd.dcx")], check=True, stdout=subprocess.DEVNULL)
    rows = []
    for i, fx in enumerate(ids):
        rows.append(dict(param="SpEffectVfxParam", id=LIGHT_EFFECT+i, copy_from=5352, **{"from": "daybreak"}, set=dict(midstSfxId=fx, playPriority=1)))
        rows.append(dict(param="SpEffectParam", id=LIGHT_EFFECT+i, copy_from=5255, **{"from": "daybreak"}, set=dict(effectEndurance=-1.0, vfxId=LIGHT_EFFECT+i,
                         **{f"effectTarget{t}": 1 for t in ("Self", "Friend", "Enemy", "Player", "AI", "Live", "Ghost")}, **{f"vowType{v}": 1 for v in range(16)})))
    (OUT.parent/"rows.json").write_text(json.dumps(dict(rows=rows), indent=1))
    # the Hollow Knight arenas have hidden hosts of their own; the character was nearly black there too
    for arena in sorted((ROOT/"data/arenas").glob("hollow_knight_*.json")):
        host = json.loads(arena.read_text(encoding="utf-8")).get("scenery_model")
        if host and host != "c8451": shutil.copy2(out, out.with_name(f"sfxbnd_{host}.ffxbnd.dcx"))
    return out

def main():
    light = player_light(tuple(map(float, sys.argv[1:])) or LIGHTS)
    mod = ROOT / "extracted/terraria/worker/Mods/NightreignBridge.tmod"
    if not mod.exists(): raise SystemExit("run tools/terraria/build_bridge.ps1 first")
    newest = max(p.stat().st_mtime for p in (ROOT / "tools/terraria/NightreignBridge").glob("*.cs"))
    if mod.stat().st_mtime < newest: raise SystemExit("NightreignBridge.tmod is older than its source: run build_bridge.ps1")
    files = {"terraria_worker/Mods/NightreignBridge.tmod": mod, "data/terraria.json": ROOT / "data/terraria.json"}
    files |= {f"data/arenas/{p.name}": p for p in (ROOT / "data/arenas").glob("terraria_*.json")}
    for rel, src in files.items():
        (OUT / rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, OUT / rel)
    (OUT / "terraria_worker/Mods/enabled.json").write_text(json.dumps(["NightreignBridge"]))
    staged = [p for p in OUT.rglob("*") if p.is_file()]
    wrong = [p for p in staged if p.suffix not in ALLOWED and not (p.parent == light.parent and p.read_bytes() == light.read_bytes())]  # only copies of our own light
    if wrong: raise SystemExit(f"not ours to ship: {wrong}")
    for p in staged:
        if p.suffix == ".json": json.loads(p.read_text(encoding="utf8"))
    print(len(staged), "files,", sum(p.stat().st_size for p in staged) // 1024, "KB ->", OUT)
if __name__ == "__main__": main()
