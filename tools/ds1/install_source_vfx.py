"""Original DARK SOULS effects onto an installed DS1 import, without rebuilding the character.

    tools/.venv/Scripts/python.exe tools/ds1/install_source_vfx.py <FolderName> [...] [--install]

For each bosses/DarkSouls1/<FolderName> with a source_vfx.json (format: tools/ds1/ds1_vfx.py build()):
  1. copy the installed mod/chr/<dst>.anibnd.dcx into a workspace (extracted/build/ds1vfx-<dst>-<stamp>);
  2. NrTool tae-strip-ffx: remove this model's previously converted effect events (850M block) and the reviewed
     stand-in effects listed in source_vfx.json "strip" (Gwyn: native Gladius blade 412000, native fire 4500);
  3. tools/ds1/ds1_vfx.py: convert the source TAE's one-shot / span effect events, the resident effects and the
     configured projectiles' original bullet / hit effects; pack sfxbnd_<dst>.ffxbnd.dcx; add TAE events;
  4. projectiles (source_vfx.json "bullets", default true): every configured projectile whose DSR bullet has an
     sfxId_Bullet / sfxId_Hit gets the converted original effect, as an amend_existing Bullet row in
     data/poopreign/ds1_source_vfx_amendments.json (full regulation rebuilds include it automatically);
  5. --install (game closed): back up and copy the anibnd + effect binder into mod/, write the amendment rows.
     Then apply them: tools/convert/build_sekiro_regulation.py --amend-only data/poopreign/ds1_source_vfx_amendments.json --install
Without --install only the workspace is written (safe while the game runs).
"""
from datetime import datetime
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).parent))
import ds1_vfx  # noqa: E402

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
DONOR = ROOT / "extracted/ds1/c4350_donor"   # native template TAE: event 96 shape, resident template anim 1701 / FFX 1651


def game_running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout
    return "nightreign.exe" in out.lower()


def read(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def nr(*args):
    r = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, encoding="utf-8", errors="replace")
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{(r.stdout + r.stderr)[-2500:]}")
    return r.stdout


def donor_tae():
    tae = DONOR / "c4350.anibnd.dcx"
    if not tae.exists():
        nr("extract", "/chr/c4350.anibnd.dcx", DONOR)
        found = next(DONOR.rglob("c4350.anibnd.dcx"), None)
        if found is None:
            raise FileNotFoundError("c4350.anibnd.dcx not extracted")
        if found != tae:
            shutil.copy2(found, tae)
    return tae


AMENDMENTS = ROOT / "data/poopreign/ds1_source_vfx_amendments.json"


def bullet_uses(folder, dst, cfg):
    """(uses, wanted) for the configured projectiles: their original DSR sfxId_Bullet (persistent) / sfxId_Hit."""
    params = read(folder / "params.json")
    marked = params.get("projectiles", {}) if cfg.get("bullets", True) else {}
    if not marked:
        return [], {}
    sys.path.insert(0, str(ROOT / "tools/convert"))
    combat = ROOT / "extracted/ds1/combat" / f"{dst}_combat.json"
    if not combat.exists():
        combat.parent.mkdir(parents=True, exist_ok=True)
        boss = read(folder / "boss.json")
        subprocess.run([sys.executable, str(ROOT / "tools/convert/ds1_combat_export.py"), str(boss["source"]["npc_param"]),
                        str(boss["source"]["behavior_variation"]), str(combat)], check=True, cwd=ROOT, capture_output=True)
    bullets = read(combat).get("projectile_dependencies", {}).get("bullets", {})
    uses, wanted = [], {}
    for sid in marked:
        b = bullets.get(str(sid), {})
        ghost, hit = b.get("sfxId_Bullet", -1), b.get("sfxId_Hit", -1)
        if ghost <= 0 and hit <= 0:
            continue
        wanted[sid] = {"bullet": ghost, "hit": hit, "row": marked[sid]["id"]}
        if ghost > 0:
            uses.append({"source": ghost, "persistent": True})
        if hit > 0:
            uses.append({"source": hit})
    return uses, wanted


