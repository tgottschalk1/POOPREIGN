"""Give ER boss models the effects they use in their own character effect binder (sfx/sfxbnd_<model>.ffxbnd.dcx).

Owner test 2026-10-22: no / missing effects on Beast Clergyman / Maliketh (projectiles invisible), Radagon, Rennala,
Fortissax lightning, Fire Giant waves - exactly the models that have no character effect binder of their own: ELDEN
RING keeps their effects in its common banks. Those effects are installed in the common-effects override (me3 serves
it; payloads byte-identical to ER), yet none of the ER-only ones reaches the screen, while every boss whose effects sit
in its own binder renders them (Malenia: 23 own + 5 Nightreign ids, none from the common bank). So the effects a model
uses go into its own binder, which Nightreign demonstrably loads with the character.

Used effects = TAE FFX events + the visuals of SpEffects its TAE applies (SpEffectParam vfxId -> SpEffectVfxParam
*SfxId) + its bullets' sfxId_Bullet / Hit / Flick (BehaviorParam refType 1 -> Bullet, HitBulletID / interval chains),
closed over FXR child references (fxr-audit). Only ELDEN RING-only ids are copied (a Nightreign id keeps Nightreign's
effect); payloads, reslists and resources (TPF / FLVER / anibnd by the reslist names) come from the installed common
binders. An existing own binder keeps its entries and gains the missing ones.

    tools/.venv/Scripts/python.exe tools/eldenring/build_effect_banks.py [--install] [model ...]
"""
import argparse
from datetime import datetime
import glob
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import subprocess
import tempfile

from install_bosslab import closed
from soulstruct.containers import Binder, BinderEntry

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
OUT = ROOT / "extracted/eldenring/integration"
COMMON = [ROOT / "mod/sfx/sfxbnd_commoneffects.ffxbnd.dcx", ROOT / "mod/sfx/sfxbnd_commoneffects_dlc01.ffxbnd.dcx"]
TEMPLATE = ROOT / "mod/sfx/sfxbnd_c8730.ffxbnd.dcx"
FFX_EVENTS = (95, 96, 99, 100, 104, 108, 110, 112)


def leaf(name):
    return PureWindowsPath(name).name.lower()


def fxr_id(name):
    m = re.match(r"f0*(\d+)\.(fxr|ffxreslist)$", leaf(name))
    return int(m[1]) if m else None


def number(v):
    m = re.match(r"-?\d+", str(v))
    return int(m[0]) if m else None


def params(*names):
    env = {**os.environ, "NR_REGULATION": str(ROOT / "mod/regulation.bin"), "MSYS_NO_PATHCONV": "1"}
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for n in names:
            p = Path(tmp) / f"{n}.json"
            subprocess.run([str(TOOL), "param-json", n, str(p)], cwd=ROOT, env=env, check=True, capture_output=True)
            out[n] = {r["id"]: r["fields"] for r in json.loads(p.read_text(encoding="utf-8"))["rows"]}
    return out


def references(raw, cache, tmp):
    key = hash(raw)
    if key not in cache:
        src, dst = Path(tmp) / "f.fxr", Path(tmp) / "f.json"
        src.write_bytes(raw)
        r = subprocess.run([str(TOOL), "fxr-audit", str(src), str(dst)], capture_output=True, text=True,
                           env={**os.environ, "MSYS_NO_PATHCONV": "1"})
        cache[key] = json.loads(dst.read_text())["references"] if r.returncode == 0 and dst.exists() else []
    return cache[key]


