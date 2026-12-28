"""Effect stage of tools/weapons/er_weapons.py: the ER effects a weapon uses, added to Nightreign's resident bank.

Player effects have no character binder (NR has no sfxbnd_c0000); they live in sfx/sfxbnd_commoneffects. Used ids:
the new TAE sections' FFX events, the weapon's trace / resident effects, its bullets' effects and the SpEffect
visuals (SpEffectVfxParam) its rows apply; closed over FXR child references (NrTool fxr-audit). Ids Nightreign already
has (native or already in the installed common bank) are left alone. New FXRs come from ER's common banks (base, dlc01,
dlc02) with their reslist and resources (tpf / flver / anibnd named by the reslist), and are appended with correct
per-type entry ids (tools/fx_bank_ids.py; the bank's earlier misnumbered ER additions are normalized too).
"""
import json
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/eldenring"))
import fx_bank_ids  # noqa: E402
from binder_layout import aligned_bytes  # noqa: E402
from soulstruct.containers import Binder, BinderEntry  # noqa: E402

TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
LIVE = ROOT / "mod/sfx/sfxbnd_commoneffects.ffxbnd.dcx"
ER_BANKS = ["/sfx/sfxbnd_commoneffects.ffxbnd.dcx", "/sfx/sfxbnd_commoneffects_dlc01.ffxbnd.dcx",
            "/sfx/sfxbnd_commoneffects_dlc02.ffxbnd.dcx"]


def leaf(name):
    return PureWindowsPath(name).name.lower()


def num(v):
    m = re.match(r"-?\d+", str(v))
    return int(m[0]) if m else 0


def references(raw, cache, tmp):
    key = hash(raw)
    if key not in cache:
        src, dst = Path(tmp) / "f.fxr", Path(tmp) / "f.json"
        src.write_bytes(raw)
        r = subprocess.run([str(TOOL), "fxr-audit", str(src), str(dst)], capture_output=True, text=True)
        cache[key] = json.loads(dst.read_text())["references"] if r.returncode == 0 and dst.exists() else []
    return cache[key]


def used_ids(work, weapons, src):
    p = src.params
    fx, speffects = set(), set()
    for w in weapons:
        for sec in w["sections"]:
            tae = work / "tae" / f"a{sec}.json"  # absent for skill types without an animation section
            for anim in (json.loads(tae.read_text(encoding="utf-8-sig")) if tae.exists() else []):
                for e in anim["events"]:
                    for k, v in (e.get("params") or {}).items():
                        if ("FFX ID" in k or "SFX ID" in k or k == "Effect ID") and num(v) > 1:
                            fx.add(num(v))
                        if "SpEffect" in k and num(v) > 0:
                            speffects.add(num(v))
        er = w["_er"]
        fx |= {er[k] for k in er if re.match(r"(traceSfxId\d|residentSfxId_\d)$", k) and er[k] > 0}
    spec = json.loads((work / "cWeapons.json").read_text())["rows"]
    for row in spec:
        s = row["set"]
        if row["param"] == "Bullet":
            fx |= {s[k] for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick") if isinstance(s.get(k), int) and s[k] > 0}
        if row["param"] == "SpEffectParam":
            speffects.add(row["id"])
        if row["param"] == "AtkParam_Pc":
            speffects |= {s[k] for k in s if k.startswith("spEffectId") and isinstance(s[k], int) and s[k] > 0}
    vfx = p.table("SpEffectVfxParam").rows
    for sid in speffects:
        if sid not in p.table("SpEffectParam").rows:
            continue
        row = p.fields("SpEffectParam", sid)
        for k, v in row.items():
            if k.startswith("vfxId") and isinstance(v, int) and v > 0 and v in vfx:
                fx |= {x for f, x in p.fields("SpEffectVfxParam", v).items() if "Sfx" in f and isinstance(x, int) and x > 0}
    return fx


def stage(work, weapons, src, report):
    live = Binder.from_path(LIVE if LIVE.exists() else src.get("NR", ER_BANKS[0]))
    moved = fx_bank_ids.normalize(live)
    have = {leaf(e.name) for e in live.entries}
    vanilla = set().union(*[set(v) for v in json.loads((ROOT / "extracted/nightreign/fxr_index.json").read_text())["vanilla"].values()])
    present = vanilla | {fx_bank_ids.fxr_number(n) for n in have if n.endswith(".fxr")}
    pool = {}
    for bank in ER_BANKS:
        for e in Binder.from_path(src.get("ER", bank)).entries:
            pool.setdefault(leaf(e.name), e)
    want = used_ids(work, weapons, src)
    todo, closed, cache = [i for i in want if i not in present], set(), {}
    with tempfile.TemporaryDirectory() as tmp:
        while todo:
            i = todo.pop()
            if i in closed:
                continue
            closed.add(i)
            e = pool.get(f"f{i:09d}.fxr")
            if e is not None:
                todo += [r for r in references(e.get_uncompressed_data(), cache, tmp) if r not in present]
    names, missing = [], []
    for i in sorted(closed):
        if f"f{i:09d}.fxr" not in pool:
            missing.append(i)
            continue
        names += [n for n in (f"f{i:09d}.fxr", f"f{i:09d}.ffxreslist") if n in pool]
        rl = pool.get(f"f{i:09d}.ffxreslist")
        text = rl.get_uncompressed_data().decode("utf-8", errors="ignore") if rl else ""
        for res in re.findall(r"([\w\-]+)\.(tif|tga|dds|flver|flv|anibnd)", text, re.I):
            names += [c for c in (res[0].lower() + ".tpf", res[0].lower() + ".flver", res[0].lower() + ".anibnd") if c in pool]
    flags = live.entries[0].flags
    added = []
    for n in dict.fromkeys(names):
        if n in have:
            continue
        s = pool[n]
        # path in Nightreign's own folder layout (only the leaf name matters for lookups)
        path = str(PureWindowsPath(live.entries[0].path).parent.parent / {"fxr": "effect", "ffxreslist": "effect",
               "tpf": "tex", "flver": "model", "anibnd": "model"}[fx_bank_ids.kind(n)] / PureWindowsPath(s.path).name)
        added.append(BinderEntry(s.get_uncompressed_data(), 0, path, getattr(s, "flags", flags)))
    fx_bank_ids.append(live, added)
    staged = work / "sfxbnd_commoneffects.ffxbnd.dcx"
    staged.write_bytes(aligned_bytes(live))
    check = Binder.from_path(staged)
    if any(not fx_bank_ids.in_range(e) for e in check.entries):
        raise RuntimeError("effect bank still has out-of-range entries")
    report["effects"] = {"used": sorted(want), "er_only_closure": sorted(closed), "missing_in_er": missing,
                         "entries_added": [leaf(e.path) for e in added], "misnumbered_entries_fixed": moved}
    print(f"effects: {len(want)} used, {len(closed)} ER-only (+children), {len(added)} entries added, "
          f"{moved} misnumbered common-bank entries fixed, missing {missing}")
    return {"sfx/sfxbnd_commoneffects.ffxbnd.dcx": staged}
