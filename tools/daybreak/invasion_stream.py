"""Stream `invasions` of the Daybreak addon: everything the endless run's invasions need that the standalone does not have.

    tools/.venv/Scripts/python.exe tools/daybreak/invasion_stream.py [--build]     --build: rebuild the two ships first

Writes extracted/daybreak/invasions/ (swapped in whole when every check passed):
- files/  the Dropship (c6842), the Gunship as a transport (c6841, baked flight), their effects and sounds, the raid horn;
- root/   their boss folders and data/poopreign/invasions_active.json (the DLL's switch: only the addon has this file);
- rows.json    ship rows nobody can touch, and HP / runes of every unit from data/poopreign/invasions_run.json;
- catalog.json registry entries to append to the addon's data/enemies.json.
Order in regulation.py / build_addon.py: after balance (its HP edits are replaced here), before loop. Never launches the game."""
import argparse, json, os, shutil, subprocess, sys, wave
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT/p) for p in ("tools/daybreak", "tools/hd2", "tools/mhw", "tools/minecraft", "tools/weapons", "tools/eldenring")]
DATA = ROOT/"data/poopreign/invasions_run.json"
OUT = ROOT/"extracted/daybreak/invasions"
SHIPS = {"dropship": "hd2.dropship", "gunship_raid": "hd2.gunship"}
RUNES_PER_COST = 80          # camp troops pay 54-300, camp chiefs 200-2000
# hidden from hits, locks, pushes and stagger: the recipe of the impact host rows (c8519)
GHOST = {"hitRadius": .001, "hitHeight": .001, "chrHitRadius": .001, "chrHitHeight": .001, "lockDist": 0, "weight": 0, "isNoDamageMotion": 1, "hp": 999999, "getSoul": 0,
         **{f"lockGazePoint{n}": -1 for n in range(8)}}
# Wwise events of bots_dropship / bots_gunship (they carry no names; picked by length and level over time, 2026-12-23):
# engine = the steady 25-30 s loop, arrive = the 11 s swell, leave = the 8 s swell that dies away, release = the short metallic clack
SOUNDS = {"dropship": dict(bank="content/audio/bots_dropship", engine=0x9c30f319, arrive=0x2a1e4a7c, leave=0x3d208c2a, release=0x910332e1),
          "gunship_raid": dict(bank="content/audio/bots_gunship", engine=0xbf158d86)}
read = lambda p: json.loads(Path(p).read_text(encoding="utf8"))


def write(p, j):
    p.parent.mkdir(parents=True, exist_ok=True); p.write_text(json.dumps(j, indent=1, ensure_ascii=False)+"\n", encoding="utf8")


def newest(dst):
    found = [p for p in sorted((ROOT/"extracted/hd2/build").glob(f"{dst}-*")) if (p/"definition.json").exists() and (p/"spec.json").exists()]
    if not found: raise SystemExit(f"{dst}: not built, run with --build")
    return found[-1]


def bed(src, dst, flight, start):
    """The engine loop for the whole flight, as loud as the ship is near: gain = reference distance / distance of the baked path."""
    with wave.open(str(src)) as w: sr, ch, x = w.getframerate(), w.getnchannels(), np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    x = x.reshape(-1, ch).astype(float).mean(1); T = [flight[k] for k in ("in_s", "hover_s", "out_s")]; n = int(sum(T)*sr)
    x = np.tile(x[int(start*sr):-int(start*sr)], n//max(1, len(x)-2*int(start*sr))+1)[:n]; t = np.arange(n)/sr
    u, v = np.clip(t/T[0], 0, 1), np.clip((t-T[0]-T[1])/T[2], 0, 1)
    z = flight["from"][0]*(1-u)**2.2+flight["to"][0]*v**2.2; y = flight["height"]+flight["from"][1]*(1-u)**2+flight["to"][1]*v**1.8
    gain = np.minimum(1, (flight["height"]+6)/np.hypot(z, y)); gain *= np.clip(t/.4, 0, 1)*np.clip((t[-1]-t)/1.2, 0, 1)
    x *= gain*(.6*32767/max(1, np.abs(x).max()))
    dst.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dst), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(x.astype(np.int16).tobytes())


