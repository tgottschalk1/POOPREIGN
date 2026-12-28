"""Import ELDEN RING (incl. Shadow of the Erdtree) player weapons into Nightreign.

    tools/.venv/Scripts/python.exe tools/weapons/er_weapons.py [--install] [--rebase]

Recipe: data/weapons/er_weapons.json. Everything is read from the owner's ELDEN RING install at build time;
outputs are staged under extracted/weapons/build/<stamp>/ and installed to mod/ only with --install (game closed).

What a weapon needs, and where it comes from (findings: docs/WEAPON_IMPORT.md):
  * moveset     - TAE section a<wepmotionCategory> (a55 Hand-to-Hand, a60 Light Greatsword ...) + its clips.
                  Nightreign's player has no DLC weapon classes (its categories end at 52), so the TAE goes into
                  c0000.anibnd as a new entry and the clips (ER keeps them in c0000_dlc01/02, which Nightreign does
                  not have / uses for its own DLC) are made self-contained and appended to a native division.
  * skill       - TAE section a<600 + SwordArtsParam.swordArtsTypeNew> (a861, a918 ...) + clips, same way.
  * graph       - every player CMSG lists one clip generator per section; ER's generators for the new sections
                  are merged into Nightreign's CMSGs of the same name (NrTool graph-weapon-merge).
  * params      - weapon / skill rows + the BehaviorParam_PC rows the engine derives from the TAE judge ids,
                  and their attack / bullet / SpEffect closure (spec for build_sekiro_regulation.py).
  * model       - wp_a_<equipModelId>(_l).partsbnd.dcx.

The player archives are SHARED with the grab-receiver imports (Sekiro / DS2 / DS3 append to mod/chr/c0000*).
This tool keeps a pre-weapon copy of every player archive it touches in backups/weapon_import_base/ and always
builds from it, so re-running never stacks weapons twice. If another tool replaced an installed archive after our
install, the build stops; rerun with --rebase to take the current installed archive as the new base.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/eldenring"))
from archive import Archive  # noqa: E402
from source_data import SourceParams  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
RECIPE = ROOT / "data/weapons/er_weapons.json"
STEAM = Path("C:/Program Files (x86)/Steam/steamapps/common")
SOURCE = ROOT / "extracted/weapons/source"      # a junction into the main repo: only read
CACHE = ROOT / "extracted/tooling/source"        # files that are not there yet are extracted here
BASE_DIR = ROOT / "backups/weapon_import_base"
RECEIPT = ROOT / "extracted/weapons/installed.json"
MOD_CHR = ROOT / "mod/chr"
GRAPH_ENTRY, TAE_BASE = 7000500, 5000000
ER_DIVISIONS = ["c0000_dlc01", "c0000_dlc02", "c0000_a0x", "c0000_a1x", "c0000_a2x", "c0000_a3x", "c0000_a4x",
                "c0000_a5x", "c0000_a6x", "c0000_a9x", "c0000_a00_hi", "c0000_a00_md", "c0000_a00_lo"]
NR_DIVISIONS = ["c0000_a00_hi", "c0000_a00_md", "c0000_a00_lo", "c0000_a0x", "c0000_a1x", "c0000_a2x",
                "c0000_a3x", "c0000_a4x", "c0000_a5x", "c0000_a6x", "c0000_a9x", "c0000_dlc01"]


def run(*args, log=None):
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=ROOT, capture_output=True, text=True)
    out = result.stdout + result.stderr
    if log:
        Path(log).write_text(out)
    if result.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed:\n{out[-3000:]}")
    return out


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def leaf(name):
    return name.replace("\\", "/").rsplit("/", 1)[-1]


class Sources:
    """ER + NR archive readers; files are extracted once into extracted/weapons/source/<game>/."""

    def __init__(self):
        self.er = Archive(STEAM / "ELDEN RING/Game", "eldenring.exe", ROOT / "extracted/eldenring/archives")
        self.nr = Archive(STEAM / "ELDEN RING NIGHTREIGN/Game", "nightreign.exe", ROOT / "extracted/eldenring/native_headers")
        self._params = None

    def get(self, game, path):
        target = SOURCE / game / path.lstrip("/")
        if not target.exists():
            target = CACHE / game / path.lstrip("/")
        if not target.exists():
            (self.er if game == "ER" else self.nr).extract(path, CACHE / game)
        return target

    def has(self, game, path):
        return (self.er if game == "ER" else self.nr).has(path)

    @property
    def params(self):
        if self._params is None:
            self._params = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
        return self._params


def section_of(name):
    m = re.match(r"a(\d{3})_\d{6}\.hk[xt]$", leaf(name))
    return int(m.group(1)) if m else None


def division_for(section):
    """Native division that receives a section's clips (ER's own base-game layout: weapon classes by decade, every
    skill section a6xx-a8xx in a9x)."""
    if section >= 100:
        return "c0000_a9x"
    return f"c0000_a{section // 10}x"


# ---------------------------------------------------------------- player archive bases

def player_base(name, rebase, receipt):
    """Pre-weapon copy of a shared player archive (see module docstring)."""
    saved = BASE_DIR / name
    installed = MOD_CHR / name
    ours = receipt.get("files", {}).get(name)
    if saved.exists() and not rebase:
        if installed.exists() and ours and digest(installed) != ours:
            raise RuntimeError(f"mod/chr/{name} changed since the weapon install (another importer?). Rerun with "
                               f"--rebase if it no longer contains the weapon additions.")
        return saved
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    if installed.exists():
        if ours and digest(installed) == ours:
            raise RuntimeError(f"--rebase: mod/chr/{name} is our own output; keep the existing base")
        shutil.copy2(installed, saved)
    else:
        shutil.copy2(SRC.get("NR", "/chr/" + name), saved)
    return saved


# ---------------------------------------------------------------- stages

def weapon_sections(weapons):
    p = SRC.params
    out = {}
    for w in weapons:
        f = p.fields("EquipParamWeapon", w["source"])
        arts = p.fields("SwordArtsParam", f["swordArtsParamId"]) if f["swordArtsParamId"] > 0 else None
        w["_er"] = f
        w["_arts"] = arts
        secs = [f["wepmotionCategory"]]
        if arts:
            secs.append(600 + arts["swordArtsTypeNew"])
        w["sections"] = secs
        for s in secs:
            out.setdefault(s, []).append(w["key"])
    return out


def nr_event_bank():
    b = Binder.from_path(SRC.get("NR", "/chr/c0000.anibnd.dcx"))
    tae = next(e for e in b.entries if e.entry_id == TAE_BASE + 23).get_uncompressed_data()
    return tae[0x30]


def stage_animations(work, sections, rebase, receipt, report):
    er_main = Binder.from_path(SRC.get("ER", "/chr/c0000.anibnd.dcx"))
    er_tae = {e.entry_id: e for e in er_main.entries}
    bank = nr_event_bank()
    anibnd = work / "c0000.anibnd.dcx"
    shutil.copy2(player_base("c0000.anibnd.dcx", rebase, receipt), anibnd)
    existing = {e.entry_id for e in Binder.from_path(anibnd).entries}
    tae_dir = work / "tae"
    tae_dir.mkdir()
    # 1. TAE sections. Base-game weapon classes / skills Nightreign already has keep its native section (and clips);
    # their TAE is only dumped so the params stage can read the attack judges. Missing sections are imported.
    native = sorted(s for s in sections if TAE_BASE + s in existing)
    report["native_sections"] = native
    for sec in native:
        path = tae_dir / f"a{sec}.tae"
        run("binder-get", anibnd, TAE_BASE + sec, path)
        run("tae-dump", path, "NR", "--json", tae_dir / f"a{sec}.json", log=tae_dir / f"a{sec}.log")
    sections = {s: v for s, v in sections.items() if s not in native}
    # skill types without an animation section of their own in ELDEN RING either (e.g. staffs: no skill moveset)
    report["no_source_section"] = sorted(s for s in sections if TAE_BASE + s not in er_tae)
    sections = {s: v for s, v in sections.items() if TAE_BASE + s in er_tae}
    report["native_sections"] = native + report["no_source_section"]  # the graph merge skips both
    for sec in sorted(sections):
        eid = TAE_BASE + sec
        data = bytearray(er_tae[eid].get_uncompressed_data())
        if data[:4] != b"TAE ":
            raise RuntimeError(f"a{sec}.tae is not a TAE")
        data[0x30] = bank  # ER player event bank 37 -> NR 40; events are otherwise the same (docs/WEAPON_IMPORT.md)
        path = tae_dir / f"a{sec}.tae"
        path.write_bytes(bytes(data))
        run("binder-set", anibnd, eid, f"a{sec}.tae", path)
        run("tae-dump", path, "ER", "--json", tae_dir / f"a{sec}.json", log=tae_dir / f"a{sec}.log")
    # 2. clips: find the ER archive holding each section, make them self-contained, append to a native division
    clip_dirs = {}
    for name in ER_DIVISIONS:
        path = "/chr/" + name + ".anibnd.dcx"
        if not SRC.has("ER", path):
            continue
        b = Binder.from_path(SRC.get("ER", path))
        present = {section_of(e.name) for e in b.entries} & set(sections)
        for sec in sorted(present):
            out = work / "clips" / division_for(sec)
            run("clips-selfcontain", SRC.get("ER", path), rf"^a{sec:03d}_\d{{6}}\.hkx$", out,
                log=work / f"selfcontain_{name}_a{sec}.log")
            clip_dirs.setdefault(division_for(sec), out)
    missing = set(sections) - {section_of(p.name) for d in clip_dirs.values() for p in d.glob("*.hkx")}
    if missing:
        raise RuntimeError(f"No ER clips found for sections {sorted(missing)}")
    # MHW Great Sword (tools/weapons/weapon_mhw.py): retargeted hunter clips join the a9x division, their a00 entries
    # (attack windows) go into a00.tae
    sys.path.insert(0, str(Path(__file__).parent))
    import weapon_mhw
    mhw = weapon_mhw.all_clips(work)  # the Great Sword + every generic MHW weapon (data/weapons/mhw_*.json)
    clip_dirs.setdefault("c0000_a00_hi", work / "clips" / "c0000_a00_hi")
    donor_tae = work / "nr_a23.tae"
    run("binder-get", SRC.get("NR", "/chr/c0000.anibnd.dcx"), TAE_BASE + 23, donor_tae)
    weapon_mhw.all_tae(work, anibnd, mhw, donor_tae)
    report["mhw_clips"] = {str(k): v["role"] for k, v in sorted(mhw.items())}
    # 3. every clip a new TAE entry plays must exist somewhere in the player's banks. Some entries play clips of
    #    another section (a thrusting shield's a030_030610, a skill's a863_*): those exact clips come from ELDEN RING
    #    too when Nightreign's banks lack them.
    def available():
        names = set()
        for division in NR_DIVISIONS:
            name = division + ".anibnd.dcx"
            src = MOD_CHR / name if (MOD_CHR / name).exists() else SRC.get("NR", "/chr/" + name)
            if (BASE_DIR / name).exists():
                src = BASE_DIR / name
            names |= {leaf(e.name).lower() for e in Binder.from_path(src).entries}
        for d in clip_dirs.values():
            names |= {p.name.lower() for p in d.glob("*.hkx")}
        return names

    def unresolved_files(have):
        out = {}
        for sec in sorted(sections):
            for anim in json.loads((tae_dir / f"a{sec}.json").read_text(encoding="utf-8-sig")):
                f = (anim.get("file") or "").replace(".hkt", ".hkx").lower()
                if f and f not in have:
                    out.setdefault(sec, []).append(f)
        return out

    unresolved = unresolved_files(available())
    stray = sorted({f for v in unresolved.values() for f in v})
    if stray:
        for name in ER_DIVISIONS:
            path = "/chr/" + name + ".anibnd.dcx"
            if not SRC.has("ER", path):
                continue
            inside = {leaf(e.name).lower() for e in Binder.from_path(SRC.get("ER", path)).entries}
            for f in [f for f in stray if f in inside]:
                out = work / "clips" / division_for(section_of(f))
                run("clips-selfcontain", SRC.get("ER", path), "^" + re.escape(f[:-4]) + r"\.hkx$", out,
                    log=work / f"selfcontain_stray_{f[:-4]}.log")
                clip_dirs.setdefault(division_for(section_of(f)), out)
                stray.remove(f)
        report["stray_clips"] = sorted({f for v in unresolved.values() for f in v})
        # references ELDEN RING itself cannot resolve either (dangling in the source TAE, e.g. a030_030610 of the
        # thrusting shield section): the original game never plays them, so they are recorded, not fatal
        report["dangling_in_er"] = sorted(stray)
        unresolved = {k: [f for f in v if f not in stray] for k, v in unresolved_files(available()).items()}
        unresolved = {k: v for k, v in unresolved.items() if v}
    report["animations"] = {"sections": sorted(sections), "event_bank": bank,
                            "clips": {d: len(list(p.glob("*.hkx"))) for d, p in clip_dirs.items()},
                            "unresolved_clip_files": unresolved}
    if unresolved:
        raise RuntimeError(f"TAE entries reference clips that are in no player bank: "
                           f"{ {k: v[:5] for k, v in unresolved.items()} }")
    staged = {"c0000.anibnd.dcx": anibnd}
    for division, clips in clip_dirs.items():
        name = division + ".anibnd.dcx"
        base = player_base(name, rebase, receipt)
        run("nr-append-anims", base, clips, work / name, work / f"{division}_append.json")
        staged[name] = work / name
    return staged


def stage_graph(work, sections, rebase, receipt, report):
    er_graph = work / "er_graph.hkx"
    run("binder-get", SRC.get("ER", "/chr/c0000.behbnd.dcx"), GRAPH_ENTRY, er_graph)
    behbnd = work / "c0000.behbnd.dcx"
    shutil.copy2(player_base("c0000.behbnd.dcx", rebase, receipt), behbnd)
    nr_graph = work / "nr_graph.hkx"
    run("binder-get", behbnd, GRAPH_ENTRY, nr_graph)
    merged = work / "graph.hkx"
    sections = [s for s in sections if s not in report.get("native_sections", [])]  # native: graph already has them
    out = run("graph-weapon-merge", er_graph, nr_graph, ",".join(map(str, sorted(sections))), merged,
              work / "graph_merge.json")
    sys.path.insert(0, str(Path(__file__).parent))
    import weapon_mhw
    if report.get("mhw_clips"):  # Event<id> states for the MHW clips (ForceAnimation path)
        with_events = work / "graph_mhw.hkx"
        report["mhw_graph"] = weapon_mhw.graph(work, merged, with_events, {int(k): {"loop": weapon_mhw.json.loads(
            (weapon_mhw.CACHE / f"a000_{int(k):06d}.json").read_text())["loop"]} for k in report["mhw_clips"]})
        merged = with_events
    run("binder-replace", behbnd, GRAPH_ENTRY, merged)
    merge = json.loads((work / "graph_merge.json").read_text())
    report["graph"] = {"summary": out.strip().splitlines()[-1], "added": merge["added"],
                       "added_per_section": merge["added_per_section"],
                       "er_only_states": sorted({m["cmsg"] for m in merge["er_only_cmsgs"]})}
    return {"c0000.behbnd.dcx": behbnd}


def install(staged, report):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"],
                                                   text=True).lower():
        raise RuntimeError("Close Nightreign before installing")
    backup = ROOT / "backups/weapon_import" / datetime.now().strftime("%Y%m%d_%H%M%S")
    backup.mkdir(parents=True)
    files = {}
    for rel, src in staged.items():
        target = ROOT / "mod" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            (backup / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / rel)
        shutil.copy2(src, target)
        if digest(target) != digest(src):
            raise RuntimeError(f"install hash mismatch {rel}")
        files[Path(rel).name if rel.startswith("chr/") else rel] = digest(target)
    bundle = report.get("materials_bundle")
    if bundle:
        sys.path.insert(0, str(ROOT / "tools"))
        from merge_materials import merge
        added, _ = merge(bundle, backup_dir=backup / "material")
        print(f"materials: merged {len(added)} into mod/material/allmaterial.matbinbnd.dcx")
    spec = staged_spec(report)
    if spec:
        SPEC_TARGET.write_text(Path(spec).read_text())
        print(f"regulation spec -> {SPEC_TARGET.relative_to(ROOT)} (run tools/lab/install_lab_warps.py --install and "
              f"bash tools/ror2/reinstall_regulation.sh next)")
    if report.get("text_staged"):
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_text
        weapon_text.install(report["text_staged"])
        print("text -> data/msg_extra/engus.json (applied by the native package reinstall)")
    RECEIPT.write_text(json.dumps({"installed": datetime.now().isoformat(timespec="seconds"), "backup": str(backup),
                                   "files": files, "report": report}, indent=1) + "\n")
    print(f"installed {len(files)} files; backup {backup}")


SPEC_TARGET = ROOT / "extracted/sekiro/roster_specs/cWeapons.json"


def staged_spec(report):
    return report.get("params_spec")


SRC = None


def main():
    global SRC
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--install", action="store_true")
    ap.add_argument("--rebase", action="store_true")
    ap.add_argument("--stages", default="anims,graph,params,effects,text,icons,model")  # --install needs all of them
    a = ap.parse_args()
    SRC = Sources()
    recipe = json.loads(RECIPE.read_text(encoding="utf-8"))
    weapons = recipe["weapons"]
    receipt = json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {}
    work = ROOT / "extracted/weapons/build" / datetime.now().strftime("%Y%m%d-%H%M%S")
    work.mkdir(parents=True)
    stages = set(a.stages.split(","))
    sections = weapon_sections(weapons)
    report = {"weapons": [{k: v for k, v in w.items() if not k.startswith("_")} for w in weapons]}
    staged = {}
    if "anims" in stages:
        staged.update({"chr/" + k: v for k, v in stage_animations(work, sections, a.rebase, receipt, report).items()})
    if "graph" in stages:
        staged.update({"chr/" + k: v for k, v in stage_graph(work, sections, a.rebase, receipt, report).items()})
        if report.get("mhw_graph"):  # new behavior event / state names must be registered in action/*nameid.txt
            import weapon_mhw
            staged.update(weapon_mhw.action_names(work, sorted(int(k) for k in report["mhw_clips"])))
    if "params" in stages:
        if "anims" not in stages:
            raise SystemExit("the params stage reads the TAE sections staged by the anims stage")
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_params
        weapon_params.stage(work, weapons, SRC, report)
        report["params_spec"] = str(work / "cWeapons.json")
    if "effects" in stages:
        if "params" not in stages:
            raise SystemExit("the effects stage reads the param spec staged by the params stage")
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_effects
        staged.update(weapon_effects.stage(work, weapons, SRC, report))
    if "text" in stages:
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_text
        report["text_staged"] = str(weapon_text.stage(work, weapons, SRC, report))
    if "icons" in stages:
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_icons
        staged.update(weapon_icons.stage(work, weapons, SRC, report))
    if "model" in stages:
        sys.path.insert(0, str(Path(__file__).parent))
        import weapon_models
        staged.update(weapon_models.stage(work, weapons, SRC, report))
    (work / "report.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    print(f"staged {len(staged)} files -> {work}")
    if a.install:
        if stages != {"anims", "graph", "params", "effects", "text", "icons", "model"}:
            raise SystemExit("--install installs a complete build; run all stages")
        install(staged, report)


if __name__ == "__main__":
    main()
