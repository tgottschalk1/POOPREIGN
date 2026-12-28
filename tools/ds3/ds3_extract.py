"""Extract one DARK SOULS III character (read-only source) into extracted/ds3/src/<chr>/ for build_ds3_enemy.py.

    tools/.venv/Scripts/python.exe tools/ds3/ds3_extract.py c5110 [c5110 goals...] [--goals 511000,511100] [--force]

Per character:
    files/       chrbnd / anibnd / texbnd / behbnd / hks / fdp_<chr>.fev/.fsb copied from the mirror
    textures/    every texture as DDS (NrTool bb-tpf: PC data unchanged) + textures.json
    export/      skeleton.json + clips/<anim id>.json (tools/bloodborne/bb_anim_export.py, hk2014 PC layout, lossless)
    tae.json     every TAE animation and event (Smithbox DS3 template)
    ai/          <goal>_battle.lua + disassembly for each requested goal (aicommon or a map AI binder)
    effects.json effect ids the TAE references (event 96 and the other spawn events)
"""
import argparse
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
import bb_anim_export  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import sekiro_extract  # noqa: E402
import spline_track_fill  # noqa: E402
import ds3_source  # noqa: E402
from ds3_common import MIRROR, PY, ROOT, SRC, nrtool, read_json, write_json  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

EFFECT_EVENTS = {95, 96, 99, 100, 101, 108, 110, 112, 114, 115, 116, 117, 118, 119, 120, 121, 122, 123}


def extract_ai(goals, out):
    """'<goal>_battle.lua' (+ logic) from aicommon or any map AI binder; disassembled with lua50_dis.py."""
    out.mkdir(parents=True, exist_ok=True)
    binders = [MIRROR / "script/aicommon.luabnd.dcx", *sorted((MIRROR / "script").glob("m*.luabnd.dcx"))]
    found = {}
    wanted = {int(g) for g in goals if g and int(g) > 0}
    for path in binders:
        if not wanted - set(found):
            break
        for e in Binder.from_path(path).entries:
            name = re.split(r"[\\/]", e.name)[-1]
            m = re.fullmatch(r"(\d+)_(battle|logic)\.lua", name, re.I)
            if not m or int(m[1]) not in wanted:
                continue
            target = out / name
            target.write_bytes(e.data)
            dis = out / (Path(name).stem + "_dis.txt")
            r = subprocess.run([PY, ROOT / "tools/convert/lua50_dis.py", target, dis], capture_output=True, text=True)
            if m[2].lower() == "battle":
                found[int(m[1])] = {"file": name, "binder": path.name, "disassembly": dis.name if not r.returncode else None,
                                    "error": r.stderr.strip().splitlines()[-1] if r.returncode else None}
    return {str(g): found.get(g, {"status": "NOT_FOUND"}) for g in sorted(wanted)}


def resolve_aliases(dst, tae):
    """DS3 TAE entries without their own HKX:
      'importsHKX True from X'  X's motion with this entry's OWN events (Champion Gundyr 3026 = 3003's swing with
                                other hits): the clip payload is duplicated under this id so nr-anims / nr-tae give it
                                its own native animation and events (manifest row 'hkx_from': X)
      'import-other from X'     a plain alias (events and motion of X): export/aliases.json {id: X} for the AI tables
    """
    manifest_path = dst / "export/clips/manifest.json"
    manifest = read_json(manifest_path)
    ok = {c["anim_id"]: c for c in manifest["clips"] if c["status"] == "ok"}
    aliases, duplicated = {}, []
    for a in tae:
        if a["id"] in ok:
            continue
        m = re.search(r"from (-?\d+)", a.get("header", ""))
        source = int(m[1]) if m else -1
        if source not in ok:
            continue
        if "importsHKX True" in a["header"] and a["events"]:
            clips = dst / "export/clips"
            payload = read_json(clips / f"{source}.json")
            name = f"a{a['id'] // 1000000:03d}_{a['id'] % 1000000:06d}"
            payload.update(anim_id=a["id"], nr_name=name, source_entry=f"{name}.hkx (motion of {ok[source]['source_entry']})")
            write_json(clips / f"{a['id']}.json", payload, indent=None)
            manifest["clips"].append({**ok[source], "anim_id": a["id"], "nr_name": name, "hkx_from": source,
                                      "source_entry": f"{name}.hkx"})
            duplicated.append(a["id"])
        else:
            aliases[str(a["id"])] = source
    if duplicated:
        manifest["clips"].sort(key=lambda r: r["anim_id"])
        write_json(manifest_path, manifest)
    write_json(dst / "export/aliases.json", aliases)
    return {"duplicated_motion": duplicated, "aliases": aliases}


