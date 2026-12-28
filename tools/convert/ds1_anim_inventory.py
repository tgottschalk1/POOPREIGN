"""Read-only inventory of a DARK SOULS REMASTERED character's Havok animations (hk2015) -> JSON + table.

    python ds1_anim_inventory.py <dsr cXXXX.anibnd.dcx> <out.json>

Per animation: id, compression, duration, frames, frame rate, tracks, root motion (extracted motion: total
translation / yaw), whether the pose loops (first vs last frame) - the raw facts the converter and the docs need.
"""
import json
import math
import re
import sys

import numpy as np
from soulstruct.containers import Binder
from soulstruct.havok.fromsoft.darksouls1r import AnimationHKX


def main(anibnd_path, out):
    b = Binder.from_path(anibnd_path)
    rows = []
    for e in b.entries:
        m = re.fullmatch(r"a(\d\d)_(\d{4})\.hkx", e.name.split("\\")[-1].lower())
        if not m:
            continue
        anim_id = int(m.group(1)) * 10000 + int(m.group(2))  # DS1 aXX_YYYY -> XX * 10000 + YYYY
        row = {"entry": e.name.split("\\")[-1], "entry_id": e.entry_id, "anim_id": anim_id}
        try:
            hkx = AnimationHKX.from_bytes(e.data)
            c = hkx.animation_container
            a = c.hkx_animation
            row["type"] = type(a).__name__
            row["duration"] = float(a.duration)
            row["tracks"] = int(a.numberOfTransformTracks)
            row["float_tracks"] = int(a.numberOfFloatTracks)
            c.load_spline_data() if c.is_spline else c.load_interleaved_data()
            ic = c.to_interleaved_container() if c.is_spline else c
            ic.load_interleaved_data()
            frames = ic.interleaved_data
            row["frames"] = len(frames)
            row["fps"] = round((len(frames) - 1) / row["duration"], 3) if row["duration"] > 0 and len(frames) > 1 else None
            # loop: compare first/last local pose (rotation part) of all tracks
            if len(frames) > 1:
                diff = [1 - abs(float(frames[0][t].rotation.dot(frames[-1][t].rotation))) for t in range(row["tracks"])]
                row["loop_rot_error"] = round(max(diff), 5)
            try:
                rm = c.get_reference_frame_samples()
                row["root_motion_samples"] = int(len(rm))
                total = rm[-1] - rm[0]
                row["root_motion"] = {"dx": round(float(total[0]), 3), "dy": round(float(total[1]), 3), "dz": round(float(total[2]), 3),
                                      "dyaw_deg": round(math.degrees(float(total[3])), 1)}
            except Exception as ex:  # noqa: BLE001
                row["root_motion"] = None
                row["root_motion_note"] = str(ex)[:80]
            row["binding_tracks"] = len(c.hkx_binding.transformTrackToBoneIndices)
            row["annotations"] = [n for n in c.get_track_annotation_names() if n][:4]
        except Exception as ex:  # noqa: BLE001
            row["error"] = f"{type(ex).__name__}: {ex}"[:200]
        rows.append(row)
    json.dump(rows, open(out, "w"), indent=1)
    for r in rows:
        rm = r.get("root_motion") or {}
        print(f"{r['anim_id']:>6} {r.get('type','?')[:14]:<14} {r.get('duration',0):6.2f}s {r.get('frames','?'):>4}f "
              f"{r.get('fps') or '':>5} tracks {r.get('tracks','?'):>3} loopErr {r.get('loop_rot_error','?'):>7} "
              f"root {rm.get('dx','-'):>7} {rm.get('dy','-'):>6} {rm.get('dz','-'):>7} yaw {rm.get('dyaw_deg','-'):>6} {r.get('error','')}")


if __name__ == "__main__":
    main(*sys.argv[1:3])
