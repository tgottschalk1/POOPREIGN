"""data/codex/sprites.json: one idle picture per two-dimensional boss, as a window into a texture that is already staged.

    PYTHONUTF8=1 tools/.venv/Scripts/python.exe tools/codex/sprites.py [--sheet out.png]

{"<arena id>": {"file": path from the mod's root folder, "uv": [u0,v0,u1,v1], "rotated": bool, "size": [w,h] in texels as shown upright,
"quad": [[u,v] top left, top right, bottom right, bottom left of the upright picture]}}. v runs downwards, as ImGui wants it. A tk2d
sprite marked rotated lies on its side in the atlas: draw it with the four "quad" corners (ImGui AddImageQuad), which are
right for every entry. Hollow Knight: world.json collections / clips. Terraria: the worker's unpacked sheets (terraria_worker/cache).
"""
import argparse
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]
TEST = Path("C:/GameMashups/PoopreignSoloTest")
# collection, clip
KNIGHT = {
    "absolute_radiance": ("Radiance Cln", "Idle"), "failed_champion": ("False Knight", "Idle"), "god_tamer": ("Lobster Lancer Cln", "Lobster Idle"),
    "great_nailsage_sly": ("Sly Boss Cln", "Idle"), "grey_prince_zote": ("Grey Prince Cln", "Idle"), "hornet_sentinel": ("Hornet Boss Cln", "Idle"),
    "lost_kin": ("Infected Knight", "Idle"), "nightmare_king_grimm": ("Nightmare Grimm Cln", "Idle"), "paintmaster_sheo": ("Sheo Boss Cln", "Idle"),
    "pure_vessel": ("HK Prime Cln", "Idle"), "sisters_of_battle": ("Mantis Lords", "Throne Idle"), "soul_tyrant": ("Mage Boss Cln", "Idle"),
    "watcher_knights": ("Black Knight Cln", "Idle"), "white_defender": ("White Defender", "Idle"), "winged_nosk": ("Hornet_Nosk", "Idle"),
    "silksong_cogwork_dancers": ("Clockwork Dancers Cln", "Idle 1"), "silksong_grand_mother_silk": ("Silk Boss Cln", "Idle"),
    "silksong_karmelita": ("Hunter Queen Cln", "Idle"), "silksong_last_judge": ("Last Judge Cln", "Idle"), "silksong_lost_lace": ("Lost Lace Cln", "Idle"),
    "silksong_moorwing": ("Vampire Gnat Cln", "Fly"), "silksong_savage_beastfly": ("Bone Flyer Giant Cln", "Fly"), "silksong_seth": ("Seth Cln", "Idle"),
    "silksong_trobbio": ("Trobbio Cln", "Idle"), "silksong_widow": ("Spinner Cln", "Idle")}
# sheet, columns, rows, column, row
TERRARIA = {
    "brain_of_cthulhu": ("NPC_266", 1, 8, 0, 0), "deerclops": ("NPC_668", 5, 5, 0, 0), "duke_fishron": ("NPC_370", 1, 8, 0, 0),
    "eater_of_worlds": ("NPC_13", 1, 1, 0, 0), "empress_of_light": ("NPC_636", 1, 2, 0, 0), "eye_of_cthulhu": ("NPC_4", 1, 6, 0, 0),
    "golem": ("NPC_245", 1, 7, 0, 0), "king_slime": ("NPC_50", 1, 6, 0, 0), "lunatic_cultist": ("NPC_439", 1, 16, 0, 0),
    "moon_lord": ("NPC_396", 3, 3, 0, 0), "plantera": ("NPC_262", 1, 8, 0, 0), "queen_bee": ("NPC_222", 1, 12, 0, 4),
    "queen_slime": ("NPC_657_gel", 2, 16, 0, 0), "skeletron": ("NPC_35", 1, 2, 0, 0), "skeletron_prime": ("NPC_127", 1, 6, 0, 0),
    "the_destroyer": ("NPC_134", 1, 1, 0, 0), "the_twins": ("NPC_125", 1, 6, 0, 0)}


def size(path):
    with open(path, "rb") as f:
        magic, w, h = struct.unpack("<4sII", f.read(12))
    if magic != b"ETDI":
        raise ValueError(f"{path}: not an ETDI texture")
    return w, h


