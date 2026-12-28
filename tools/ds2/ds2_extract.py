"""Extract one DARK SOULS II (SotFS) character (read-only source) into extracted/ds2/src/<chr>/, in the layout the DS3
build stages read (tools/ds3/ds3_extract.py), so model / hitbox / animation packing can be shared.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_extract.py c3180 [c3096 ...] [--force]

Per character:
    files/        cNNNN.bnd (+ cNNNN.flver taken out of it), .texbnd, .anibnd.dcx, cNNNN00_pl/_sfx/_snd.tae, frpg2 sound
                  bank, the character's AI EzState scripts (/ezstate/aiNNNNNN.esd)
    textures/     every texture as DDS + textures.json (NrTool bb-tpf)
    flver_bind.json  FLVER local bind transforms (NrTool flver-bind)
    export/       skeleton.json + clips/<TAE id>.json + clips/manifest.json (hkaSplineCompressedAnimation payloads,
                  tools/ror2/hk_spline_encode.py), decoded from the morpheme clips by tools/ds2/nsa.py
    tae.json      every TAE animation of _pl / _sfx / _snd merged by id (Smithbox SOTFS template), events tagged by file

Skeleton = the morpheme rig without its world-space root (bone 0), bind pose from the FLVER (the rig names match the
FLVER nodes). Clips: morpheme channels converted to FLVER space (nsa.to_flver_*); the 'Character' channel is the
trajectory: it becomes root motion (x, y, z, yaw from the clip's first frame) and its children are re-expressed under
an identity 'Character' so the body pose is unchanged (DS2 walk / jog hold the body in place against it; attacks
carry no trajectory at all - their travel is engine data, EnemyAttackMoveParam).
"""
import argparse
from collections import Counter
import math
from pathlib import Path
import re
import shutil
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ror2"))
import ds2_attacks  # noqa: E402
import nsa  # noqa: E402
from ds2_model_helpers import include_weighted_helpers  # noqa: E402
from ds2_common import ROOT, SRC, fetch, listing, nrtool, read_json, write_json  # noqa: E402
from hk_spline_encode import encode_clip  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

TAE_PARTS = ("pl", "sfx", "snd")


def source_files(chr_id, anim_id=None, sound_chr=None):
    """Archive files of one character (whatever exists). anim_id (EnemyParam.animId) picks the animation character and
    its TAE set: Charred Loyce Knight c6890 animates on c6880's binder with TAE c688010_*, and a rig can carry several
    TAE sets (c688000 ... c688040)."""
    n = chr_id[1:]
    anim_chr = f"c{str(anim_id)[:4]}" if anim_id else chr_id
    tae_set = rf"c{anim_id}" if anim_id else rf"{chr_id}\d\d"
    pattern = (rf"^/model/chr/{chr_id}\.(bnd|texbnd)$|^/morpheme4/chr/{anim_chr}\.anibnd\.dcx$"
               rf"|^/timeact/chr/{tae_set}_({'|'.join(TAE_PARTS)})\.tae$|^/sound/frpg2_({chr_id}|{anim_chr}|{sound_chr or chr_id})\.bnd$|^/ezstate/ai({n}|{anim_chr[1:]})\d\d\.esd$")
    return [fetch(v) for v in listing(pattern)], anim_chr


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def quat_rotate(q, v):
    x, y, z, w = q
    u = np.array([x, y, z])
    v = np.array(v, dtype=float)
    return tuple(v + 2 * np.cross(u, np.cross(u, v) + w * v))


def yaw(q):
    """Rotation about +Y (up) of a quaternion, radians."""
    x, y, z, w = q
    return math.atan2(2 * (w * y + x * z), 1 - 2 * (x * x + y * y))