def sounds(key, cfg, clips, out):
    import hd2_archive as ar, hd2_audio as ha, mhw_audio
    s = SOUNDS[key]; dd = ar.DataDir(); stem = ha.export_bank(dd, s["bank"]); tdir, index = ha.bank_txtp(stem); cache = ha.WORK/"wav_ship"; cache.mkdir(parents=True, exist_ok=True)
    folder = out/"files/audio"/cfg["dst"]; folder.mkdir(parents=True, exist_ok=True); events = {}
    def take(role):
        files = mhw_audio.render(s[role], index, tdir, cache) if role in s else []
        if role in s and not files: raise SystemExit(f"{key}: sound {role} did not render")
        return files
    f = "engine_flight.wav"; bed(cache/take("engine")[0], folder/f, cfg["flight"], 1.0)
    events.setdefault("FlyIn", []).append({"t": .02, "event": f"engine:{s['engine']:08x}", "files": [f], "volume": 1.0})
    for role, clip, t in (("arrive", "FlyIn", .3), ("release", "Hover", .55), ("leave", "FlyOut", .02)):
        files = take(role)
        for f in files: shutil.copy2(cache/f, folder/f)
        if files: events.setdefault(clip, []).append({"t": t, "event": f"{role}:{s[role]:08x}", "files": files, "volume": .8})
    samples = sorted({f for v in events.values() for e in v for f in e["files"]}); assert all((folder/f).exists() for f in samples)
    write(folder/"audio.json", {"model": cfg["dst"], "game": "HELLDIVERS 2", "clips": {str(clips[k]): v for k, v in events.items()}, "samples": samples, "events": {}})
    return len(samples)


def horn(out):
    """Minecraft's own raid horn, from the user's installation (as every other Minecraft sound of the project)."""
    import mc_env
    env = mc_env.ENV
    ff = shutil.which("ffmpeg") or next((str(p) for p in (ROOT/"tools").rglob("ffmpeg.exe")), None); target = out/"files/audio/invasions/raid_horn.wav"; target.parent.mkdir(parents=True, exist_ok=True)
    names = [n for n in env.assets_index if "raidhorn" in n.replace("_", "") and n.endswith(".ogg")]
    if not names or not ff: raise SystemExit(f"raid horn: files {names[:3]}, ffmpeg {ff}")
    src = env.asset(sorted(names)[0])
    subprocess.run([ff, "-y", "-loglevel", "error", "-f", "ogg", "-i", str(src), "-ac", "2", "-ar", "48000", "-sample_fmt", "s16", str(target)], check=True)
    return sorted(names)[0]


