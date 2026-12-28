"""Stage the MHW owner FX corrections without rebuilding AI, models, HP or animation graphs.

Default stages under extracted/mhw/owner_fx_20261214/package and updates only roster projectile rows.
--deploy is for the coordinator AFTER closing Nightreign; it installs the reviewed overlay, not a native roll.
Then run bash tools/ror2/reinstall_regulation.sh (no boss.json/controller-contract edits in this package).
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/mhw"), str(ROOT / "tools/convert"), str(ROOT / "tools/ror2")]
import mhw_hits
import mhw_roster
import mhw_audio

WORK = ROOT / "extracted/mhw/owner_fx_20261214"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def write(p, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1) + "\n", encoding="utf-8")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def nr(*args):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise RuntimeError(f"{args[0]}: {result.stdout[-1000:]} {result.stderr[-1000:]}")
    return result.stdout


def latest(dst):
    for p in sorted((ROOT / "extracted/mhw/build").glob(f"{dst}-*"), reverse=True):
        if (p / "build_report.json").exists() and (p / "model.json").exists() and (p / "tae_events.json").exists():
            if read(p / "build_report.json").get("status") in ("installed", "staged"):
                return p
    raise FileNotFoundError(f"No completed build for {dst}")


def stage(entry):
    import build_ror2_enemy as r2
    em, dst = entry["em"], entry["dst"]
    old = latest(dst)
    report = read(old / "build_report.json")
    selected = [h for h in report["hits"] if h.get("kind") in ("fireball", "bomb")]
    if not selected and em not in mhw_audio.MONSTER_GAIN:
        print(f"{entry['name']}: audited; no projectile rows or gain changes needed", flush=True)
        return
    folder = WORK / dst
    folder.mkdir(parents=True, exist_ok=True)
    spec_path = ROOT / f"extracted/sekiro/roster_specs/{dst}.json"
    baseline = folder / "before_spec.json"
    # The previous overlay may predate a full rebuild. Use that installed build's
    # rows, including current collision radii, rather than replaying a stale snapshot.
    if report.get("status") == "installed":
        shutil.copy2(old / "spec.json", baseline)
    elif not baseline.exists():
        shutil.copy2(spec_path, baseline)
    spec = read(baseline)
    rows = spec["rows"]
    model = read(old / "model.json")
    # Reconstruct the same named bone points used by the existing model, retaining all original geometry.
    named = {d["name"]: d for d in model["dummies"]}
    if em not in mhw_hits.DUMMIES:
        mhw_hits.DUMMIES[em] = {n: (named[n]["bone"], did) for n, did in model["dummy_names"].items()}
    cfg = {"judge_start": 5000, "muzzle_id_start": 10000}
    motions = list(dict.fromkeys(((h["clip"] - 10000) // 1000, h["clip"] % 1000) for h in selected))
    actions = {((h["clip"] - 10000) // 1000, h["clip"] % 1000): h["action"] for h in selected}
    lift = {tuple(map(int, k.split(":"))): v for k, v in report.get("flight_lift", {}).items()}
    aliases = {}
    for original, family in report.get("families", {}).items():
        for member in family:
            aliases[member.split()[0]] = original
    # Recover the original base hit, rather than changing damage/HP from a new config draft.
    base_damage = 70
    added = []
    # Damage is matched back to each old attack row below; this value is only a placeholder for planning.
    sources, events, hits = mhw_hits.plan(em, cfg, motions, actions, model["dummy_names"], base_damage,
                                        extra_dummies=added, hit_alias=aliases, lift=lift)
    sources = [s for s in sources if s["kind"] == "projectile"]
    var = int(dst[1:]) * 10
    atk_id = lambda j: r2.ATK_BASE + var * 1000 + j
    old_attacks = {r["id"]: r for r in rows if r["param"] == "AtkParam_Npc"}
    old_bullets = {r["id"]: r for r in rows if r["param"] == "Bullet"}
    old_by_state = {}
    for r in rows:
        if r["param"] == "BehaviorParam" and r["set"].get("refType") == 1:
            bullet = old_bullets[r["set"]["refId"]]
            attack = old_attacks.get(bullet["set"].get("atkId_Bullet"))
            if attack:
                old_by_state[attack.get("name", "").removeprefix("RoR2 ")] = attack
    for s in sources:
        old_attack = old_by_state.get(s["state"])
        if old_attack is None:
            # Ballistic rows append a clip/time suffix; their parent action is still the same attack.
            old_attack = next((a for name, a in old_by_state.items() if name and s["state"].startswith(name)), None)
        if old_attack:
            f = old_attack["set"]
            s["damage"] = sum(f.get(k, 0) for k in ("atkPhys", "atkMag", "atkFire", "atkThun", "atkDark"))
    gen_cfg = {"dst": dst, "name": entry["name"], "kind": "boss", "size": "large", "hp": 1, "poise": 100,
               "hp_scale": 1, "capsule": {"radius": 2.5, "height": 5.0}}
    generated, _ = r2.param_rows(gen_cfg, {"stats": {"baseMaxHealth": 1}, "projectiles": {}}, sources, 1.0)
    mhw_hits.poison_rows(generated, sources, atk_id)
    mhw_hits.fireball_visuals(generated, sources, atk_id)
    projectile_atks = {atk_id(s["judge"]) for s in sources}
    generated = [r for r in generated if r["param"] in ("Bullet", "BehaviorParam", "SpEffectParam")
                 or r["param"] == "AtkParam_Npc" and r["id"] in projectile_atks]
    old_refs = {r["set"]["refId"] for r in rows if r["param"] == "BehaviorParam" and r["set"].get("refType") == 1}
    removed = {(r["param"], r["id"]) for r in rows if r["param"] == "BehaviorParam" and r["set"].get("refType") == 1
               or r["param"] == "Bullet" and (r["id"] in old_refs or r["id"] - 500 in old_refs or r["id"] - 600 in old_refs)
               or r["param"] == "AtkParam_Npc" and r["id"] in old_refs}
    kept = [r for r in rows if (r["param"], r["id"]) not in removed]
    existing = {(r["param"], r["id"]): r for r in kept}
    for r in generated:
        pair = r["param"], r["id"]
        if pair in existing and existing[pair] != r:
            raise ValueError(f"Unrelated row collision {pair}")
        existing[pair] = r
    spec["rows"] = list(existing.values())
    assert [r for r in spec["rows"] if r["param"] == "NpcParam"] == [r for r in rows if r["param"] == "NpcParam"]
    write(folder / "spec.json", spec)
    nr("param-check", folder / "spec.json")
    tae = read(old / "tae_events.json")
    judges = {s["judge"] for s in sources}
    for cid, anim in tae["animations"].items():
        anim["events"] = [e for e in anim["events"] if e["type"] != 2]
        anim["events"] += [e for e in events.get(int(cid), []) if e["type"] == 2
                           and any(v.get("offset") == 8 and v.get("i32") in judges for v in e.get("set", []))]
    write(folder / "tae_events.json", tae)
    package = WORK / "package/chr"
    package.mkdir(parents=True, exist_ok=True)
    inputs = {}
    for kind in ("chrbnd", "anibnd"):
        live = ROOT / f"mod/chr/{dst}.{kind}.dcx"
        inputs[live.relative_to(ROOT).as_posix()] = digest(live)
        shutil.copy2(live, package / live.name)
    # Build only a donor dummy set, then import it by bone name into the current staged body.
    if added:
        model["dummies"] = added
        write(folder / "model.json", model)
        nr("unity-model", folder / "model.json", ROOT / f"extracted/mhw/{em}/textures",
           old / f"donor/c4600.chrbnd.dcx", folder, dst)
        donor_body = folder / "dummy_body.chrbnd.dcx"
        shutil.copy2(package / f"{dst}.chrbnd.dcx", donor_body)
        nr("binder-replace", donor_body, 200, folder / f"{dst}.flver")
        write(folder / "import_dummies.json", {"import": {"from": str(donor_body), "ids": [d["id"] for d in added]}})
        nr("flver-dummies", package / f"{dst}.chrbnd.dcx", folder / "import_dummies.json")
    patch_tae(dst)
    fx = mhw_hits.visual_bundle(sources)
    if fx:
        nr("extract", fx["source"], folder / "vfx")
        binder = folder / "vfx" / Path(fx["source"]).name
        write(folder / "vfx.json", {"effects": fx["effects"]})
        nr("fx-subset", binder, binder, folder / "vfx.json", WORK / f"package/sfx/sfxbnd_{dst}.ffxbnd.dcx", folder / "vfx_report.json")
    else:
        (WORK / f"package/sfx/sfxbnd_{dst}.ffxbnd.dcx").unlink(missing_ok=True)
    if em in mhw_audio.MONSTER_GAIN:
        live = ROOT / f"mod/audio/{dst}/audio.json"
        audio = read(live)
        for clip in audio["clips"].values():
            for ev in clip:
                ev["volume"] = mhw_audio.MONSTER_GAIN[em]
        write(WORK / f"package/audio/{dst}/audio.json", audio)
        inputs[live.relative_to(ROOT).as_posix()] = digest(live)
    write(folder / "report.json", {"em": em, "model": dst, "old_build": str(old), "profile": mhw_hits.projectile_profile(em),
                                  "shots": hits, "projectile_sources": len(sources), "new_dummies": len(added), "inputs": inputs})
    shutil.copy2(folder / "spec.json", spec_path)
    print(f"{entry['name']}: staged, {len(sources)} projectile rows, {len(added)} launch points; NPC/HP unchanged", flush=True)


def deploy():
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before deploying")
    ready = read(WORK / "ready.json")
    for path, expected in ready["package_files"].items():
        if digest(WORK / "package" / path) != expected:
            raise ValueError(f"Staged package changed: {path}")
    for path, expected in ready.get("roster_specs", {}).items():
        if digest(ROOT / path) != expected:
            raise ValueError(f"Roster spec changed since staging: {path}")
    for report in WORK.glob("c67*/report.json"):
        for path, expected in read(report)["inputs"].items():
            if digest(ROOT / path) != expected:
                raise ValueError(f"Live asset changed since staging; restage before deploying: {path}")
    for src in (WORK / "package").rglob("*"):
        if src.is_file():
            dst = ROOT / "mod" / src.relative_to(WORK / "package")
            backup = WORK / "before_install" / src.relative_to(WORK / "package")
            backup.parent.mkdir(parents=True, exist_ok=True)
            if dst.exists() and not backup.exists():
                shutil.copy2(dst, backup)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    print("Overlay installed. Run bash tools/ror2/reinstall_regulation.sh; no full native roll needed.")


def finalize():
    # Always finish from the actual live TAE: old build JSON predates balloon-mask and death-mist edits.
    # The dedicated patcher replaces type 2 only and proves every other event survives byte-for-byte.
    for p in WORK.glob("c67*/report.json"):
        report = read(p)
        path = f"mod/chr/{report['model']}.anibnd.dcx"
        if digest(ROOT / path) != report["inputs"][path]:
            raise ValueError(f"Live animation asset changed during staging: {path}")
        patch_tae(report["model"])
    # Retain only the per-monster boosts selected by the completed loudness audit.
    for entry in mhw_roster.BY_EM.values():
        if entry["em"] not in mhw_audio.MONSTER_GAIN:
            (WORK / f"package/audio/{entry['dst']}/audio.json").unlink(missing_ok=True)
    specs = {f"extracted/sekiro/roster_specs/{read(p)['model']}.json" for p in WORK.glob("c67*/report.json")}
    write(WORK / "ready.json", {"package_files": {p.relative_to(WORK / "package").as_posix(): digest(p)
                                                for p in (WORK / "package").rglob("*") if p.is_file()},
                                "roster_specs": {p: digest(ROOT / p) for p in specs}})
    print("Staged asset and roster hashes sealed; no live assets installed.")


def patch_tae(dst):
    assembly = WORK / "tae_tool/OwnerEffectTae.dll"
    if not assembly.exists():
        subprocess.run(["dotnet", "build", str(ROOT / "tools/mhw/OwnerEffectTae/OwnerEffectTae.csproj"), "-c", "Release",
                        "-o", str(assembly.parent)], cwd=ROOT, check=True, capture_output=True)
    result = subprocess.run([str(assembly.with_suffix(".exe")), str(ROOT / f"mod/chr/{dst}.anibnd.dcx"),
                             str(WORK / dst / "tae_events.json"), str(WORK / f"package/chr/{dst}.anibnd.dcx"),
                             str(WORK / dst / "preserved_tae_report.json")], cwd=ROOT / "tools/smithbox", capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--deploy", action="store_true")
    ap.add_argument("--finalize", action="store_true")
    ap.add_argument("--only", help="comma-separated em ids")
    args = ap.parse_args()
    if args.deploy:
        deploy()
    elif args.finalize:
        finalize()
    else:
        (WORK / "ready.json").unlink(missing_ok=True)
        for entry in mhw_roster.BY_EM.values():
            if entry["em"] != "em127" and (not args.only or entry["em"] in args.only.split(",")):
                stage(entry)
        if not args.only:
            finalize()
