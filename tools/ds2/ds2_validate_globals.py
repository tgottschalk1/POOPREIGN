"""Global (cross-model) runtime dependencies of the DARK SOULS II roster: what the INSTALLED assets actually resolve.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_validate_globals.py           -> logs/ds2_globals.json + a summary
    tools/.venv/Scripts/python.exe tools/ds2/ds2_validate_globals.py --staged  -> also accept a staged (not installed)
                                                                                  player-grabs build as the receivers

Every per-model gate in this pipeline stats files that belong to one model. The dependencies that broke on
2026-11-02 are the ones no model owns:

  * a paired grab's ThrowParam defAnimId is a c0000 clip family in the SHARED player archives (all four installed
    grabs pointed at families that had never been installed anywhere);
  * a critical receiver's defAnimId is an animation in the VICTIM's own archives (every model named 12000 / 12100,
    which no DS2 model has, or inherited the donor's 11050 / 11060, which the graph left unmapped);
  * a converted source effect lives in mod/sfx/sfxbnd_<model>.ffxbnd.dcx (0 of 20 existed while 16 reported "ok").

So this resolves each installed row against the real binders instead of trusting a status string: it reads the
installed ThrowParam rows from the roster specs, the animation ids from each model's TAE and animation bank, and the
effect ids from each model's effect binder. Every unsupported mechanic is listed, never silently dropped.
Exit status is non-zero when a row is unreachable.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import GRAB_RECEIVER_ARCHIVES, OUT, ROOT, nrtool, read_json, write_json  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

SPECS = ROOT / "extracted/sekiro/roster_specs"
MOD_CHR = ROOT / "mod/chr"
MOD_SFX = ROOT / "mod/sfx"
WORK = OUT / "globals"
# ThrowParam id -> what the row is for (sekiro_params.receiver_rows / grab_pair_rows).
KINDS = {11: "backstab receiver", 13: "riposte receiver", 14: "stance-break critical",
         17: "stance-break critical (alt)", 34: "paired grab"}
CLIP_BASE = 1000000000     # NrAppendAnims / pack-anims entry id = CLIP_BASE + group * 1000000 + id


_donor_cache = {}


def donor_def_anim(copy_from):
    """defAnimId a row inherits from its copy_from donor, read from the installed regulation.

    A row with no explicit defAnimId is NOT unknowable: the native donor carries one (14460000 -> 11060,
    17460000 -> 11050), and that is the id the engine would ask the victim to play."""
    if copy_from not in _donor_cache:
        regulation = ROOT / "mod/regulation.bin"
        result = nrtool("param-dump", "ThrowParam", copy_from, "^defAnimId$", regulation.resolve(), check=False)
        values = [int(line.split("=")[1]) for line in result.stdout.splitlines() if "defAnimId" in line]
        _donor_cache[copy_from] = values[0] if values else None
    return _donor_cache[copy_from]


def tae_ids(archive, entry, tag):
    """Animation ids in a binder's TAE (binder-get + tae-dump; the engine resolves defAnimId against these)."""
    WORK.mkdir(parents=True, exist_ok=True)
    tae, dump = WORK / f"{tag}.tae", WORK / f"{tag}_tae.json"
    nrtool("binder-get", archive, entry, tae)
    nrtool("tae-dump", tae, "NR", "--json", dump, cwd=ROOT / "tools/smithbox")
    return {a["id"]: a.get("file") for a in read_json(dump)}


def clip_ids(*archives):
    """Animation ids whose HKX is present (aNNN_DDDDDD.hkx entries of the given banks)."""
    out = set()
    for archive in archives:
        if not Path(archive).exists():
            continue
        for e in Binder.from_path(archive).entries:
            if e.entry_id >= CLIP_BASE and Path(e.name).suffix == ".hkx":
                out.add(e.entry_id - CLIP_BASE)
    return out


def player_receivers(staged):
    """(archive paths, animation ids, clip ids) of the shared player receivers, or None when not installed."""
    paths = {name: MOD_CHR / name for name in GRAB_RECEIVER_ARCHIVES}
    where = "mod/chr"
    if not all(p.exists() for p in paths.values()) and staged:
        builds = sorted((OUT / "build").glob("player-grabs-*/player"))
        builds = [b for b in builds if all((b / name).exists() for name in GRAB_RECEIVER_ARCHIVES)]
        if builds:
            paths = {name: builds[-1] / name for name in GRAB_RECEIVER_ARCHIVES}
            where = str(builds[-1].relative_to(ROOT))
    if not all(p.exists() for p in paths.values()):
        return None, [str(p.relative_to(ROOT)) for p in paths.values() if not p.exists()], where
    animations = tae_ids(paths["c0000.anibnd.dcx"], 5000000, "c0000")
    return {"paths": {k: str(v.relative_to(ROOT)) for k, v in paths.items()}, "where": where,
            "animations": set(animations), "clips": clip_ids(paths["c0000_a00_hi.anibnd.dcx"])}, [], where