def knight(key):
    folder = TEST / "mod/hollow_knight" / key / "world"
    w = json.loads((folder / "world.json").read_text(encoding="utf8"))
    name, clip = KNIGHT[key]
    want = {i for i, c in w["collections"].items() if c["name"] == name}
    found = [(c["name"], c["frames"]) for lib in w["libraries"].values() for c in lib["clips"] if c["frames"] and c["frames"][0]["collection"] in want]
    frames = next((f for n, f in found if n == clip), None) or next((f for n, f in found if "idle" in n.lower()), None)
    if not frames:
        raise ValueError(f"{key}: no clip {clip!r} on {name!r}; clips {[n for n, _ in found]}")
    c = w["collections"][frames[0]["collection"]]
    s = c["sprites"][frames[0]["sprite"]]
    tex = w["textures"][c["textures"][min(s["material"], len(c["textures"]) - 1)]]
    file = folder / "textures" / (Path(tex["file"]).stem + ".etdi")
    pos, uv = s["positions"], [(u, 1 - v) for u, v in s["uvs"]]
    # corner of the upright picture nearest to each extreme
    x0, x1, y0, y1 = min(p[0] for p in pos), max(p[0] for p in pos), min(p[1] for p in pos), max(p[1] for p in pos)
    quad = [uv[min(range(len(pos)), key=lambda i: abs(pos[i][0] - x) + abs(pos[i][1] - y))] for x, y in ((x0, y1), (x1, y1), (x1, y0), (x0, y0))]
    return file, quad, bool(s["flipped"]), len(pos), s["name"]


def terraria(key):
    sheet, cols, rows, col, row = TERRARIA[key]
    file = TEST / "terraria_worker/cache/textures" / f"{sheet}.etdi"
    a, b, c, d = col / cols, row / rows, (col + 1) / cols, (row + 1) / rows
    return file, [(a, b), (c, b), (c, d), (a, d)], False, 4, sheet


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--sheet", help="contact sheet of all windows (local check only)")
    a = p.parse_args()
    out, cells = {}, []
    for f in sorted((ROOT / "data/arenas").glob("*.json")):
        kind, key = ("hk", f.stem[14:]) if f.stem.startswith("hollow_knight_") else ("tr", f.stem[9:]) if f.stem.startswith("terraria_") else (None, "")
        if not kind:
            continue
        try:
            file, quad, rotated, n, name = knight(key) if kind == "hk" else terraria(key)
            w, h = size(file)
        except (ValueError, KeyError, OSError) as e:
            print("MISSING", f.stem, repr(e)[:400]); continue
        dist = lambda i, j: round(((quad[i][0] - quad[j][0]) * w) ** 2 + ((quad[i][1] - quad[j][1]) * h) ** 2) ** .5
        us, vs = [q[0] for q in quad], [q[1] for q in quad]
        out[f.stem] = dict(file=file.relative_to(TEST).as_posix(), uv=[round(x, 6) for x in (min(us), min(vs), max(us), max(vs))], rotated=rotated,
                           size=[round(dist(0, 1)), round(dist(0, 3))], quad=[[round(x, 6) for x in q] for q in quad])
        cells.append((f.stem, file, w, h, quad, out[f.stem]["size"]))
        print(f.stem, name, f"{w}x{h}", out[f.stem]["size"], "rotated" if rotated else "", "" if n == 4 else f"{n} corners")
    dest = ROOT / "data/codex/sprites.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(out, indent=1), encoding="utf8")
    print(len(out), "->", dest)
    if a.sheet:
        import numpy as np
        from PIL import Image, ImageDraw
        sheet = Image.new("RGB", (9 * 170, 5 * 190), (60, 60, 70)); d = ImageDraw.Draw(sheet)
        for i, (name, file, w, h, q, (sw, sh)) in enumerate(cells):
            img = np.memmap(file, np.uint8, "r", 12, (h, w, 4))
            k = 160 / max(sw, sh); cw, ch = max(1, int(sw * k)), max(1, int(sh * k))
            s, t = np.meshgrid((np.arange(cw) + .5) / cw, (np.arange(ch) + .5) / ch)
            q = np.array(q)
            uv = q[0] + s[..., None] * (q[1] - q[0]) + t[..., None] * (q[3] - q[0])
            px = img[np.clip((uv[..., 1] * h).astype(int), 0, h - 1), np.clip((uv[..., 0] * w).astype(int), 0, w - 1)]
            im = Image.fromarray(np.array(px))
            x, y = i % 9 * 170, i // 9 * 190
            sheet.paste(im, (x + 5, y + 5), im); d.text((x + 4, y + 170), name.replace("hollow_knight_", "").replace("terraria_", "t "), fill=(255, 255, 255))
        sheet.save(a.sheet)


if __name__ == "__main__":
    main()
