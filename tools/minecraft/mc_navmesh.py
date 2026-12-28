"""Navigation mesh for the Minecraft controller's pathfinding (lab::mc_path): the Roundtable Hold / Sparring Grounds
navmesh from the game's own m10_00_00_00.nvmhktbnd (NrTool navmesh-json), moved into the Sparring Grounds warp frame
(the live Havok space at the warp arrival, which always lands at (31.70, 9.311, 26.80) - arena2d tracks re-centres).

    tools/.venv/Scripts/python.exe tools/minecraft/mc_navmesh.py [--fit]

--fit finds the map -> warp-frame translation from logged ground positions (player and enemies standing on the walkable
surface; logs/bosslab*.log `pos:` lines with the arena2d frame shift applied) and stores it in data/navmesh_m10.json.
Writes mod/minecraft/navmesh_m10.json: welded vertices, convex polygons and their neighbours across shared edges
(pieces linked by position), only the region around the Sparring Grounds.
"""
import argparse
import glob
import json
import math
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "extracted/navmesh/m10_navmesh.json"
DATA = ROOT / "data/navmesh_m10.json"
OUT = ROOT / "mod/minecraft/navmesh_m10.json"
ARRIVAL = (31.70, 9.311, 26.80)
REGION = 90.0  # metres around the arrival kept for the runtime


def export():
    unpacked = ROOT / "extracted/navmesh/m10_00_00_00.nvmhktbnd.dcx.unpacked"
    tool = ROOT / "tools/NrTool/bin/out/NrTool.exe"
    if not unpacked.exists():
        subprocess.run([str(tool), "extract", "/map/m10/m10_00_00_00/m10_00_00_00.nvmhktbnd.dcx", str(unpacked.parent)], check=True,
                       env={**__import__("os").environ, "MSYS_NO_PATHCONV": "1"}, cwd=tool.parent.parent.parent)
    subprocess.run([str(tool), "navmesh-json", str(unpacked), str(SRC)], check=True, cwd=tool.parent.parent.parent)


def load_polys():
    data = json.loads(SRC.read_text())
    polys = []
    for piece in data["pieces"]:
        v = piece["vertices"]
        for f in piece["faces"]:
            polys.append([tuple(v[i]) for i in f])
    return polys


def ground_points():
    """Warp-frame ground positions: the live position minus the frame shift accumulated since the warp arrival."""
    pts = []
    for path in sorted(glob.glob(str(ROOT / "logs/bosslab*.log"))):
        shift = None
        for line in open(path, encoding="utf-8", errors="ignore"):
            if "Sparring Grounds warp arrival" in line:
                shift = (0.0, 0.0)
            m = re.search(r"warp-frame shift \((-?\d+),(-?\d+)\)", line)
            if m:
                shift = (float(m.group(1)), float(m.group(2)))
            elif "warp-frame shift unknown" in line:
                shift = None
            if "pos: player" in line and shift is not None:
                for m in re.finditer(r"(player|boss) \((-?[\d.]+), (-?[\d.]+), (-?[\d.]+)\)", line):
                    x, y, z = map(float, m.groups()[1:])
                    pts.append((x - shift[0], y, z - shift[1]))
    return sorted(set((round(x, 1), round(y, 1), round(z, 1)) for x, y, z in pts))


def height_at(poly, x, z):
    """Height of the polygon's plane at (x, z) if (x, z) is inside its xz projection, else None."""
    n = len(poly)
    inside = False
    for i in range(n):
        x1, _, z1 = poly[i]
        x2, _, z2 = poly[(i + 1) % n]
        if (z1 > z) != (z2 > z) and x < (x2 - x1) * (z - z1) / (z2 - z1 + 1e-12) + x1:
            inside = not inside
    if not inside:
        return None
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = poly[0], poly[1], poly[2]
    ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
    nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
    if abs(ny) < 1e-6:
        return None
    return ay - (nx * (x - ax) + nz * (z - az)) / ny


