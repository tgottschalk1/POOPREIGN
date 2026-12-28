"""Soft fire / smoke / glow / spark pictures (own procedural art) for mc_fx::Soft and mc_fx::Blast: Bazelgeuse's scales and the
Helldivers bots. -> extracted/daybreak/items/files/menu/bosslab/soft_<name>.etdi (white or fire-coloured, straight alpha).
    tools/.venv/Scripts/python.exe tools/daybreak/soft_fx.py [preview.png]"""
import struct, sys
from pathlib import Path
import numpy as np
from PIL import Image
OUT = Path(__file__).resolve().parents[2]/"extracted/daybreak/items/files/menu/bosslab"
N = 256
y, x = np.mgrid[-1:1:N*1j, -1:1:N*1j]; R = np.hypot(x, y)


def noise(rng, first=3, octaves=6):
    out, amp, total = np.zeros((N, N)), 1., 0
    for o in range(octaves):
        n = first*2**o + 1
        img = Image.fromarray(rng.random((n, n)).astype("f")).resize((N, N), Image.BICUBIC)
        out += amp*np.asarray(img); total += amp; amp *= .55
    return out/total


def smooth(a, b, v):
    t = np.clip((v-a)/(b-a), 0, 1); return t*t*(3-2*t)


def puff(rng):
    n, warp = noise(rng), noise(rng, 2, 4)
    body = 1 - smooth(.35, .92, R + (warp-.5)*.9)           # lumpy outline
    return body*(1 - smooth(.86, .99, R)), n


def pictures():
    rng = np.random.default_rng(24)
    for i in range(4):
        body, n = puff(rng); gy, gx = np.gradient(noise(rng, 3, 2))
        light = np.clip(.62 + (-gx-gy*1.4)*16 + (n-.5)*.55 - y*.12, .25, 1)   # lit from above left
        yield f"smoke{i}", np.dstack([light, light, light, body*smooth(.25, .65, n)*.95])
    for i in range(4):
        body, n = puff(rng); heat = np.clip(body*1.25*smooth(.22, .72, n)*(1.15-R*.55), 0, 1)
        yield f"fire{i}", np.dstack([np.ones((N, N)), np.clip(heat*1.35-.12, .12, 1), np.clip(heat*2.1-1.15, .03, .9), smooth(.05, .5, heat)])
    yield "glow", np.dstack([np.ones((N, N))]*3 + [np.clip(1-R, 0, 1)**2.2])
    yield "spark", np.dstack([np.ones((N, N))]*3 + [np.clip(1-np.hypot(x*7, y), 0, 1)**1.2])


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); sheet = Image.new("RGBA", (N*5, N*2), (70, 90, 110, 255))
    for k, (name, a) in enumerate(pictures()):
        img = Image.fromarray((np.clip(a, 0, 1)*255+.5).astype("uint8"), "RGBA")
        (OUT/f"soft_{name}.etdi").write_bytes(b"ETDI"+struct.pack("<II", N, N)+img.tobytes()); sheet.alpha_composite(img, (k % 5*N, k//5*N))
    if len(sys.argv) > 1: sheet.save(sys.argv[1])
    print(k+1, "soft effect pictures")