def main(staged=False):
    roster = {m["dst"]: m for m in read_json(ROOT / "data/ds2_roster.json")["models"]}
    player, missing_player, where = player_receivers(staged)
    errors, report = [], {"player_receivers": {"source": where, "missing": missing_player}, "models": {}}
    for name in missing_player:
        errors.append(f"shared player receivers: {name} is not installed (every paired grab row is unreachable)")

    for spec_path in sorted(SPECS.glob("c6[0-9][0-9][0-9].json")):
        dst = spec_path.stem
        if dst not in roster:
            continue
        rows = [r for r in read_json(spec_path)["rows"] if r["param"] == "ThrowParam"]
        anibnd = MOD_CHR / f"{dst}.anibnd.dcx"
        model = {"installed": anibnd.exists(), "throw_rows": len(rows), "resolved": [], "unreachable": [],
                 "unsupported": [], "effects": None}
        report["models"][dst] = model
        if not anibnd.exists():
            if rows:
                errors.append(f"{dst}: {len(rows)} ThrowParam row(s) installed but mod/chr/{dst}.anibnd.dcx is not")
            continue
        own_anims = tae_ids(anibnd, 5000000, dst)
        own_clips = clip_ids(anibnd, MOD_CHR / f"{dst}_div00.anibnd.dcx")
        for r in rows:
            kind = KINDS.get(r["id"] // 1000000, f"ThrowParam {r['id']}")   # 11/13/14/17/34 + model * 100
            animation, inherited = r["set"].get("defAnimId"), False
            if animation is None:          # not set by the builder: resolve the donor's own native receiver id
                animation, inherited = donor_def_anim(r.get("copy_from")), True
            if animation is None:
                model["unsupported"].append({"row": r["id"], "kind": kind,
                                             "why": f"neither the row nor its donor {r.get('copy_from')} names a defAnimId"})
                errors.append(f"{dst}: {kind} row {r['id']} has no defAnimId and its donor {r.get('copy_from')} "
                              "is not in the installed regulation")
                continue
            if r["id"] // 1000000 == 34:    # paired grab: the victim is the player, not this model
                if player is None:
                    model["unreachable"].append({"row": r["id"], "kind": kind, "animation": animation,
                                                 "why": "the shared player archives are not installed"})
                    continue
                ok = animation in player["animations"] and animation in player["clips"]
                target = {"row": r["id"], "kind": kind, "animation": animation, "victim": "c0000",
                          "in_tae": animation in player["animations"], "clip_present": animation in player["clips"]}
            else:
                ok = animation in own_anims and animation in own_clips
                target = {"row": r["id"], "kind": kind, "animation": animation, "victim": dst,
                          "in_tae": animation in own_anims, "clip_present": animation in own_clips,
                          "tae_file": own_anims.get(animation)}
            target["inherited_from"] = r.get("copy_from") if inherited else None
            (model["resolved"] if ok else model["unreachable"]).append(target)
            if not ok:
                errors.append(f"{dst}: {kind} row {r['id']} names animation {animation}"
                              f"{' (inherited from ' + str(r.get('copy_from')) + ')' if inherited else ''}, which the "
                              f"victim ({target['victim']}) does not have (TAE {target['in_tae']}, clip {target['clip_present']})")

        binder = MOD_SFX / f"sfxbnd_{dst}.ffxbnd.dcx"
        fxr = sorted(int(Path(e.name).stem[1:]) for e in Binder.from_path(binder).entries
                     if Path(e.name).suffix == ".fxr" and Path(e.name).stem[1:].isdigit()) if binder.exists() else []
        model["effects"] = {"binder": binder.exists(), "fxr": len(fxr), "ids": fxr[:8]}
        folder = ROOT / "bosses/DarkSouls2" / roster[dst]["variants"][0]["folder"] / "boss.json"
        claims = [x for x in read_json(folder).get("pipeline", {}).get("limitations", [])
                  if x.startswith("source effects:")] if folder.exists() else []
        model["effects"]["boss_json"] = claims
        if claims and "DLsE billboards" in claims[0] and not fxr:
            errors.append(f"{dst}: boss.json claims converted source effects, mod/sfx/sfxbnd_{dst}.ffxbnd.dcx "
                          f"{'has no FXR' if binder.exists() else 'does not exist'}")

    # The build reports themselves: a model that installed a grab must have recorded a real mod/chr stat for the
    # shared receivers, not echoed data/ds2_grabs.json.
    newest = {}
    for path in sorted((OUT / "build").glob("c6[0-9][0-9][0-9]-*/build_report.json")):
        data = read_json(path)
        if data.get("status") == "installed":
            newest[data.get("dst")] = (path, data)
    for dst, (path, data) in sorted(newest.items()):
        if not data.get("grabs"):
            continue
        stat = data.get("grabs_receiver_installed")
        if not isinstance(stat, dict) or not stat:
            errors.append(f"{dst}: build report claims {len(data['grabs'])} grab(s) without recording whether the "
                          f"shared player receivers are installed ({path.parent.name}; rebuild and reinstall)")
        elif not all(stat.values()):
            errors.append(f"{dst}: the shared player receivers it needs are not installed "
                          f"({sorted(k for k, v in stat.items() if not v)})")
        report["models"].setdefault(dst, {})["grabs_receiver_installed"] = stat

    report["errors"] = errors
    report["summary"] = {"models": len(report["models"]),
                         "rows_resolved": sum(len(m["resolved"]) for m in report["models"].values()),
                         "rows_unreachable": sum(len(m["unreachable"]) for m in report["models"].values()),
                         "rows_unsupported": sum(len(m["unsupported"]) for m in report["models"].values()),
                         "models_with_effects": sum(1 for m in report["models"].values() if (m["effects"] or {}).get("fxr"))}
    write_json(ROOT / "logs/ds2_globals.json", report)
    print(json.dumps(report["summary"], indent=1))
    for e in errors:
        print("FAIL", e)
    print(f"{len(errors)} problem(s) -> logs/ds2_globals.json")
    return 1 if errors else 0


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--staged", action="store_true", help="accept the newest staged player-grabs build as the receivers")
    sys.exit(main(p.parse_args().staged))