def write_amendments(boss_id, ids, dst):
    """Bullet rows that got a converted effect: rows of a roster spec (extracted/sekiro/roster_specs/<dst>.json, the
    DS1 expansion imports) are patched there, as tools/ds3/refresh_bullet_aim.py does (the regulation build refuses to
    amend a row a spec defines); rows of the frozen base regulation go to the shared amendment file."""
    spec_path = ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json"
    spec = read(spec_path) if spec_path.exists() else None
    spec_rows = {r["id"]: r for r in spec["rows"] if r["param"] == "Bullet"} if spec else {}
    data = read(AMENDMENTS) if AMENDMENTS.exists() else {
        "comment": "Original DARK SOULS bullet / hit effects (FXR1 -> native, tools/ds1/install_source_vfx.py) on the DS1 "
                   "imports' projectile rows; replaces the reviewed native stand-in visuals (owner 2026-12-08: 'taken "
                   "directly from ds1').", "rows": []}
    data["rows"] = [r for r in data["rows"] if r.get("boss") != boss_id]
    for sid, v in sorted(ids.items()):
        if v["sfx_bullet"] <= 0 and v["sfx_hit"] <= 0:
            continue
        sets = {"bulletSfxDeleteType_byHit": 1, "bulletSfxDeleteType_byLifeDead": 1, "bulletSfxDeleteType_byForceErase": 1}
        if v["sfx_bullet"] > 0:
            sets["sfxId_Bullet"] = v["sfx_bullet"]
        if v["sfx_hit"] > 0:
            sets.update(sfxId_Hit=v["sfx_hit"], sfxId_Flick=v["sfx_hit"])
        if v["row"] in spec_rows:
            spec_rows[v["row"]]["set"].update(sets)
            continue
        data["rows"].append({"param": "Bullet", "id": v["row"], "amend_existing": True, "boss": boss_id,
                             "name": f"[DS1] {boss_id} bullet {sid}: DSR effects {v['source']['bullet']} / {v['source']['hit']}",
                             "set": sets})
    AMENDMENTS.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    if spec is not None:
        spec_path.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    print(f"amendments: {sum(1 for r in data['rows'] if r.get('boss') == boss_id)} bullet rows for {boss_id}")


def run(folder_name, install):
    folder = ROOT / "bosses/DarkSouls1" / folder_name
    boss = read(folder / "boss.json")
    cfg_path = folder / "source_vfx.json"
    if not cfg_path.exists():
        raise SystemExit(f"{folder_name}: no source_vfx.json")
    cfg = read(cfg_path)
    dst, src = boss["spawn"]["model"], boss["source"]["chr"]
    live_anibnd = ROOT / "mod/chr" / f"{dst}.anibnd.dcx"
    work = ROOT / "extracted/build" / f"ds1vfx-{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    stage = work / "package"
    (stage / "chr").mkdir(parents=True)
    anibnd = stage / "chr" / f"{dst}.anibnd.dcx"
    shutil.copy2(live_anibnd, anibnd)
    block = ds1_vfx.effect_id(dst, 0)
    ds1_vfx.write_json(work / "strip.json", {"ids": cfg.get("strip", []), "ranges": [[block, block + 999]], "types": cfg.get("strip_types", [96])})
    nr("tae-strip-ffx", anibnd, work / "strip.json", work / "strip_report.json")
    extra, wanted = bullet_uses(folder, dst, cfg)
    report = ds1_vfx.build(cfg_path, ds1_vfx.DSR / "chr" / f"{src}.anibnd.dcx", dst, anibnd, donor_tae(),
                           folder / "animations.json", work, stage, nr, extra_uses=extra)
    jobs = report.get("jobs", {})
    ids = {}
    for sid, w in wanted.items():
        ids[sid] = {"row": w["row"], "sfx_bullet": jobs.get(f"{w['bullet']}:None:1", -1),
                    "sfx_hit": jobs.get(f"{w['hit']}:None:0", -1), "source": {"bullet": w["bullet"], "hit": w["hit"]}}
    report["bullets"] = ids
    ds1_vfx.write_json(work / "install_report.json", report)
    print(f"{folder_name} ({dst}): {report.get('converted_sources', 0)}/{report.get('wanted', 0)} source effects, "
          f"{report.get('tae_events', 0)} TAE events, {report.get('resident', 0)} resident, {len(ids)} bullets; "
          f"skipped {sorted(report.get('skipped', {}))}; workspace {work.relative_to(ROOT)}")
    if not install:
        return work
    if game_running():
        raise SystemExit("nightreign.exe is running: install with the game closed")
    backup = ROOT / "backups" / f"ds1vfx_{folder_name}_{datetime.now():%Y%m%d_%H%M%S}"
    sfx = stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"
    for path, target in ((anibnd, live_anibnd), (sfx, ROOT / "mod/sfx" / sfx.name)):
        if not path.exists():
            continue
        if target.exists():
            (backup / target.parent.name).mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.parent.name / target.name)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    write_amendments(boss["id"], ids, dst)
    print(f"installed {dst} anibnd + effect binder (backup {backup.relative_to(ROOT)})")
    return work


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not names:
        raise SystemExit(__doc__)
    for n in names:
        run(n, "--install" in sys.argv)