def bone_budget(dst, chr_id, budget=255):
    """Rigs over 256 bones: skinned bones (closed under ancestors) first, so every vertex bone index fits the 8-bit
    stream. Nightreign's 16-bit UShort4 index path rendered Gundyr's armour (bones 264-273) as huge spikes in game
    (2026-10-26). The Sekiro importer's reviewed reorder (sekiro_extract.apply_bone_budget: clip bindings remapped,
    least influential skinned leaves folded only if the closure still exceeds the budget -> export/bone_reassign.json)."""
    if len(read_json(dst / "export/skeleton.json")["bones"]) <= budget + 1 and not (dst / "export/bone_budget.json").exists():
        return None
    model = dst / "model"
    model.mkdir(exist_ok=True)
    if not (model / f"{chr_id}.chrbnd.dcx").exists():
        shutil.copyfile(dst / "files" / f"{chr_id}.chrbnd.dcx", model / f"{chr_id}.chrbnd.dcx")
    marker = dst / "export/bone_budget.json"
    fresh = not marker.exists()
    result = sekiro_extract.apply_bone_budget(dst, chr_id, budget)
    if fresh:  # native clips were encoded against the old bindings
        for native in dst.glob("nr_animations*"):
            shutil.rmtree(native)
    return {k: v for k, v in result.items() if k != "reassigned"} | {"folded": len(result.get("reassigned", {}))}


HELPER_BONE = re.compile(r"Soul|Target|Attach|Weapon|Throw|Dmy|Dummy|^Root$|^Master$|^Model$|^XXX", re.I)


