"""Find and record hunter gauges in the MHW reference lab (plugin command hmem: raw weapon + hunter memory samples).

    hmem.py run <wpNN> <label> <pad script lines ; separated>   # swap weapon in Astera, quest 533, play, record
    hmem.py floats <label> [w|h]                                 # floats / ints that changed, with their curve
"""
import os
import json
from pathlib import Path
import struct
import sys
import time

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhwlab  # noqa: E402
import explore_all as X  # noqa: E402

REC = mhwlab.LAB / "records"
HEAD, WEAPON, HUNTER = 8 + 4 * 4, 0x4000, 0x10000


def load(label):
    raw = np.fromfile(REC / f"hmem-{label}.bin", np.uint8)
    size = HEAD + WEAPON + HUNTER
    raw = raw[:len(raw) // size * size].reshape(-1, size)
    head = [struct.unpack_from("<diifi", r.tobytes()[:HEAD]) for r in raw]
    return head, raw[:, HEAD:HEAD + WEAPON], raw[:, HEAD + WEAPON:]


def swap(wp):
    X.to_astera()
    n = X.count()
    mhwlab.cmd(["hunterweapon", str(int(wp[2:])), os.environ.get("WID", "1")])  # WID: another weapon of the class
    for _ in range(20):
        time.sleep(1)
        if any('"ev":"hunterweapon"' in l for l in X.lines_after(n)):
            break
    time.sleep(6)
    mhwlab.cmd(["quest", "533"])
    X.wait_for(lambda s: s.get("monsters") and s.get("quest") == 533, tries=40, gap=4)
    time.sleep(3)


def play(label, lines, hz=20):
    path = mhwlab.LAB / "hmem_pad.txt"
    path.write_text("\n".join(["drawn"] + lines + ["end"]) + "\n")
    mhwlab.cmd(["hmem", str(hz), label])
    time.sleep(.6)
    mhwlab.cmd(["padfile", str(path)])
    time.sleep(sum(float(l.split()[-1]) for l in lines if l.split()[0] not in ("label", "end")) + 4)
    mhwlab.cmd(["hmem", "0"])
    time.sleep(.6)


def floats(label, part="w", top=60):
    head, w, h = load(label)
    d = w if part == "w" else h
    f = d.view("<f4") if d.flags["C_CONTIGUOUS"] else np.ascontiguousarray(d).view("<f4")
    act = [x[2] for x in head]
    print(len(head), "samples; actions", [a for i, a in enumerate(act) if i == 0 or a != act[i - 1]])
    rows = []
    for k in range(f.shape[1]):
        v = f[:, k]
        if not np.isfinite(v).all() or np.abs(v).max() > 1e5 or np.ptp(v) < 1e-3 or (np.abs(v[v != 0]) < 1e-6).any():
            continue
        jumps = int((np.abs(np.diff(v)) > 1e-4).sum())
        rows.append((jumps, k * 4, v))
    for jumps, off, v in sorted(rows, key=lambda r: r[0])[:top]:
        step = max(1, len(v) // 16)
        print(f"+0x{off:X} n{jumps}", [float(f"{x:.4g}") for x in v[::step]])


if __name__ == "__main__":
    if sys.argv[1] == "run":
        swap(sys.argv[2])
        play(sys.argv[3], sys.argv[4].split(";"))
    elif sys.argv[1] == "play":
        play(sys.argv[2], sys.argv[3].split(";"))
    else:
        floats(sys.argv[2], *(sys.argv[3:4]))
