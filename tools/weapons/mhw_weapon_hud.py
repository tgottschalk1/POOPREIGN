"""MHW's top-right button guide for the generic MHW weapons (docs/MHW_WEAPONS.md; the Great Sword's own is
tools/weapons/mhw_gs_hud.py, whose file formats and glyphs this reuses).

common/ui/buttonGuideWpNN.bgwd maps the weapon's action ids (the hunter's action table, set 3 - the same ids the
compiled graph nodes carry as "action") to guide sets of buttonGuide.bgd. Button ids, pinned by the texts they carry
across all ten melee weapons: 0x0 B, 0x1 B held (Charged Shelling), 0x2 A, 0x6 Y, 0x7 Y held, 0x9 stick, 0x10 LT
(Aim), 0x11 RT (Spirit Thrust, Iai Slash, Morph Slash), 0x12 RT held (Guard, Charge), 0x1c stick forward (Shield
Attack), 0x1d stick back (Backstep, Fade Slash), 0x22 Y released. Lines with other buttons (slinger, claw, item,
sheathe) are left out, as for the Great Sword.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_hud.py [key ...]   -> mod/mhw_gs/guide_mhw_<key>.json
"""
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/weapons"))
import mhw_gs_hud as h  # noqa: E402
import mhw_weapon_moveset as mv  # noqa: E402

BUTTONS = {0x0: ("B", "RMB", ""), 0x1: ("B", "RMB", "hold"), 0x2: ("A", "Space", ""), 0x6: ("Y", "LMB", ""),
           0x7: ("Y", "LMB", "hold"), 0x9: ("LS", "W", ""), 0x10: ("LT", "Shift", ""), 0x11: ("RT", "Ctrl", ""),
           0x12: ("RT", "Ctrl", "hold"), 0x1c: ("LS", "W", ""), 0x1d: ("LS", "S", ""), 0x22: ("Y", "LMB", "release")}


def build(key):
    wp = mv.WEAPONS[key]["wp"]
    keys, texts = h.gmd(h.UI / "buttonGuide_eng.gmd")
    sets = h.guide_sets()
    d = (h.UI / f"buttonGuideWp{wp:02d}.bgwd").read_bytes()
    n = struct.unpack_from("<I", d, 6)[0]
    out = {}
    for i in range(n):
        _, act, sid, _, _ = struct.unpack_from("<BIIIB", d, 10 + 14 * i)
        if sid >= len(sets):
            continue
        lines = []
        for text, a, join, b, _flags in sets[sid]:
            if text < 0 or a not in BUTTONS or (join and b not in BUTTONS) or any(w in texts[text] for w in ("Slinger", "Claw")):
                continue  # (the slinger / clutch claw are not in Nightreign)
            ks = [a] + ([b] if join else [])
            lines.append({"text": texts[text], "join": "+" if join == 2 else "/",
                          "buttons": [{"pad": BUTTONS[k][0], "kbm": BUTTONS[k][1], "mod": BUTTONS[k][2]} for k in ks]})
        if lines:
            out[f"mhw_{key}:a{act}"] = lines
    # neutral (drawn idle / walk): MHW's own set for it is the first one offering Evade (LS a53: Step Slash, Thrust,
    # Spirit Blade I, Evade - exactly the drawn-idle follow-ups)
    neutral = next((v for k, v in sorted(out.items(), key=lambda kv: int(kv[0].split(":a")[1]))
                    if any(l["text"] == "Evade" for l in v)), None) or         next((v for k, v in sorted(out.items(), key=lambda kv: int(kv[0].split(":a")[1]))
              if any(l["text"] in ("Hop", "Backstep", "Sidestep") for l in v)), None)
    if neutral:
        out[f"mhw_{key}:neutral"] = neutral
    path = ROOT / "mod/mhw_gs" / f"guide_mhw_{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"source": f"MHW buttonGuideWp{wp:02d}.bgwd (tools/weapons/mhw_weapon_hud.py)", "sets": out}, indent=1))
    print(f"{key}: {len(out)} guide sets -> {path.name}")
    return path


def main():
    for k in sys.argv[1:] or list(mv.WEAPONS):
        build(k)


if __name__ == "__main__":
    main()