def skeleton(rig, bind, first_clip):
    """skeleton.json bones: rig bones 1.. with FLVER local bind (falls back to the first clip's frame 0)."""
    bones = []
    for i, (name, parent) in enumerate(rig[1:], start=1):
        b = bind.get(name)
        if b is not None:
            t, r, s = b["t"], b["r"], b["s"]
        else:
            t = nsa.to_flver_pos(first_clip["pos"][0][i - 1])
            r = nsa.to_flver_quat(first_clip["quat"][0][i - 1])
            s = (1.0, 1.0, 1.0)
        bones.append({"name": name, "parent": parent - 1, "lock_translation": False,
                      "t": [*map(float, t), 1.0], "r": [*map(float, r)], "s": [*map(float, s), 1.0]})
    return {"name": rig[1][0], "bones": bones, "source": "morpheme rig (cNNNN.nmb) + FLVER bind", "flver_bind_missing":
            [n for n, _ in rig[1:] if n not in bind]}


def clip_frames(clip, rig):
    """Local transforms per frame in FLVER space with the trajectory moved into root motion."""
    children = [i - 1 for i, (_, p) in enumerate(rig) if p == 1]  # tracks parented to 'Character' (track 0)
    frames, samples = [], []
    c0 = None
    for f in range(clip["frames"]):
        row = [[nsa.to_flver_pos(clip["pos"][f][c]), nsa.to_flver_quat(clip["quat"][f][c]), (1.0, 1.0, 1.0)]
               for c in range(len(rig) - 1)]
        ct, cq = row[0][0], row[0][1]
        if c0 is None:
            c0 = (ct, yaw(cq))
        for k in children:  # child of the trajectory: C * child
            t, q = row[k][0], row[k][1]
            rt = quat_rotate(cq, t)
            row[k] = [tuple(ct[j] + rt[j] for j in range(3)), quat_mul(cq, q), row[k][2]]
        row[0] = [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0), (1.0, 1.0, 1.0)]
        frames.append([tuple(map(tuple, x)) for x in row])
        samples.append((ct[0] - c0[0][0], ct[1] - c0[0][1], ct[2] - c0[0][2], yaw(cq) - c0[1]))
    moving = any(abs(v) > 1e-4 for s in samples for v in s)
    return frames, (samples if moving else None)


def tae_merge(files, chr_id, out):
    """tae.json: [{id, header, events (each tagged 'part')}], merged over the _pl / _sfx / _snd files."""
    merged = {}
    for part in TAE_PARTS:
        tae = next(iter(sorted(files.glob(f"c*_{part}.tae"))), None)
        if not tae:
            continue
        dump = out.parent / f"tae_{part}.json"
        nrtool("tae-dump", tae.resolve(), "SOTFS", "--json", dump.resolve(), log=out.parent / f"tae_{part}.log", cwd=ROOT / "tools/smithbox")
        for a in read_json(dump):
            row = merged.setdefault(a["id"], {"id": a["id"], "header": a["header"], "events": []})
            row["events"] += [{**e, "part": part} for e in a["events"]]
    write_json(out, sorted(merged.values(), key=lambda a: a["id"]))
    return merged


def hide_bones(frames, rig, name, rules):
    """Roster 'bone_hide' [{bones, clips, except}]: bones scaled to 0 in the clips whose source name matches 'clips' and
    not 'except'. DS2 swaps body / weapon parts at run time (the Last Giant tears off his left arm and swings it:
    phase-1 clips hide the club arm, weapon-set-2 clips hide the attached arm); Nightreign has no run-time part swap, so
    the clips carry it (as DS3 does for its weapon variants)."""
    names = [b for b, _ in rig[1:]]
    for rule in rules or []:
        if not re.search(rule["clips"], name) or (rule.get("except") and re.search(rule["except"], name)):
            continue
        for bone in rule["bones"]:
            if bone not in names:
                raise KeyError(f"bone_hide: {bone} is not an animated bone")
            k = names.index(bone)
            for row in frames:
                row[k] = (row[k][0], row[k][1], (0.0, 0.0, 0.0))
    return frames