def physics_bones(dst, chr_id):
    """Skinned bones no clip animates are physics-driven in DS3 (Gundyr's 'XXX_' shoulder / waist plates hang off a root
    'XXX_cloth' node and are placed by ragdoll constraints each frame). Without that physics they float at their rest
    position while the body moves (owner test 2026-10-26). Their vertices are re-bound to the body bone they attach to:
    the bone the same vertices are co-weighted with (waist plates -> Pelvis), else the nearest main-skeleton bone at bind
    (shoulder pads -> upper arm). Written into export/bone_reassign.json (ModelRig folds the weights)."""
    import numpy as np
    from collections import Counter, defaultdict
    import render_pose
    skeleton_json = read_json(dst / "export/skeleton.json")
    skeleton = skeleton_json["bones"]
    names = [b["name"] for b in skeleton]
    # A bone is loose when it stays put in model space while the body moves: every clip now carries reference-pose
    # tracks for untracked bones (reference_tracks), so 'has no track' no longer finds them (the 2026-10-26 armour
    # fix found nothing and Gundyr's plates still floated). Sampled over up to 24 clips with real body motion.
    rows = [r for r in read_json(dst / "export/clips/manifest.json")["clips"] if r["status"] == "ok"]
    moving, sampled = set(), 0
    for row in rows:
        clip = read_json(dst / "export/clips" / f"{row['anim_id']}.json")
        frames = clip["spline"]["numFrames"]
        if frames < 3:
            continue
        # positions relative to the skeleton root: root-motion yaw turns everything, including the stuck plates
        poses = [{n: (np.linalg.inv(q[names[0]]) @ m)[:3, 3] for n, m in q.items()}
                 for q in (render_pose.pose(skeleton_json, clip, f) for f in (0, frames // 2, frames - 1))]
        pelvis = next((n for n in ("Pelvis", "pelvis", "Spine") if n in poses[0]), None)
        if pelvis and max(float(np.linalg.norm(q[pelvis] - poses[0][pelvis])) for q in poses) < 0.1:
            continue
        for n in names:
            if max(float(np.linalg.norm(q[n] - poses[0][n])) for q in poses) > 0.01:
                moving.add(n)
        sampled += 1
        if sampled >= 24:
            break
    tracked = {names.index(n) for n in moving}
    dump = dst / "mesh_dump.json"
    if not dump.exists():
        nrtool("flver-mesh-dump", dst / "files" / f"{chr_id}.chrbnd.dcx", dump)
    mesh = read_json(dump)
    nodes = mesh["nodes"]
    bind = {n: np.array(b).reshape(4, 4)[3, :3] for n, b in zip(nodes, mesh["bind"])}
    skinned, co = Counter(), defaultdict(Counter)
    for bones, weights in zip(mesh["bones"], mesh["weights"]):
        used = [(nodes[i], w) for i, w in zip(bones, weights) if w > 0]
        for n, _ in used:
            skinned[n] += 1
            for o, w in used:
                if o != n and not HELPER_BONE.search(o):
                    co[n][o] += w
    loose = [n for n in skinned if n in names and names.index(n) not in tracked]
    body = [n for n in names if names.index(n) in tracked and not HELPER_BONE.search(n) and n in bind]
    if not loose or not body:
        return {}
    path = dst / "export/bone_reassign.json"
    reassign = read_json(path) if path.exists() else {}
    chosen = {}
    for n in loose:
        if n in reassign:
            continue
        target = co[n].most_common(1)[0][0] if co[n] else min(body, key=lambda o: float(np.linalg.norm(bind[o] - bind[n])))
        reassign[n] = chosen[n] = target
    if chosen:
        write_json(path, reassign)
    return chosen


def reference_tracks(dst):
    """Constant reference-pose tracks for every skeleton bone a clip leaves unanimated (tools/convert/spline_track_fill.py):
    Nightreign collapses untracked skinned bones (Gundyr's physics-driven 'XXX_' armour plates stretched across the
    screen in game, 2026-10-26). Idempotent; native clips are re-encoded when a clip changed."""
    bones = read_json(dst / "export/skeleton.json")["bones"]
    manifest_path = dst / "export/clips/manifest.json"
    manifest = read_json(manifest_path)
    changed, total = 0, 0
    for row in manifest["clips"]:
        if row["status"] != "ok":
            continue
        path = dst / "export/clips" / f"{row['anim_id']}.json"
        payload = read_json(path)
        added = spline_track_fill.fill_reference(payload, bones)
        if added:
            write_json(path, payload, indent=None)
            row["reference_tracks_added"] = row.get("reference_tracks_added", 0) + added
            changed += 1
            total += added
    if changed:
        write_json(manifest_path, manifest)
        for native in dst.glob("nr_animations*"):
            shutil.rmtree(native)
    return {"clips_changed": changed, "tracks_added": total}


def extract(chr_id, goals=(), force=False):
    dst = SRC / chr_id
    if force and dst.exists():
        shutil.rmtree(dst)
    files = dst / "files"
    files.mkdir(parents=True, exist_ok=True)
    report = {"chr": chr_id, "files": {}}
    for path in ds3_source.character(chr_id):
        target = files / path.name
        if not target.exists():
            shutil.copyfile(path, target)
        report["files"][path.name] = path.stat().st_size
    if f"{chr_id}.chrbnd.dcx" not in report["files"]:
        raise FileNotFoundError(f"{chr_id}: no chrbnd in DARK SOULS III")
    if not (dst / "textures/textures.json").exists():
        sources = [files / n for n in (f"{chr_id}.texbnd.dcx", f"{chr_id}.chrbnd.dcx") if (files / n).exists()]
        nrtool("bb-tpf", dst / "textures", *sources, log=dst / "bb-tpf.log")
    rows = read_json(dst / "textures/textures.json")
    report["textures"] = {"count": len(rows), "platforms": dict(Counter(r["platform"] for r in rows))}
    if not (dst / "export/clips/manifest.json").exists():
        bb_anim_export.export(files / f"{chr_id}.anibnd.dcx", dst / "export", layouts=("pc", "ps4"))
    manifest = read_json(dst / "export/clips/manifest.json")
    report["animations"] = {"clips": len(manifest["clips"]), "ok": sum(c["status"] == "ok" for c in manifest["clips"]),
                            "failed": [c["anim_id"] for c in manifest["clips"] if c["status"] != "ok"]}
    if not (dst / "tae.json").exists():
        nrtool("tae-dump", files / f"{chr_id}.anibnd.dcx", "DS3", "--json", dst / "tae.json", log=dst / "tae-dump.log")
    tae = read_json(dst / "tae.json")
    report["aliases"] = resolve_aliases(dst, tae)
    report["bone_budget"] = bone_budget(dst, chr_id)
    report["physics_bones"] = physics_bones(dst, chr_id)
    report["reference_tracks"] = reference_tracks(dst)
    report["tae"] = {"animations": len(tae), "events": sum(len(a["events"]) for a in tae),
                     "types": dict(sorted(Counter(e["type"] for a in tae for e in a["events"]).items()))}
    effects = Counter()
    for a in tae:
        for e in a["events"]:
            if e["type"] in EFFECT_EVENTS:
                v = str(e["params"].get("FFX ID", "")).split("(")[0].strip()
                if v.lstrip("-").isdigit() and int(v) > 0:
                    effects[(e["type"], int(v))] += 1
    write_json(dst / "effects.json", {"tae_effects": [{"type": t, "id": i, "uses": n} for (t, i), n in sorted(effects.items())]})
    report["effects"] = len(effects)
    if goals:
        report["ai"] = extract_ai(goals, dst / "ai")
    write_json(dst / "extract_report.json", report)
    print(f"{chr_id}: {report['animations']['ok']}/{report['animations']['clips']} clips, {report['textures']['count']} textures, "
          f"{len(tae)} TAE animations, {len(effects)} effect refs, AI {report.get('ai', {})}", flush=True)
    return dst


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("chr")
    p.add_argument("--goals", default="")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    extract(a.chr, [g for g in a.goals.split(",") if g], a.force)


if __name__ == "__main__":
    main()
