"""usage: preview.py [cache folder] [--out a.png] [--fight f.jsonl --frame 300] [--x metres] [--y metres] [--wide] [--no-scene] [--no-player]
Offline picture of a Terraria fight as the lab's camera shows it (1280x720; distance and height from data/arenas/terraria_*.json, .03 m per source pixel).
--x = camera right of the arena's centre (about -15..15), --y = camera up (0..16). Default cache: extracted/terraria/cache.
Sheets the cache lacks are unpacked from the owner's Terraria into extracted/terraria/textures (stays on this PC). Import: Preview(cache).render(...)."""
import argparse, json, math, struct, subprocess, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
ROOT = Path(__file__).resolve().parents[2]; HERE = Path(__file__).parent
IMAGES = Path(r"C:/Program Files (x86)/Steam/steamapps/common/Terraria/Content/Images")
EXTRA = ROOT / "extracted/terraria/textures"; CONVERT = HERE / "TextureConvert/bin/Release/net8.0/TextureConvert.dll"
METRES = .03
def camera():
    """The lab's camera from data/arenas (all 17 share it): height, picture height in metres, how far it follows sideways and up."""
    j = json.loads((ROOT / "data/arenas/terraria_king_slime.json").read_text(encoding="utf8")); c = j["camera"]; b = j["visual_bounds"]
    high = 2 * c["distance"] * math.tan(math.radians(c["vertical_fov_degrees"] / 2)); side = min(c["follow_limit"], b[2] - high * 8 / 9)
    return c["height"], high, max(0, side), min(c["vertical_follow_limit"], b[3] - high / 2 - c["height"])
HEIGHT, VIEW_M, SIDE, UP = camera()
AUTHORED = 6.6               # camera height at which the far pictures sit as scene.json says (kCameraHome)
TILE = np.dtype([("tile", "<u2"), ("wall", "<u2"), ("fx", "<i2"), ("fy", "<i2"), ("wx", "<i2"), ("wy", "<i2"), ("solid", "u1"), ("shape", "u1")])
GLOW = {125: "Eye_Laser", 127: "Bone_Eyes", 134: "Dest1", 135: "Dest2", 136: "Dest3", 245: "GolemLights3"}
WALL = .55   # walls stand back: this much of the light
LIQUID = {"water": (40, 90, 200, 150), "lava": (250, 90, 15, 225), "honey": (240, 170, 30, 200)}

def ensure(names, cache):
    """Unpack sheets neither the cache nor our folder has. Returns the names Terraria does not have either."""
    need = [n for n in sorted(set(names)) if not (cache / f"textures/{n}.etdi").exists() and not (EXTRA / f"{n}.etdi").exists()]
    have = [n for n in need if (IMAGES / f"{n}.xnb").exists()]
    if have and CONVERT.exists():
        for i in range(0, len(have), 200):
            subprocess.run(["dotnet", str(CONVERT), str(IMAGES), str(EXTRA), *have[i:i + 200]], stdout=subprocess.DEVNULL)
    return [n for n in need if not (EXTRA / f"{n}.etdi").exists()]