def extract(chr_id, force=False, anim_id=None, sound_chr=None, bone_hide=None, weapon_locomotion_copies=None):
    dst = SRC / chr_id
    if force and dst.exists():
        shutil.rmtree(dst)
    files = dst / "files"
    files.mkdir(parents=True, exist_ok=True)
    report = {"chr": chr_id, "files": {}}
    paths, anim_chr = source_files(chr_id, anim_id, sound_chr)
    report["anim_chr"], report["anim_id"] = anim_chr, anim_id
    for path in paths:
        target = files / path.name
        if not target.exists():
            shutil.copyfile(path, target)
        report["files"][path.name] = path.stat().st_size
    if f"{chr_id}.bnd" not in report["files"] or f"{anim_chr}.anibnd.dcx" not in report["files"]:
        raise FileNotFoundError(f"{chr_id}: no model or morpheme binder in DARK SOULS II")
    model = Binder.from_path(files / f"{chr_id}.bnd")
    flv = next(e for e in model.entries if e.name.lower().endswith(".flv"))
    (files / f"{chr_id}.flver").write_bytes(flv.data)
    if not (dst / "flver_bind.json").exists():
        nrtool("flver-bind", files / f"{chr_id}.flver", dst / "flver_bind.json", log=dst / "flver-bind.log")
    bind = read_json(dst / "flver_bind.json")
    if not (dst / "mesh_dump.json").exists():  # dummies (+ directions) for the hitbox translation, skin for checks
        nrtool("flver-mesh-dump", files / f"{chr_id}.flver", dst / "mesh_dump.json", log=dst / "mesh-dump.log")
    if not (dst / "textures/textures.json").exists():
        nrtool("bb-tpf", dst / "textures", files / f"{chr_id}.texbnd", files / f"{chr_id}.bnd", log=dst / "bb-tpf.log")
    rows = read_json(dst / "textures/textures.json")
    report["textures"] = {"count": len(rows), "platforms": dict(Counter(r["platform"] for r in rows))}

    anibnd = Binder.from_path(files / f"{anim_chr}.anibnd.dcx")
    nmb = next(e for e in anibnd.entries if e.name.lower().endswith(".nmb"))
    rig = nsa.rig(nmb.data)
    clips_dir = dst / "export/clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    manifest, first = [], None
    for entry in sorted(anibnd.entries, key=lambda e: e.name):
        name = entry.name.rsplit("\\", 1)[-1]
        if not name.lower().endswith(".nsa"):
            continue
        parts = name.split("_")
        try:
            anim_id = int(parts[0][1:]) * 1000000 + int(parts[1]) * 10000 + int(parts[2])
        except (ValueError, IndexError):
            manifest.append({"source_entry": name, "status": "unnamed"})
            continue
        row = {"source_entry": name, "anim_id": anim_id, "nr_name": f"a{anim_id // 1000000:03d}_{anim_id % 1000000:06d}"}
        try:
            clip = nsa.decode(entry.data)
            if nsa.header(entry.data)["channels"] != len(rig) - 1:
                raise ValueError(f"{nsa.header(entry.data)['channels']} channels for a {len(rig) - 1}-bone rig")
            first = first or clip
            source_frames, motion = clip_frames(clip, rig)
            frames = hide_bones([list(r) for r in source_frames], rig, name, bone_hide)
            if motion is None:  # travel kept only in the trajectory block (most DS2 characters' walk / jog / side walk)
                traj = nsa.trajectory(entry.data)
                if traj and any(abs(v) > 1e-3 for p in traj for v in p):
                    p0 = nsa.to_flver_pos(traj[0])
                    pts = [nsa.to_flver_pos(p) for p in traj]
                    motion = [(p[0] - p0[0], p[1] - p0[1], p[2] - p0[2], 0.0) for p in pts]
                    if len(motion) != len(frames):  # resample onto the clip frames
                        motion = [motion[min(len(motion) - 1, round(i * (len(motion) - 1) / max(1, len(frames) - 1)))] for i in range(len(frames))]
                    row["trajectory_root_motion"] = True
            # DS2 attack dash: the BladeDash clip of a motion group is moved by the engine at the attack move's dash
            # speed (EnemyAttackMoveParam); baked as forward root motion so Nightreign's character controller moves it
            if "_BladeDa" in name and motion is None:  # names are cut: a65_10_1011_Attack_10_BladeDa_...
                d = ds2_attacks.dash(chr_id, anim_id // 10000 % 100)
                if d:
                    step = d[0] / clip["rate"]
                    # EnemyAttackMoveParam.fAttackTimeOut is how long the engine drives the dash; past it the clip
                    # plays on in place. Baking the speed across the whole clip over-travelled badly on long dash
                    # clips (Sir Alonne's 3.0 s 65171011 at ~8 m/s = ~24 m of baked travel).
                    limit = d[1] * clip["rate"] if d[1] and d[1] > 0 else clip["frames"]
                    motion = [(0.0, 0.0, -step * min(f, limit), 0.0) for f in range(clip["frames"])]
                    row["dash_speed"] = d[0]
                    row["dash_timeout_s"] = d[1]
                    row["dash_distance_m"] = round(step * min(clip["frames"] - 1, limit), 2)
            encoded = encode_clip(frames, fps=round(clip["rate"]), anim_id=anim_id, skeleton=chr_id, root_motion=motion,
                                  nr_name=row["nr_name"])
            encoded["source_entry"] = name
            write_json(clips_dir / f"{anim_id}.json", encoded, indent=None)
            row.update(status="ok", frames=clip["frames"], duration=clip["duration"], root_motion=int(motion is not None))
            for weapon, copies in (weapon_locomotion_copies or {}).items():
                for target, original in copies.items():
                    if original != anim_id:
                        continue
                    target = int(target)
                    copied_name = re.sub(r"Wep\d\d", f"Wep{int(weapon):02d}", name)
                    copied_frames = hide_bones([list(r) for r in source_frames], rig, copied_name, bone_hide)
                    copied = encode_clip(copied_frames, fps=round(clip["rate"]), anim_id=target, skeleton=chr_id, root_motion=motion,
                                         nr_name=f"a{target // 1000000:03d}_{target % 1000000:06d}")
                    copied["source_entry"] = copied_name
                    write_json(clips_dir / f"{target}.json", copied, indent=None)
                    manifest.append({**row, "anim_id": target, "nr_name": copied["nr_name"], "source_entry": copied_name,
                                     "weapon_pose_copy": original})
        except Exception as error:  # reported, never skipped silently
            row.update(status="failed", error=str(error)[:300])
        manifest.append(row)
    write_json(clips_dir / "manifest.json", {"source": f"{chr_id}.anibnd.dcx (morpheme 4 NSA)", "clips": manifest})
    exported_skeleton, helpers = include_weighted_helpers(skeleton(rig, bind, first), bind, read_json(dst / "mesh_dump.json"))
    write_json(dst / "export/skeleton.json", exported_skeleton)
    report["weighted_helpers"] = helpers
    report["animations"] = {"clips": len(manifest), "ok": sum(c["status"] == "ok" for c in manifest),
                            "failed": [(c.get("anim_id"), c.get("error")) for c in manifest if c["status"] != "ok"],
                            "rig_bones": len(rig) - 1}
    tae = tae_merge(files, chr_id, dst / "tae.json")
    import copy
    for copies in (weapon_locomotion_copies or {}).values():
        for target, original in copies.items():
            if original in tae:
                tae[int(target)] = {**copy.deepcopy(tae[original]), "id": int(target)}
    write_json(dst / "tae.json", sorted(tae.values(), key=lambda a: a["id"]))
    report["tae"] = {"animations": len(tae), "events": sum(len(a["events"]) for a in tae.values()),
                     "types": dict(sorted(Counter(e["type"] for a in tae.values() for e in a["events"]).items()))}
    write_json(dst / "extract_report.json", report)
    print(f"{chr_id}: {report['animations']['ok']}/{report['animations']['clips']} clips ({len(rig) - 1} bones), "
          f"{report['textures']['count']} textures, {len(tae)} TAE animations", flush=True)
    return dst


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("chr", nargs="+")
    p.add_argument("--force", action="store_true")
    a = p.parse_args()
    for chr_id in a.chr:
        extract(chr_id, a.force)


if __name__ == "__main__":
    main()