def wanted_ids(boss, p):
    src = boss["source_actor"]["model"]
    tae = ROOT / f"extracted/eldenring/source/tae/{src}.json"
    fx, speffects = set(), set()
    for an in json.loads(tae.read_text(encoding="utf-8-sig")) if tae.exists() else []:
        for e in an["events"]:
            prm = e.get("params") or {}
            if e["type"] in FFX_EVENTS and (v := number(prm.get("FFX ID", 0))) and v > 1:
                fx.add(v)
            if e["type"] in (66, 67) and (v := number(prm.get("SpEffect ID", 0))) and v > 0:
                speffects.add(v)
    for s in speffects:
        row = p["SpEffectParam"].get(s) or {}
        for k, vid in row.items():
            if k.startswith("vfxId") and isinstance(vid, int) and vid > 0:
                for f, v in (p["SpEffectVfxParam"].get(vid) or {}).items():
                    if "Sfx" in f and isinstance(v, int) and v > 0:
                        fx.add(v)
    npc = p["NpcParam"].get(boss["spawn"]["npc_param"]) or {}
    var = npc.get("behaviorVariationId", 0)
    bullets = [r["refId"] for bid, r in p["BehaviorParam"].items() if bid // 1000 == 200000 + var and r.get("refType") == 1]
    seen = set()
    while bullets:
        b = bullets.pop()
        if b in seen or b <= 0 or b not in p["Bullet"]:
            continue
        seen.add(b)
        row = p["Bullet"][b]
        fx |= {row[k] for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick") if isinstance(row.get(k), int) and row[k] > 0}
        bullets += [row.get("HitBulletID", -1), row.get("intervalCreateBulletId", -1)]
    return fx


def main(install, only):
    if install:
        closed()
    vanilla = set().union(*[set(v) for v in json.loads((ROOT / "extracted/nightreign/fxr_index.json").read_text())["vanilla"].values()])
    pool = {}  # leaf name -> entry: installed common binders, then ER's DLC02 common bank (never installed: Midra and
    # other DLC effects only exist there), then the installed ER character binders (Hoarah Loux uses Godfrey's)
    sources = COMMON + [ROOT / "extracted/eldenring/source/files/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx"]
    sources += sorted(Path(x) for x in glob.glob(str(ROOT / "mod/sfx/sfxbnd_c8[7-9]*.ffxbnd.dcx")))
    for c in sources:
        if not c.exists():
            continue
        for e in Binder.from_path(c).entries:
            pool.setdefault(leaf(e.name), e)
    p = params("SpEffectParam", "SpEffectVfxParam", "NpcParam", "BehaviorParam", "Bullet")
    models = {}
    for path in sorted(glob.glob(str(ROOT / "bosses/EldenRing/*/boss.json"))):
        b = json.load(open(path, encoding="utf-8"))
        if b.get("status") == "SHELVED" or (only and b["spawn"]["model"] not in only):
            continue
        models.setdefault(b["spawn"]["model"], []).append(b)
    work = OUT / ("effect-banks-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    work.mkdir(parents=True)
    report, cache = {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for model, bosses in sorted(models.items()):
            want = set().union(*(wanted_ids(b, p) for b in bosses))
            target = ROOT / f"mod/sfx/sfxbnd_{model}.ffxbnd.dcx"
            bnd = Binder.from_path(target if target.exists() else TEMPLATE)
            if not target.exists():
                bnd.entries.clear()
            have = {leaf(e.name) for e in bnd.entries}
            todo, added = [i for i in want if i not in vanilla], []
            closed_ids = set()
            while todo:  # ER-only ids, closed over child references
                i = todo.pop()
                if i in closed_ids:
                    continue
                closed_ids.add(i)
                e = pool.get(f"f{i:09d}.fxr")
                if e is None:
                    continue
                todo += [r for r in references(e.get_uncompressed_data(), cache, tmp) if r not in vanilla]
            names = []
            # only effects the binder lacks, with their own resources: a working own binder (Malenia) is left as it is
            for i in sorted(x for x in closed_ids if f"f{x:09d}.fxr" not in have):
                for ext in (".fxr", ".ffxreslist"):
                    n = f"f{i:09d}{ext}"
                    if n in pool:
                        names.append(n)
                rl = pool.get(f"f{i:09d}.ffxreslist")
                text = rl.get_uncompressed_data().decode("utf-8", errors="ignore") if rl else ""
                for res in re.findall(r"([\w\-]+)\.(tif|tga|dds|flver|flv|anibnd)", text, re.I):
                    for cand in (res[0].lower() + ".tpf", res[0].lower() + ".flver", res[0].lower() + ".anibnd"):
                        if cand in pool:
                            names.append(cand)
            next_id = max([e.entry_id for e in bnd.entries], default=-1) + 1
            template_flags = Binder.from_path(TEMPLATE).entries[0].flags
            for n in dict.fromkeys(names):
                if n in have:
                    continue
                src = pool[n]
                bnd.entries.append(BinderEntry(src.get_uncompressed_data(), next_id, n, getattr(src, "flags", template_flags)))
                next_id += 1
                added.append(n)
            fx_added = sum(1 for n in added if n.endswith(".fxr"))
            report[model] = {"bosses": [b["id"] for b in bosses], "used": len(want), "er_only": len([i for i in want if i not in vanilla]),
                             "fxr_added": fx_added, "entries_added": len(added), "existing_binder": target.exists()}
            print(f"{model} {','.join(b['id'] for b in bosses)[:40]:40s} used {len(want):3d} ER-only {report[model]['er_only']:3d} "
                  f"+{fx_added} fxr / +{len(added)} entries {'(extends own binder)' if target.exists() else '(new binder)'}", flush=True)
            if added:
                staged = work / target.name
                bnd.write(staged)
                if install:
                    closed()
                    if target.exists():
                        shutil.copy2(target, work / ("previous_" + target.name))
                    shutil.copy2(staged, target)
    (work / "report.json").write_text(json.dumps(report, indent=1))
    (ROOT / "extracted/eldenring/full_repair").mkdir(parents=True, exist_ok=True)
    (ROOT / "extracted/eldenring/full_repair/effect_banks.json").write_text(json.dumps({"work": str(work), "installed": install, "models": report}, indent=1))
    print(("installed" if install else "staged"), work)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", action="store_true")
    ap.add_argument("models", nargs="*")
    a = ap.parse_args()
    main(a.install, set(a.models))