class Preview:
    def __init__(self, cache, scene=True):
        self.cache = Path(cache); self.sheets = {}; self.missing = set(); self.why = ""; self.deep = None
        raw = (self.cache / "arena.bin").read_bytes(); magic, self.left, self.top, self.w, self.h = struct.unpack_from("<5i", raw)
        assert magic == 0x5241524E, "arena.bin has a wrong head"
        self.t = np.frombuffer(raw, TILE, self.w * self.h, 20).reshape(self.h, self.w)
        self.scene = None
        if scene and (self.cache / "scene.json").exists():
            try: self.scene = json.loads((self.cache / "scene.json").read_text(encoding="utf8"))
            except ValueError as e: self.why = f"scene.json unreadable: {e}"
        s = self.scene or {}
        self.cx, self.floor = s.get("centre_x"), s.get("floor_y")
        if self.cx is None: self.cx = (self.left + self.w / 2) * 16
        if self.floor is None:   # first full solid row near the middle, from below the sky
            c = int(self.cx / 16) - self.left; rows = (self.t["solid"][:, max(0, c - 20):c + 20] == 1).mean(1)
            self.floor = (self.top + int(np.argmax(rows > .9))) * 16
        ensure(self.names(), self.cache)
    def names(self):
        n = {f"Tiles_{t - 1}" for t in np.unique(self.t["tile"]) if t} | {f"Wall_{w}" for w in np.unique(self.t["wall"]) if w}
        s = self.scene or {}; body = (s.get("sky") or {}).get("body") or {}
        return n | {b["sheet"] for b in s.get("backgrounds") or []} | {p["sheet"] for p in s.get("props") or []} | ({body["sheet"]} if body.get("sheet") else set())
    def sheet(self, name):
        if name not in self.sheets:
            a = None
            for p in (self.cache / f"textures/{name}.etdi", EXTRA / f"{name}.etdi"):
                if p.exists():
                    raw = p.read_bytes(); w, h = struct.unpack_from("<2i", raw, 4); a = np.frombuffer(raw, np.uint8, w * h * 4, 12).reshape(h, w, 4); break
            if a is None: self.missing.add(name)
            self.sheets[name] = a
        return self.sheets[name]
    def cut(self, name, src=None, color=None):
        a = self.sheet(name)
        if a is None:
            w, h = (int(src[2]), int(src[3])) if src else (16, 16); a = np.zeros((max(1, h), max(1, w), 4), np.uint8); a[:] = (255, 0, 255, 255); return Image.fromarray(a)
        if src: x, y, w, h = map(int, src); a = a[max(0, y):y + h, max(0, x):x + w]
        if color: c = (list(color) + [255])[:4]; a = (a.astype(np.uint16) * np.array(c, np.uint16) // 255).astype(np.uint8)
        return Image.fromarray(a) if a.size else Image.new("RGBA", (1, 1))

    def depth(self):
        """Tiles to the nearest open one, 0 in the open."""
        if self.deep is None:
            d = np.where(self.t["solid"] == 1, 99, 0).astype(np.float32)
            for _ in range(14):
                p = np.pad(d, 1, mode="edge"); d = np.minimum(d, np.minimum(np.minimum(p[:-2, 1:-1], p[2:, 1:-1]), np.minimum(p[1:-1, :-2], p[1:-1, 2:])) + 1)
            self.deep = d
        return self.deep
    # One square of a sheet, cut to its slope or half block.
    def piece(self, name, fx, fy, size, shape=0):
        key = (name, int(fx), int(fy), size, int(shape)); got = self.sheets.get(key)
        if got is not None: return got
        im = self.cut(name, (fx, fy, size, size)); a = np.array(im)
        if a.shape[:2] != (size, size): b = np.zeros((size, size, 4), np.uint8); b[:a.shape[0], :a.shape[1]] = a[:size, :size]; a = b
        if shape and size == 16:
            b = np.zeros_like(a); slope = shape & 7
            if shape & 8: b[8:] = a[:8]
            elif slope in (1, 2):
                for i in range(16): d = (i if slope == 1 else 15 - i) & ~1; b[d:, i] = a[:16 - d, i]
            elif slope in (3, 4):
                for i in range(16): d = (i if slope == 3 else 15 - i) & ~1; b[:16 - d, i] = a[d:, i]
            else: b = a
            a = b
        self.sheets[key] = im = Image.fromarray(a); return im

    def render(self, x=0.0, y=0.0, wide=False, fight=None, player=True, size=(1280, 720), parts=False, extend=True, haze=True):
        """x, y: camera offset in metres. fight: one line of bridge_client --out. parts=True: also returns {background, mask} for checks."""
        s = self.scene or {}
        if wide:
            vx0, vy0 = self.left * 16, self.top * 16; vw, vh = self.w * 16, self.h * 16; W = size[0]; k = W / vw; H = round(vh * k)
        else:
            W, H = size; k = H * METRES / VIEW_M; vw, vh = W / k, H / k
            vx0 = self.cx + x / METRES - vw / 2; vy0 = self.floor - (HEIGHT + y) / METRES - vh / 2
        midx, midy = vx0 + vw / 2, vy0 + vh / 2; homey = self.floor - AUTHORED / METRES
        # everything below is drawn at one picture pixel per source pixel, then scaled
        cw, ch = math.ceil(vw) + 2, math.ceil(vh) + 2; ox, oy = math.floor(vx0), math.floor(vy0)
        sky = s.get("sky") or {}
        day = s.get("day", (fight or {}).get("day", 0))
        top, bottom = sky.get("top", (66, 120, 214) if day else (6, 8, 24)), sky.get("bottom", (170, 205, 240) if day else (26, 30, 66))
        g = np.linspace(0, 1, ch)[:, None, None]
        base = np.broadcast_to(np.array(top[:3]) * (1 - g) + np.array(bottom[:3]) * g, (ch, cw, 3)).astype(np.uint8)
        im = Image.fromarray(np.dstack([base, np.full((ch, cw), 255, np.uint8)]), "RGBA")
        if sky.get("stars", not day and not self.scene):
            r = np.random.default_rng(7); d = ImageDraw.Draw(im)
            for sx, sy, b in zip(r.random(160), r.random(160) * .75, r.integers(90, 255, 160)): d.point((sx * cw, sy * ch), (b, b, b, 255))
        body = sky.get("body")
        if body:
            b = self.cut(body["sheet"], body.get("src")); z = body.get("scale", 1); b = b.resize((max(1, round(b.width * z)), max(1, round(b.height * z))), 0)
            im.alpha_composite(b, (max(0, round(body.get("x", .7) * cw - b.width / 2)), max(0, round(body.get("y", .2) * ch - b.height / 2))))
        # From here on as src/lab/terraria_scene.cpp composes it (particles, waves and the 3D pass's tone curve left out).
        for b in s.get("backgrounds") or []:
            c = (list(b.get("color") or []) + [255] * 4)[:4]; p = self.cut(b["sheet"], b.get("src"), [int(v * .86) for v in c[:3]] + [c[3]]); z = b.get("scale", 1); par = b.get("parallax", .2)
            p = p.resize((max(1, round(p.width * z)), max(1, round(p.height * z))), 0); rep = b.get("repeat", True)
            by = round(vh / 2 + (b.get("base_y", self.floor) - homey) - (midy - homey) * par - p.height)
            bx = round(vw / 2 - p.width / 2 - (midx - self.cx) * par); below = by + p.height
            low = p.crop((0, p.height - 1, p.width, p.height)).resize((p.width, ch - max(0, below))) if rep and 0 <= below < ch else None
            for px in (range(bx % p.width - p.width, cw, p.width) if rep else [bx]):
                self.put(im, p, px, by)
                if low and extend: self.put(im, low, px, below)
        if s.get("backgrounds") and haze:
            a = np.asarray(im, np.float32).copy(); c = (np.array(bottom[:3]) * .6 + np.array(top[:3]) * .4) * .7; m = np.linspace(.10, .24, ch)[:, None, None]
            a[..., :3] = a[..., :3] * (1 - m) + c * m; im = Image.fromarray(a.astype(np.uint8))
        light = s.get("light") or {}; amb = np.array((light.get("ambient") or (255, 255, 255))[:3], np.float32) / 255; glows = light.get("glow") or []
        f = np.zeros((ch, cw, 3), np.float32)
        for q in glows:
            R = max(1, q.get("radius", 100)); gx, gy = q["x"] - ox, q["y"] - oy; ax, bx = max(0, int(gx - R)), min(cw, int(gx + R)); ay, by = max(0, int(gy - R)), min(ch, int(gy + R))
            if ax >= bx or ay >= by: continue
            yy, xx = np.ogrid[ay:by, ax:bx]; m = np.clip(1 - np.hypot(xx - gx, yy - gy) / R, 0, 1)[..., None] ** 1.5
            f[ay:by, ax:bx] += m * np.array((q.get("color") or (255, 200, 120))[:3], np.float32) / 255 * .8
        x0, x1 = max(self.left, ox // 16 - 1), min(self.left + self.w, (ox + cw) // 16 + 2); y0, y1 = max(self.top, oy // 16 - 1), min(self.top + self.h, (oy + ch) // 16 + 2)
        walls = Image.new("RGBA", (cw, ch)); tiles = Image.new("RGBA", (cw, ch))
        for ty in range(y0, y1):
            row = self.t[ty - self.top]
            for tx in range(x0, x1):
                t = row[tx - self.left]
                if t["wall"]: self.put(walls, self.piece(f"Wall_{t['wall']}", t["wx"], t["wy"], 32), tx * 16 - 8 - ox, ty * 16 - 8 - oy)
                if t["tile"]: self.put(tiles, self.piece(f"Tiles_{t['tile'] - 1}", t["fx"], t["fy"], 16, t["shape"]), tx * 16 - ox, ty * 16 - oy)
        # Deep inside the ground it gets dark, smoothly from tile corner to tile corner.
        dark = Image.fromarray(np.maximum(.12, .8 ** np.maximum(0, self.depth() - 1)).astype(np.float32))
        shade = np.asarray(dark.transform((cw, ch), Image.AFFINE, (1 / 16, 0, ox / 16 - self.left, 0, 1 / 16, oy / 16 - self.top), Image.BILINEAR))[..., None] if self.scene else np.ones((ch, cw, 1), np.float32)
        lit = np.minimum(amb * shade + f * (.35 + .65 * shade), 1.6)
        def lay(layer, factor):
            a = np.asarray(layer, np.float32).copy(); a[..., :3] = np.clip(a[..., :3] * factor, 0, 255); im.alpha_composite(Image.fromarray(a.astype(np.uint8)))
        def props(front):
            for q in s.get("props") or []:
                if (q.get("layer") == "front") != front: continue
                p = self.cut(q["sheet"], q.get("src")); x, y = round(q["x"]) - ox, round(q["y"]) - oy
                if x >= cw or y >= ch or x + p.width <= 0 or y + p.height <= 0: continue
                c = np.array((list(q.get("color") or []) + [255] * 4)[:4], np.float32) / 255; g = f[min(max(y + p.height // 2, 0), ch - 1), min(max(x + p.width // 2, 0), cw - 1)]
                a = np.asarray(p, np.float32).copy(); a[..., :3] = np.clip(a[..., :3] * np.maximum(np.minimum(amb + g, 1.6), .3) * c[:3] * (1 if front else .92), 0, 255); a[..., 3] *= c[3]
                self.put(im, Image.fromarray(a.astype(np.uint8)), x, y)
        lay(walls, lit * WALL); props(False)
        behind = im.copy() if parts else None
        full = Image.alpha_composite(walls, tiles) if parts else None
        lay(tiles, lit)
        for q in s.get("liquid") or []:
            c = LIQUID.get(q.get("kind"), LIQUID["water"])
            for dst in (im, full) if parts else (im,): self.put(dst, Image.new("RGBA", (max(1, int(q["w"])), max(1, int(q["h"]))), c), round(q["x"]) - ox, round(q["y"]) - oy)
        if glows: a = np.asarray(im, np.float32).copy(); a[..., :3] = np.clip(a[..., :3] + f * 38, 0, 255); im = Image.fromarray(a.astype(np.uint8))
        props(True)
        def scale(p, how=Image.BILINEAR): return p.resize((W, H), how, box=(vx0 - ox, vy0 - oy, vx0 - ox + vw, vy0 - oy + vh))
        im = scale(im)
        to = lambda px, py: ((px - vx0) * k, (py - vy0) * k)
        plain = im.copy() if parts else None
        if fight: self.actors(im, fight, to, k)
        if player:
            px, py = (fight["player"][0], fight["player"][1] + 21) if fight and "player" in fight else (self.cx, self.floor)
            a, b = to(px, py); h = 1.8 / METRES * k; d = ImageDraw.Draw(im); w = h * .13
            d.rounded_rectangle((a - w, b - h * .84, a + w, b - h * .42), w * .5, (150, 30, 40)); d.ellipse((a - w * .8, b - h, a + w * .8, b - h * .82), (225, 190, 160))
            for s_ in (-1, 1): d.rectangle((a + s_ * w * .5 - w * .35, b - h * .42, a + s_ * w * .5 + w * .35, b), (60, 62, 74))
        im = im.convert("RGB")
        return (im, plain, scale(behind), scale(full, 0)) if parts else im
    @staticmethod
    def put(dst, p, x, y):
        if x >= dst.width or y >= dst.height or x + p.width <= 0 or y + p.height <= 0: return
        cx, cy = max(0, -x), max(0, -y); dst.alpha_composite(p, (max(0, x), max(0, y)), (cx, cy))
    def quad(self, im, art, x, y, px, py, rot, z, flip):
        """art with its pivot px,py on picture point x,y; z = picture pixels per art pixel."""
        if flip: art = art.transpose(0); px = art.width - px
        r = math.hypot(max(px, art.width - px), max(py, art.height - py)) * z + 2; n = int(2 * r)
        if n < 2 or x + r < 0 or y + r < 0 or x - r > im.width or y - r > im.height or n > 6000: return
        c, s = math.cos(rot) / z, math.sin(rot) / z; fx, fy = x - int(x - r), y - int(y - r)
        self.put(im, art.transform((n, n), Image.AFFINE, (c, s, px - c * fx - s * fy, -s, c, py + s * fx - c * fy), Image.BILINEAR), int(x - r), int(y - r))
    # Bodies as BuildSprites places them; chains, eyes and arms it adds are left out here.
    def actors(self, im, f, to, k):
        ensure([f"NPC_{n['type']}" for n in f["npcs"]] + [f"Projectile_{p['type']}" for p in f["projs"]], self.cache)
        for n in reversed(f["npcs"]):
            t = n["type"]
            if (n["flags"] & 4 and not 396 <= t <= 398) or n["alpha"] >= 255: continue
            name = "NPC_657_gel" if t == 657 and self.sheet("NPC_657_gel") is not None else f"NPC_{t}"; self.missing.discard("NPC_657_gel"); a = self.sheet(name)
            if a is None: continue
            cols, rows = {668: (5, 5), 657: (2, max(1, n.get("frames", 1))), 396: (3, 3), 35: (1, 2), 36: (1, 2)}.get(t, (1, max(1, n.get("frames", 1))))
            fr = f.get("tick", 0) // 8 % 8 if t == 396 else min(max(n["fy"], 0), cols * rows - 1)
            w, h = a.shape[1] // cols, a.shape[0] // rows; box = (fr // rows * w, fr % rows * h, w, h)
            px, py = {4: (55, 107), 125: (55, 107), 126: (55, 107), 262: (w / 2, 77), 396: (95.5, 65), 397: (120.5, 181.5)}.get(t, (w / 2, h / 2)); z = n["scale"]
            drop = 0 if t in (396, 397) else n["h"] / 2 - h * z + 4 + py * z + n.get("drawY", 0)
            c = n["color"]; tint = [c & 255, c >> 8 & 255, c >> 16 & 255] if c >> 24 else [255] * 3
            for sheet in (name, GLOW.get(t)):
                if sheet and (sheet == name or (ensure([sheet], self.cache) or self.sheet(sheet) is not None and self.sheet(sheet).shape[1] == a.shape[1])):
                    if self.sheet(sheet) is None: continue
                    self.quad(im, self.cut(sheet, box, tint + [255 - max(0, n["alpha"])]), *to(n["x"], n["y"] + drop), px, py, n["rot"], z * k, n["dir"] == 1); tint = [255] * 3
        for p in f["projs"]:
            a = self.sheet(f"Projectile_{p['type']}")
            if a is None or p["alpha"] >= 255: continue
            rows = max(1, p.get("frames", 1)); h = a.shape[0] // rows; art = self.cut(f"Projectile_{p['type']}", (0, min(max(p["frame"], 0), rows - 1) * h, a.shape[1], h), [255, 255, 255, 255 - max(0, p["alpha"])])
            self.quad(im, art, *to(p["x"], p["y"]), a.shape[1] / 2, h / 2, p["rot"], p["scale"] * k, p["dir"] == -1)

def load_frame(file, number):
    last = None
    with open(file, encoding="utf8") as f:
        for i, line in enumerate(f):
            last = line
            if i == number: break
    return json.loads(last)

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("cache", nargs="?", default=ROOT / "extracted/terraria/cache")
    a.add_argument("--out", default=str(ROOT / "extracted/terraria/preview.png")); a.add_argument("--fight"); a.add_argument("--frame", type=int, default=300)
    a.add_argument("--x", type=float, default=0); a.add_argument("--y", type=float, default=0); a.add_argument("--wide", action="store_true")
    a.add_argument("--no-scene", action="store_true"); a.add_argument("--no-player", action="store_true"); a = a.parse_args(); t0 = time.time()
    p = Preview(a.cache, not a.no_scene)
    im = p.render(a.x, a.y, a.wide, load_frame(a.fight, a.frame) if a.fight else None, not a.no_player); im.save(a.out)
    s = p.scene or {}
    print(f"{a.out}: {im.width}x{im.height}, {time.time() - t0:.1f}s, theme {s.get('theme', 'none (no scene.json)')}, floor {p.floor}, centre {p.cx}", *([p.why] if p.why else []))
    if p.missing: print("missing sheets (magenta):", ", ".join(sorted(p.missing))); sys.exit(1)