def main(build=False):
    if build:
        for key in SHIPS: subprocess.run([sys.executable, str(ROOT/"tools/hd2/build_hd2_enemy.py"), key], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
    import encounters_stream as es, hd2_extract
    roster, run = hd2_extract.roster()["units"], read(DATA); ours = es.Regulation(ROOT/"mod").table("NpcParam")
    theirs = es.Regulation(es.DB); defs = {}
    for p in (*(ROOT/"bosses/Helldivers2").glob("*/boss.json"), *(ROOT/"bosses/Minecraft").glob("*/boss.json")):
        d = read(p); defs[d["id"]] = d
    out = OUT.parent/"invasions_next"
    if out.exists(): shutil.rmtree(out)
    rows, edit, catalog, facts, times = [], [], [], {}, {}
    for key, id_ in SHIPS.items():
        cfg = roster[key]; dst = cfg["dst"]; work = newest(dst); d = read(work/"definition.json"); boss, ctl = d["boss"], d["controller"]
        assert not any((es.DB/"chr").glob(f"{dst}*")), f"{dst} belongs to Daybreak"
        for sub, pat in (("package/chr", f"{dst}*"), ("sfx", f"sfxbnd_{dst}*")):
            files = list((work/sub).glob(pat)); assert files, (dst, sub)
            for p in files: t = out/"files"/sub.split("/")[-1]/p.name; t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t)
        boss["id"] = id_; boss["notes"] = "Invasion transport: its flight is baked into FlyIn / Hover / FlyOut over a body that stays on the drop point; it cannot be hit and never fights."
        ctl["corpse_s"] = 1; clips = ctl["clips"]; assert {"FlyIn", "Hover", "FlyOut"} <= set(clips) and ctl["flight"]
        requests = {a["id"]: a["request"] for a in d["animations"]}; assert all(requests[clips[c]] >= 0 for c in ("FlyIn", "Hover", "FlyOut")), "clip without a request"
        length = {a["id"]: a["duration"] for a in d["animations"]}
        for c, k in (("FlyIn", "in_s"), ("Hover", "hover_s"), ("FlyOut", "out_s")): assert abs(length[clips[c]]-ctl["flight"][k]) < .04, (key, c)
        folder = out/"root/bosses/Helldivers2"/cfg["folder"]; write(folder/"boss.json", boss); write(folder/"hd2.json", ctl); write(folder/"animations.json", {"animations": d["animations"]})
        for r in read(work/"spec.json")["rows"]:
            r.pop("name", None); r["from"] = "ours"
            if r["param"] == "NpcParam": assert not set(GHOST)-set(ours[46000000]), set(GHOST)-set(ours[46000000]); r["set"].update(GHOST)
            assert r["id"] not in theirs.table(r["param"]), (key, r["id"]); rows.append(r)
        facts[key] = dict(sounds=sounds(key, cfg, clips, out), build=work.name); times[id_] = ctl["flight"]
        catalog.append(dict(id=id_, display_name=boss["display_name"], source_game="HELLDIVERS 2", model=dst, kind=boss["kind"], origin="import", status=boss["status"], spawnable=True,
                            definition=f"bosses/Helldivers2/{cfg['folder']}/boss.json", source_chr=cfg["unit"], identity_review="reviewed", evidence=["Built by build_hd2_enemy.py, staged by invasion_stream.py"], notes=boss["notes"]))
        defs[id_] = boss
    # units: HP and runes; everything else (attack scaling, team, no rewards) stays
    for v in run["invasions"]:
        for u in v["units"]:
            npc = defs[u["id"]]["spawn"]["npc_param"]; assert npc in ours and ours[npc]["teamType"] == es.ne.ENEMY_TEAM, u["id"]
            assert 50 <= u["hp"] <= 12000, u["id"]; edit.append(dict(param="NpcParam", id=npc, set=dict(hp=u["hp"], getSoul=round(u["cost"]*RUNES_PER_COST))))
        for t in v["arrival"].get("transports", []):
            f = times[t["id"]]; assert f["in_s"] <= t["drop_at_s"] <= f["in_s"]+f["hover_s"] and abs(t["gone_at_s"]-f["in_s"]-f["hover_s"]-f["out_s"]) < .6 and t["drop_height_m"] < f["height"], (t["id"], "times differ from the flight")
    assert len({e["id"] for e in edit}) == len(edit)
    facts["raid horn"] = horn(out)
    for v in run["invasions"]:
        s = v["warning"].get("sound")
        if s: assert (out/"files"/s.removeprefix("mod/")).exists(), s
    write(out/"rows.json", dict(rows=rows, edit=edit, drop=[])); write(out/"catalog.json", dict(entries=catalog)); write(out/"root/data/poopreign/invasions_active.json", run)
    old = OUT.parent/"invasions_old"
    if old.exists(): shutil.rmtree(old)
    if OUT.exists(): os.rename(OUT, old)
    os.rename(out, OUT); shutil.rmtree(old, ignore_errors=True)
    print("invasions staged:", len(list(OUT.rglob("*.*"))), "files,", len(rows), "ship rows,", len(edit), "units with HP and runes;", facts)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--build", action="store_true"); main(p.parse_args().build)
