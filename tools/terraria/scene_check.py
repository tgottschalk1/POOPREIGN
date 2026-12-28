"""usage: scene_check.py [boss_key ...] [--run | --arenas] [--seconds 12] [--no-pictures] [--caches folder/{key}]
Checks the arenas of all 17 Terraria bosses and draws contact sheets into extracted/terraria/check/ (stays on this PC).
--run: start the offline worker for each boss first (its own cache folder, a short recorded fight); --arenas: the same without the fight.
Without either it checks the caches of the last run. Exit code 1 when a boss has an ERROR."""
import argparse, copy, json, math, os, re, sys, time
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw
sys.path.insert(0, str(Path(__file__).parent))
import bridge_client
from arena_configs import BOSSES
from preview import ROOT, METRES, HEIGHT, VIEW_M, SIDE, UP, Preview
OUT = ROOT / "extracted/terraria/check"; LOCK = ROOT / "extracted/terraria/worker.lock"
CONTENT = r"C:\Program Files (x86)\Steam\steamapps\common\Terraria\Content"
def jump_rise():
    """Rise of a jump and an air jump together, from the constants in src/lab/terraria.cpp."""
    m = [re.search(k + r" = ([\d.]+)f?", (ROOT / "src/lab/terraria.cpp").read_text(encoding="utf8")) for k in ("kJump", "kGravity")]
    return 2 * float(m[0][1]) ** 2 / (2 * float(m[1][1])) if all(m) else 4.1
JUMP_M = jump_rise()
AMBIENT = {"leaves", "snow", "embers", "spores", "bubbles", "dust", "rain", "petals"}
luma = lambda im: np.asarray(im.convert("L"), np.float32)

def record(key, seconds):
    """One worker, one boss, one cache folder."""
    npc = BOSSES[key][1]; cache = OUT / key; cache.mkdir(parents=True, exist_ok=True)
    for f in ("arena.bin", "scene.json", "fight.jsonl"): (cache / f).unlink(missing_ok=True)
    os.environ.update(NR_BOSS=str(npc), NR_CACHE=str(cache), NR_TERRARIA_CONTENT=CONTENT)
    for i in range(600):
        try: LOCK.mkdir(); break
        except FileExistsError: time.sleep(1)
    else: raise SystemExit("worker.lock is taken for 10 minutes")
    w = None
    try:
        w = bridge_client.Worker(); up = w.wait(1, 120)
        r = bridge_client.fight(w, npc, seconds, 60, 0, str(cache / "fight.jsonl")) if seconds else {}
        if (cache / "arena.bin").exists():   # the worker unpacks beside the fight: give it time to finish
            names = Preview(cache).names(); t = time.time()
            while time.time() - t < 20 and any(not (cache / f"textures/{n}.etdi").exists() for n in names): time.sleep(.2)
        print(f"{key}: worker ready after {up:.0f}s, {r.get('end', 'no fight')}, {r.get('ticks', 0)} ticks", flush=True)
    except SystemExit as e: print(f"{key}: {e}", flush=True)
    finally:
        if w: w.close()
        LOCK.rmdir()

def contract(s, npc):
    bad = []; num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    def rgb(v, where, n=(3, 4)):
        if not (isinstance(v, list) and len(v) in n and all(num(c) and 0 <= c <= 255 for c in v)): bad.append(f"{where}: no colour {v}")
    def fields(o, where, names):
        for n in names.split():
            if not num(o.get(n)): bad.append(f"{where}.{n} is no number")
    def pic(o, where):
        if not isinstance(o.get("sheet"), str): bad.append(f"{where}: no sheet")
        if "src" in o and not (isinstance(o["src"], list) and len(o["src"]) == 4 and all(num(c) for c in o["src"]) and o["src"][2] > 0 and o["src"][3] > 0): bad.append(f"{where}: src {o['src']}")
        if "color" in o: rgb(o["color"], where)
    if s.get("schema") != 1: bad.append("schema is not 1")
    if s.get("boss") != npc: bad.append(f"boss {s.get('boss')} instead of {npc}")
    if not isinstance(s.get("day"), bool): bad.append("day is no bool")
    if not s.get("theme"): bad.append("no theme")
    fields(s, "scene", "floor_y centre_x half_width"); sky = s.get("sky") or {}; rgb(sky.get("top"), "sky.top"); rgb(sky.get("bottom"), "sky.bottom")
    if sky.get("body"): pic(sky["body"], "sky.body"); fields(sky["body"], "sky.body", "x y scale")
    light = s.get("light") or {}; rgb(light.get("ambient"), "light.ambient")
    for i, g in enumerate(light.get("glow") or []): fields(g, f"glow[{i}]", "x y radius"); rgb(g.get("color"), f"glow[{i}]")
    for i, b in enumerate(s.get("backgrounds") or []): pic(b, f"backgrounds[{i}]"); fields(b, f"backgrounds[{i}]", "parallax base_y scale")
    if not s.get("backgrounds"): bad.append("no backgrounds")
    for i, p in enumerate(s.get("props") or []):
        pic(p, f"props[{i}]"); fields(p, f"props[{i}]", "x y")
        if p.get("layer") not in ("back", "front"): bad.append(f"props[{i}].layer {p.get('layer')}")
    for i, q in enumerate(s.get("liquid") or []):
        fields(q, f"liquid[{i}]", "x y w h")
        if q.get("kind") not in ("water", "lava", "honey"): bad.append(f"liquid[{i}].kind {q.get('kind')}")
    for i, q in enumerate(s.get("ambient") or []):
        if q.get("kind") not in AMBIENT: bad.append(f"ambient[{i}].kind {q.get('kind')}")
    return bad

