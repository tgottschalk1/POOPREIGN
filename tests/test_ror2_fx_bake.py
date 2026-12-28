"""Mesh effect bakes (tools/ror2/unity_fx.py _raster_mesh) on synthetic meshes: no game data, no files written."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools/ror2"))
import unity_fx


def band(radius=2.0, height=0.7, n=32):
    """Open cylinder wall around +Z (RoR2's swing-trail mesh): U around, V along the height."""
    verts, uv, tris = [], [], []
    for i in range(n + 1):
        a = 2 * np.pi * i / n
        for j, z in enumerate((-height / 2, height / 2)):
            verts.append((radius * np.cos(a), radius * np.sin(a), z))
            uv.append((i / n, j))
    for i in range(n):
        b = 2 * i
        tris += [(b, b + 1, b + 2), (b + 1, b + 3, b + 2)]
    v = np.array(verts, np.float32)
    return {"size": list(2 * np.abs(v).max(0)), "verts": v, "uv": np.array(uv, np.float32), "tris": np.array(tris, np.int32)}


def disc(radius=2.0, n=32):
    """Flat ring-textured disc in the XY plane (portal edges, shock wave quads)."""
    verts, uv = [(0, 0, 0)], [(0.5, 0.5)]
    for i in range(n):
        a = 2 * np.pi * i / n
        verts.append((radius * np.cos(a), radius * np.sin(a), 0))
        uv.append((0.5 + 0.5 * np.cos(a), 0.5 + 0.5 * np.sin(a)))
    tris = [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]
    v = np.array(verts, np.float32)
    size = list(2 * np.abs(v).max(0))
    size[2] = 0.01
    return {"size": size, "verts": v, "uv": np.array(uv, np.float32), "tris": np.array(tris, np.int32)}


def solid(n=64):
    return np.ones((n, n, 3), np.float32), np.ones((n, n), np.float32)


class MeshBake(unittest.TestCase):
    def test_band_unrolls_to_annulus(self):
        # seen along its axis the band is edge-on (nothing drawn); unrolled it is a ring of the band's height
        rgb, a, extent = unity_fx._raster_mesh(*solid(), band(), res=128)
        self.assertGreater(a.mean(), 0.05)
        c = 63.5
        yy, xx = np.mgrid[0:128, 0:128]
        r = np.hypot(xx - c, yy - c) / c * extent[0] / 2  # metres from the pivot
        self.assertEqual(a[r < 1.4].max(), 0)           # hole in the middle
        self.assertGreater(a[(r > 1.8) & (r < 2.2)].mean(), 0.9)
        self.assertAlmostEqual(extent[0], 2 * 2.35, delta=0.05)  # radius + half the height
        self.assertEqual(extent[2], 0)

    def test_band_texture_follows_uv(self):
        # texture right half opaque: only half of the ring (U 0.5..1 = angles 180..360 deg) is drawn
        rgb, a = solid()
        a[:, :32] = 0
        _, out, _ = unity_fx._raster_mesh(rgb, a, band(), res=128)
        top, bottom = out[:60].sum(), out[68:].sum()      # image rows go -Y: angles 180..360 are the lower half
        self.assertGreater(bottom, 10 * max(top, 1))

    def test_flat_disc_projects_directly(self):
        _, a, extent = unity_fx._raster_mesh(*solid(), disc(), res=128)
        self.assertGreater(a[64, 64], 0.9)                 # filled centre: no unrolling for a real plane
        self.assertAlmostEqual(extent[0], 4.0, delta=0.01)


    def test_builtin_quad_is_its_texture(self):
        class Ext:
            path = "Library/unity default resources"

        class File:
            externals = [Ext()]

        class Owner:
            assets_file = File()
        quad = unity_fx._builtin_mesh(Owner(), {"m_FileID": 1, "m_PathID": 10210})
        self.assertEqual(quad["size"], [1.0, 1.0, 0.0])
        rgb, a = solid()
        a[:32] = 0                                         # texture: top half transparent
        _, out, extent = unity_fx._raster_mesh(rgb, a, quad, res=64)
        self.assertEqual(extent[:2], [1.0, 1.0])
        self.assertLess(out[:28].mean(), 0.05)             # image top = +Y = texture top (UV v = 1)
        self.assertGreater(out[36:].mean(), 0.9)
        self.assertIsNone(unity_fx._builtin_mesh(Owner(), {"m_FileID": 0, "m_PathID": 5}))


if __name__ == "__main__":
    unittest.main()