class Grid:
    def __init__(self, polys, cell=4.0):
        self.cell, self.polys, self.cells = cell, polys, {}
        for i, p in enumerate(polys):
            xs, zs = [q[0] for q in p], [q[2] for q in p]
            for cx in range(int(math.floor(min(xs) / cell)), int(math.floor(max(xs) / cell)) + 1):
                for cz in range(int(math.floor(min(zs) / cell)), int(math.floor(max(zs) / cell)) + 1):
                    self.cells.setdefault((cx, cz), []).append(i)

    def ground(self, x, y, z, tol=0.6):
        best = None
        for i in self.cells.get((int(math.floor(x / self.cell)), int(math.floor(z / self.cell))), []):
            h = height_at(self.polys[i], x, z)
            if h is not None and abs(h - y) < tol and (best is None or abs(h - y) < abs(best - y)):
                best = h
        return best


def fit(polys):
    pts = ground_points()
    print(f"{len(pts)} logged ground positions in the warp frame")
    grid = Grid(polys)
    ax, ay, az = ARRIVAL
    best = (0, None)
    centres = [tuple(sum(q[k] for q in p) / len(p) for k in range(3)) for p in polys]
    for c in centres:  # the arrival stands on some face: candidate offsets put it on each face centre
        t = (ax - c[0], ay - c[1], az - c[2])
        score = sum(1 for (x, y, z) in pts if grid.ground(x - t[0], y - t[1], z - t[2], 0.8) is not None)
        if score > best[0]:
            best = (score, t)
    score, t = best
    # refine on a fine grid around the best candidate
    for step in (1.0, 0.25, 0.05):
        improved = True
        while improved:
            improved = False
            for d in ((step, 0, 0), (-step, 0, 0), (0, 0, step), (0, 0, -step), (0, step, 0), (0, -step, 0)):
                c = (t[0] + d[0], t[1] + d[1], t[2] + d[2])
                s = sum(1 for (x, y, z) in pts if grid.ground(x - c[0], y - c[1], z - c[2], 0.5) is not None)
                if s > score:
                    score, t, improved = s, c, True
    print(f"offset {tuple(round(v, 3) for v in t)}: {score} of {len(pts)} positions on the navmesh")
    DATA.write_text(json.dumps({"comment": "map -> Sparring Grounds warp frame translation (tools/minecraft/mc_navmesh.py --fit)",
                                "offset": [round(v, 3) for v in t], "fitted_on": len(pts), "on_mesh": score}, indent=1) + "\n")
    return t


def build(polys, t):
    """Weld vertices (1 cm), keep the region, link polygons across shared edges (also between pieces)."""
    index, verts, out = {}, [], []
    ax, _, az = ARRIVAL
    for p in polys:
        q = [(x + t[0], y + t[1], z + t[2]) for x, y, z in p]
        if min(math.hypot(x - ax, z - az) for x, _, z in q) > REGION:
            continue
        loop = []
        for v in q:
            key = (round(v[0], 2), round(v[1], 2), round(v[2], 2))
            if key not in index:
                index[key] = len(verts)
                verts.append(key)
            loop.append(index[key])
        out.append(loop)
    edges = {}
    for i, loop in enumerate(out):
        for k in range(len(loop)):
            a, b = loop[k], loop[(k + 1) % len(loop)]
            edges.setdefault((min(a, b), max(a, b)), []).append(i)
    neighbours = []
    for i, loop in enumerate(out):
        row = []
        for k in range(len(loop)):
            a, b = loop[k], loop[(k + 1) % len(loop)]
            others = [j for j in edges[(min(a, b), max(a, b))] if j != i]
            row.append(others[0] if others else -1)
        neighbours.append(row)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"frame": "Sparring Grounds warp frame", "vertices": verts, "polygons": out, "neighbours": neighbours}))
    linked = sum(1 for row in neighbours for n in row if n >= 0)
    print(f"{OUT}: {len(verts)} vertices, {len(out)} polygons, {linked} linked edges")


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--fit", action="store_true")
    a.add_argument("--export", action="store_true")
    args = a.parse_args()
    if args.export or not SRC.exists():
        export()
    polys = load_polys()
    t = fit(polys) if args.fit or not DATA.exists() else tuple(json.loads(DATA.read_text())["offset"])
    build(polys, t)


if __name__ == "__main__":
    main()