def spans(flags):
    d = np.diff(np.concatenate([[0], flags.astype(np.int8), [0]])); return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))

def geometry(p, half):
    err, warn, info = [], [], {}
    solid = p.t["solid"]; row = int(p.floor // 16) - p.top
    if p.floor % 16: err.append(f"floor_y {p.floor} is not on a tile edge")
    c0, c1 = int((p.cx - half) // 16) - p.left - 1, int((p.cx + half) // 16) - p.left + 2
    if c0 < 0 or c1 > p.w or not 0 < row < p.h: return [f"arena.bin ({p.w}x{p.h}) does not hold the fight area"], warn, info
    floor = p.t[row, c0:c1]; at = lambda c: f"{((c + p.left) * 16 - p.cx) * METRES:+.1f} m"
    for a, b in spans(floor["solid"] != 1): err.append(f"floor open from {at(c0 + a)} to {at(c0 + b)}")
    for a, b in spans((floor["shape"] != 0) & (floor["solid"] == 1)): warn.append(f"floor sloped or half at {at(c0 + a)}..{at(c0 + b)}")
    way = solid[row - 4:row, c0 + 1:c1 - 1] == 1
    if way.any(): err.append("solid tiles in the walkway at " + ", ".join(at(c0 + 1 + a) for a, _ in spans(way.any(0))[:6]))
    # Standing places, from the floor up: reached when at most a double jump higher and not farther than 5 m to the side.
    levels = [(row, c0, c1)]
    for y in range(row - 1, 0, -1):
        for a, b in spans((solid[y, c0:c1] == 2) | ((solid[y, c0:c1] == 1) & (solid[y - 1, c0:c1] != 1))):
            if b - a >= 2: levels.append((y, c0 + a, c0 + b))
    inside, got = levels[1:], {levels[0]}
    grew = True
    while grew:
        grew = False
        for l in inside:
            if l not in got and any((g[0] - l[0]) * 16 * METRES <= JUMP_M and max(0, l[1] - g[2], g[1] - l[2]) * 16 * METRES <= 5 for g in got): got.add(l); grew = True
    top_m = 24
    for l in inside:
        if l not in got and (row - l[0]) * 16 * METRES < top_m: warn.append(f"not reachable: standing place {(row - l[0]) * 16 * METRES:.1f} m up, {at(l[1])}..{at(l[2])}")
    info["platform_rows"] = sorted({round((row - l[0]) * 16 * METRES, 1) for l in inside if solid[l[0], l[1]] == 2})
    if not info["platform_rows"]: warn.append("no platforms in the fight area")
    return err, warn, info

def edges(p, limit, up):
    """Nothing may end inside the picture at the extreme camera positions."""
    err, warn = [], []
    bare = copy.copy(p); bare.scene = dict(p.scene or {}, props=[], liquid=[], light=None, sky=dict(top=[255, 0, 255], bottom=[255, 0, 255], stars=False)); bare.t = np.zeros_like(p.t); bare.deep = None
    for x in (-limit, 0, limit):
        for y in (0, up):
            where = f"camera {x:+.1f}/{y:.0f} m"; _, _, _, tiles = p.render(x, y, player=False, parts=True); alpha = np.asarray(tiles)[..., 3]
            k = 720 / VIEW_M; line = int(360 + (HEIGHT + y) * k) + 6
            if line < 720:
                open_ = (alpha[line + 30:] < 128).mean() if line < 680 else 0   # a shore may lie a little lower
                if open_ > .01:   # water steps leave thin corners on a slope, the far sea shows there
                    err.append(f"{where}: {open_:.1%} of the ground below the floor has neither tile, wall nor liquid")
            if (p.scene or {}).get("backgrounds"):
                a = np.asarray(bare.render(x, y, player=False, extend=False, haze=False)); hole = (a[..., 0] > 250) & (a[..., 1] < 5) & (a[..., 2] > 250); end = min(line - 6, 720)
                seen = ~hole[:end]; first = np.where(seen.any(0), seen.argmax(0), end); under = hole[:end] & (np.arange(end)[:, None] > first[None]) & hole[max(0, end - 10):end].all(0)[None]
                if (under.sum(0) > 12).mean() > .05: warn.append(f"{where}: bare sky below the background in {(under.sum(0) > 12).mean():.0%} of the columns, up to {under.sum(0).max()} px")
                none = (first == end).mean()
                if .02 < none < 1: warn.append(f"{where}: no background in {none:.0%} of the columns")
                if none == 1 and y == 0: warn.append(f"{where}: no background picture in view")
    return err, warn

def frames(file):
    with open(file, encoding="utf8") as f:
        for i, line in enumerate(f):
            if i >= 60 and i % 7 == 0: yield json.loads(line)

def boss_view(p, npc, file, limit, up):
    """The recorded moment with the most of the boss in the picture, seen from the player's camera."""
    parts = {13: (13, 14, 15), 134: (134, 135, 136), 125: (125, 126), 398: (396, 397, 398)}.get(npc, (npc,)); best = None
    if not file.exists(): return None
    for f in frames(file):
        x = min(max((f["player"][0] - p.cx) * METRES, -limit), limit); y = min(max((p.floor - f["player"][1] - 21) * METRES, 0), up); n = 0
        for b in f["npcs"]:
            if b["type"] in parts and b["alpha"] < 128:
                dx, dy = (b["x"] - p.cx) * METRES - x, (p.floor - b["y"]) * METRES - HEIGHT - y
                n += max(0, 1 - abs(dx) / 16) * max(0, 1 - abs(dy) / 9)
        if best is None or n > best[0]: best = (n, x, y, f)
    return best

def contrast(p, view):
    err, warn, info = [], [], {}
    _, plain, *_ = p.render(0, 0, player=False, parts=True); a = luma(plain); line = int(360 + HEIGHT * 720 / VIEW_M)
    band = a[line - 76:line - 4]; info["behind_player"] = round(float(band.mean())); info["picture"] = round(float(a.mean())); info["ground"] = round(float(a[line + 8:].mean()))
    if band.mean() < 32: warn.append(f"very dark behind the player (luminance {band.mean():.0f}): a dark character disappears")
    if band.std() > 48: warn.append(f"restless behind the player (spread {band.std():.0f})")
    if view:
        _, x, y, f = view; only = dict(f, projs=[]); im, plain, *_ = p.render(x, y, fight=only, player=False, parts=True)
        d = np.abs(np.asarray(im, np.int16) - np.asarray(plain.convert("RGB"), np.int16)); mask = d.sum(2) > 6
        if mask.sum() < 300: warn.append("boss not in the picture in the recorded fight")
        else:
            v = float(np.abs(luma(im) - luma(plain))[mask].mean()); c = float(d[mask].sum(1).mean() / 3); info["boss_contrast"] = round(v); info["boss_colour_contrast"] = round(c)
            if max(v, c) < 24: warn.append(f"boss hard to see (luminance difference {v:.0f}, colour {c:.0f})")
    return err, warn, info

def sheet(pictures, file):
    w, h, cols = 480, 270, 4; rows = math.ceil(len(pictures) / cols); im = Image.new("RGB", (cols * w, rows * (h + 18)), (20, 20, 20)); d = ImageDraw.Draw(im)
    for i, (name, p) in enumerate(pictures): at = (i % cols * w, i // cols * (h + 18)); im.paste(p.resize((w, h), Image.LANCZOS), (at[0], at[1] + 18)); d.text((at[0] + 6, at[1] + 3), name, (255, 255, 255))
    im.save(file)

def check(key, pictures=True, caches=None):
    name, npc = BOSSES[key][:2]; cache = Path(caches.format(npc=npc, key=key)) if caches else OUT / key; (OUT / key).mkdir(exist_ok=True); r = dict(key=key, npc=npc, errors=[], warnings=[], info={}); pics = {}
    cfg = json.loads((ROOT / f"data/arenas/terraria_{key}.json").read_text(encoding="utf8")); half = cfg["half_width"] / METRES
    limit, up = SIDE, UP
    if not (cache / "arena.bin").exists(): r["errors"].append("no arena.bin (run with --run)"); return r, pics
    p = Preview(cache); e, w = r["errors"], r["warnings"]
    if not p.scene: e.append(p.why or "no scene.json")
    else: e += contract(p.scene, npc); r["info"]["theme"] = p.scene.get("theme")
    lost = [n for n in sorted(p.names()) if not (cache / f"textures/{n}.etdi").exists()]
    if lost: e.append("sheets the worker did not unpack: " + ", ".join(lost))
    for n in p.names(): p.sheet(n)
    if p.missing: e.append("Terraria has no such sheet: " + ", ".join(sorted(p.missing)))
    for part in ("backgrounds", "props"):
        for i, q in enumerate((p.scene or {}).get(part) or []):
            a = p.sheet(q.get("sheet", "")); s = q.get("src")
            if a is not None and s and (s[0] < 0 or s[1] < 0 or s[0] + s[2] > a.shape[1] or s[1] + s[3] > a.shape[0]): e.append(f"{part}[{i}] {q['sheet']}: src {s} outside {a.shape[1]}x{a.shape[0]}")
    size = {}
    for t in np.unique(p.t["tile"]):
        if not t: continue
        q = p.t[p.t["tile"] == t]; a = p.sheet(f"Tiles_{t - 1}")
        if a is not None and ((q["fx"] < 0).any() or (q["fy"] < 0).any() or (q["fx"] + 16 > a.shape[1] + 2).any() or (q["fy"] + 16 > a.shape[0] + 2).any()): w.append(f"Tiles_{t - 1}: frames outside the sheet")
    g = geometry(p, half); e += g[0]; w += g[1]; r["info"] |= g[2]
    h = edges(p, limit, up); e += h[0]; w += h[1]
    view = boss_view(p, npc, cache / "fight.jsonl", limit, up)
    if view is None: w.append("no recorded fight")
    c = contrast(p, view); e += c[0]; w += c[1]; r["info"] |= c[2]
    if pictures:
        pics["arena"] = p.render(); pics["wide"] = p.render(wide=True, player=False); pics["left"] = p.render(-limit, 0); pics["high"] = p.render(limit, up)
        if view: pics["boss"] = p.render(view[1], view[2], fight=view[3])
        for n, im in pics.items(): im.save(OUT / key / f"{n}.png")
    return r, pics

if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument("keys", nargs="*"); a.add_argument("--run", action="store_true")
    a.add_argument("--arenas", action="store_true"); a.add_argument("--seconds", type=float, default=12); a.add_argument("--no-pictures", action="store_true")
    a.add_argument("--caches", help="other cache folders to check, e.g. D:/x/cache_{npc} or .../{key}"); a = a.parse_args()
    keys = a.keys or list(BOSSES); OUT.mkdir(parents=True, exist_ok=True); results, all_ = [], {}
    for k in keys:
        if k not in BOSSES: raise SystemExit(f"unknown boss {k}: {', '.join(BOSSES)}")
    for k in keys:
        if a.run or a.arenas: record(k, a.seconds if a.run else 0)
        try: r, pics = check(k, not a.no_pictures, a.caches)
        except Exception as e: r, pics = dict(key=k, errors=[f"check failed: {type(e).__name__} {e}"], warnings=[], info={}), {}
        results.append(r); all_[k] = pics; print(f"{'ERROR' if r['errors'] else 'warn ' if r['warnings'] else 'ok   '} {k} {r['info']}", *("\n   E " + x for x in r["errors"]), *("\n   w " + x for x in r["warnings"]), flush=True)
    if not a.no_pictures:
        for n in ("arena", "boss", "left", "high"):
            got = [(f"{k}  {next(r for r in results if r['key'] == k)['info'].get('theme', '')}", all_[k][n]) for k in keys if n in all_[k]]
            if got: sheet(got, OUT / f"sheet_{n}{'' if len(keys) == len(BOSSES) else '_part'}.png")
    (OUT / "result.json").write_text(json.dumps(results, indent=1), encoding="utf8"); bad = sum(bool(r["errors"]) for r in results)
    print(f"{len(results) - bad} of {len(results)} without errors, {sum(len(r['warnings']) for r in results)} warnings; pictures in {OUT}"); sys.exit(1 if bad else 0)
