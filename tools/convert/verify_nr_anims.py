"""Verify converted Nightreign animations against the DS1 originals by decoding both with soulstruct-havok.

    python verify_nr_anims.py <dsr cXXXX.anibnd.dcx> <dir with a0XX_00YYYY.hkx>

For every clip: decompress the DS1 hk2015 spline data and the converted hk2018 spline data to per-frame local bone
transforms and compare (max translation / rotation difference), plus root motion samples. Lossless re-wrap -> 0.
"""
import re
import sys
from pathlib import Path

import numpy as np
from soulstruct.containers import Binder
from soulstruct.havok.fromsoft.darksouls1r import AnimationHKX as DS1Anim
from soulstruct.havok.fromsoft.eldenring import AnimationHKX as ERAnim


def frames(hkx):
    c = hkx.animation_container
    c.load_spline_data()
    ic = c.to_interleaved_container()
    ic.load_interleaved_data()
    f = ic.interleaved_data
    t = np.array([[[*x.translation[:3]] for x in fr] for fr in f])
    r = np.array([[[*x.rotation] for x in fr] for fr in f])
    try:
        rm = np.array(c.get_reference_frame_samples())
    except Exception:  # noqa: BLE001
        rm = None
    return t, r, rm


def main(anibnd, nr_dir):
    b = Binder.from_path(anibnd)
    bad = 0
    for e in b.entries:
        m = re.fullmatch(r"a(\d\d)_(\d{4})\.hkx", e.name.split("\\")[-1].lower())
        if not m:
            continue
        nr = Path(nr_dir) / f"a{int(m.group(1)):03d}_{int(m.group(2)):06d}.hkx"
        t0, r0, rm0 = frames(DS1Anim.from_bytes(e.data))
        if not nr.exists():
            print(f"{nr.name} MISSING"); bad += 1; continue
        t1, r1, rm1 = frames(ERAnim.from_path(nr))
        if t0.shape != t1.shape:
            print(f"{nr.name} SHAPE {t0.shape} vs {t1.shape}"); bad += 1; continue
        dt = float(np.abs(t0 - t1).max())
        dr = float(np.abs(r0 - r1).max())  # component difference (decoded spline quaternions are not unit length)
        drm = 0.0 if rm0 is None and rm1 is None else (float(np.abs(rm0 - rm1).max()) if rm0 is not None and rm1 is not None else float("inf"))
        status = "ok" if dt == 0 and dr == 0 and drm == 0 else "DIFF"
        bad += status != "ok"
        print(f"{nr.name} frames {t0.shape[0]:4} tracks {t0.shape[1]} max dT {dt:.2e} max dRot {dr:.2e} root {drm:.2e} {status}")
    print("all identical" if bad == 0 else f"{bad} clips differ")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
