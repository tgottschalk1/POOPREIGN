"""Find, validate and catalog the owner's Bloodborne dump; list exactly which files each roster boss needs.

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_source.py status  [--game-dir DIR]
    tools/.venv/Scripts/python.exe tools/bloodborne/bb_source.py catalog [--game-dir DIR] [--roster FILE] [--hash]

status:  title id / version / DLC from sce_sys/param.sfo, fixture marker, how much of Smithbox's PS4 file
         dictionary is present.
catalog: extracted/bloodborne/catalog.json + extracted/bloodborne/REQUIRED_FILES.md. Works without a dump (every file
         reported missing), so the list of files the owner must provide is always current. Map-area files (placements,
         event scripts, area effects, area music) are listed for every area until bb_identify.py has found the boss's
         map; after that only its own area is needed.
Read-only: nothing is written into the source folder.
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import (LANGUAGES, OUT, MissingSource, characters, dictionary, is_fixture, locate, read_json, read_sfo,  # noqa: E402
                       roster, sha256, write_json)

SHARED = {
    "/param/gameparam/gameparam.parambnd.dcx": "NpcParam / NpcThinkParam / AtkParam / Bullet / BehaviorParam / SpEffect rows",
    "/msg/engus/item.msgbnd.dcx": "English text (NPC names)",
    "/msg/engus/menu.msgbnd.dcx": "English menu text (boss bar names)",
    "/script/aicommon.luabnd.dcx": "battle AI goals (Lua 5.0 bytecode)",
    "/mtd/allmaterialbnd.mtdbnd.dcx": "material definitions (default textures of empty FLVER slots)",
    "/parts/common_body.tpf.dcx": "shared body textures some characters reference",
    "/sfx/frpg_sfxbnd_commoneffects.ffxbnd.dcx": "always-loaded effects",
    "/sound/sprj_main.fev": "shared sound events",
    "/sound/sprj_main_eng.fsb": "shared sound samples (English bank)",
    "/action/eventnameid.txt": "HKS action event names",
}
DLC_SHARED = {"/sfx/frpg_sfxbnd_dlceffects.ffxbnd.dcx": "The Old Hunters effects"}
AREA_PATTERNS = {
    "placements": r"^/map/mapstudio/m{a}_\d\d_\d\d_\d\d\.msb\.dcx$",
    "events": r"^/event/m{a}(_\d\d_\d\d_\d\d)?\.emevd\.dcx$",
    "area_ai": r"^/script/m{a}_\d\d_\d\d_\d\d\.luabnd\.dcx$",
    "area_effects": r"^/sfx/frpg_sfxbnd_m{a}\w*\.ffxbnd\.dcx$",
    "area_sound": r"^/sound/sprj_(s|x)?m{a}(_eng)?\.(fev|fsb)$",
}


def character_files(chr_id, known, main):
    """(path, purpose, required) for one source character, as named in the PS4 dictionary."""
    rows = [(f"/chr/{chr_id}.chrbnd.dcx", "model, embedded textures, ragdoll / cloth Havok", main),
            (f"/chr/{chr_id}.anibnd.dcx", "skeleton, animations (hk2014), TAE events", main),
            (f"/chr/{chr_id}_2.tpf.dcx", "additional textures", False),
            (f"/action/script/{chr_id}.hks", "HKS action script (state / animation requests)", False),
            (f"/sound/sprj_{chr_id}.fev", "FMOD sound events", False),
            (f"/sound/sprj_{chr_id}.fsb", "FMOD sound samples", False),
            (f"/sound/sprj_{chr_id}_eng.fsb", "English voice samples", False)]
    return [(p, why, req) for p, why, req in rows if p.lower() in known or req]


def model_dependencies(m, known, areas, identity):
    deps = []
    fight = {m["source"]["chr"], *(p["chr"] for p in m.get("phases", []) if p.get("chr"))}
    for c in characters(m):
        main = c in fight
        deps += [{"path": p, "purpose": why, "required": req, "for": c} for p, why, req in character_files(c, known, main)]
    for p, why in {**SHARED, **(DLC_SHARED if m.get("dlc") else {})}.items():
        deps.append({"path": p, "purpose": why, "required": True, "for": "shared"})
    found = identity.get(m["key"], {}).get("areas")
    for a in (found or areas):
        for kind, pattern in AREA_PATTERNS.items():
            rx = re.compile(pattern.format(a=a))
            for p in sorted(k for k in known if rx.match(k)):
                deps.append({"path": p, "purpose": kind, "required": bool(found), "for": f"m{a}"})
    return deps


def present(data_dir, dict_paths):
    """dictionary path (lower) -> actual file, matching case-insensitively (PS4 dumps keep the original casing)."""
    found = {}
    if data_dir is None:
        return found
    for f in data_dir.rglob("*"):
        if f.is_file():
            found["/" + f.relative_to(data_dir).as_posix().lower()] = f
    return found


def status(args):
    try:
        title, data = locate(args.game_dir)
    except MissingSource as e:
        print(f"NO SOURCE: {e}")
        return 2
    sfo_path = title / "sce_sys/param.sfo"
    sfo = read_sfo(sfo_path) if sfo_path.exists() else {}
    r = roster(args.roster)
    paths = dictionary()
    found = present(data, paths)
    known = {p.lower() for p in paths}
    have = sum(1 for p in known if p in found)
    print(f"title dir: {title}\ndata dir:  {data}")
    print(f"fixture:   {is_fixture(title)}")
    print(f"TITLE_ID {sfo.get('TITLE_ID', '?')}  APP_VER {sfo.get('APP_VER', '?')}  VERSION {sfo.get('VERSION', '?')}  CATEGORY {sfo.get('CATEGORY', '?')}")
    if sfo and sfo.get("TITLE_ID") not in r["source_title_ids"]:
        print(f"WARNING: title id is not {r['source_title_ids']}: file names may differ from the dictionary")
    if sfo and sfo.get("APP_VER") != r["required_version"]:
        print(f"WARNING: version {sfo.get('APP_VER')} is not {r['required_version']} (DLC data ships with the 1.09 update)")
    print(f"eboot.bin: {(title / 'eboot.bin').exists()}")
    print(f"dictionary files present: {have} / {len(known)}; files not in the dictionary: {len(set(found) - known)}")
    return 0


def catalog(args):
    paths = dictionary()
    known = {p.lower(): p for p in paths}
    try:
        title, data = locate(args.game_dir)
        source = {"title_dir": str(title), "data_dir": str(data), "fixture": is_fixture(title)}
        sfo_path = title / "sce_sys/param.sfo"
        if sfo_path.exists():
            source["sfo"] = read_sfo(sfo_path)
    except MissingSource as e:
        title = data = None
        source = {"missing": str(e)}
    found = present(data, paths)
    areas = sorted({m.group(1) for p in known if (m := re.match(r"^/map/mapstudio/m(\d\d)_", p))})
    identity_file = OUT / "identity.json"
    identity = read_json(identity_file)["models"] if identity_file.exists() else {}
    r = roster(args.roster)
    models = {}
    for m in r["models"]:
        deps = model_dependencies(m, known, areas, identity)
        for d in deps:
            f = found.get(d["path"].lower())
            d["present"] = f is not None
            if f is not None:
                d["size"] = f.stat().st_size
                if args.hash:
                    d["sha256"] = sha256(f)
        missing = [d["path"] for d in deps if d["required"] and not d["present"]]
        models[m["key"]] = {"name": m["name"], "status": "READY_TO_EXTRACT" if not missing else "MISSING_SOURCE_FILES",
                            "missing_required": missing, "files": deps}
    report = {"source": source, "dictionary_files": len(known), "dictionary_present": sum(1 for p in known if p in found),
              "map_areas": areas, "identity_resolved": sorted(identity), "models": models}
    write_json(OUT / "catalog.json", report)
    write_required(report, r)
    states = Counter(v["status"] for v in models.values())
    print(f"catalog: {dict(states)} -> {OUT / 'catalog.json'}, {OUT / 'REQUIRED_FILES.md'}")
    return 0


def write_required(report, r):
    lines = ["# Bloodborne files the import needs", "",
             "Generated by `tools/bloodborne/bb_source.py catalog`; paths are relative to the dump's `dvdroot_ps4`.",
             f"Source: {report['source'].get('data_dir') or report['source'].get('missing')}", ""]
    for m in r["models"]:
        info = report["models"][m["key"]]
        lines += [f"## {m['priority']}. {m['name']} ({info['status']})", "", "| file | for | purpose | required | present |", "|---|---|---|---|---|"]
        for d in info["files"]:
            if d["for"].startswith("m") and not d["required"]:
                continue  # area candidates are summarised below
            lines.append(f"| `{d['path']}` | {d['for']} | {d['purpose']} | {'yes' if d['required'] else 'if present'} | {'yes' if d['present'] else 'no'} |")
        area = sorted({d["for"] for d in info["files"] if d["for"].startswith("m") and not d["required"]})
        if area:
            lines += ["", f"Map areas not resolved yet: placements / events / area AI / effects / music of {', '.join(area)} are read by "
                      "`bb_identify.py` to find this boss; afterwards only its own area is required."]
        lines.append("")
    (OUT / "REQUIRED_FILES.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["status", "catalog"])
    p.add_argument("--game-dir")
    p.add_argument("--roster")
    p.add_argument("--hash", action="store_true", help="sha256 of every present dependency")
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    return status(args) if args.command == "status" else catalog(args)


if __name__ == "__main__":
    sys.exit(main())
