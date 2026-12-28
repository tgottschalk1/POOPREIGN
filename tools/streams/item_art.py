"""Item pictures (extracted/items/art/<id>.png) -> the atlas items.cpp draws: extracted/streams/items/files/menu/bosslab/items.etdi.
8 columns of 128 px cells by icon number, below them the same pictures at 64 px. Run after items_stage.py.

    tools/.venv/Scripts/python.exe tools/streams/item_art.py"""
import json
from pathlib import Path
import struct

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/"extracted/streams/items/files/menu/bosslab/items.etdi"
ART = ROOT/"extracted/items/art"


def main():
    atlas, seen = Image.new("RGBA", (1024, 1536)), set()
    for r in json.loads((ROOT/"data/poopreign/items.json").read_text(encoding="utf8"))["items"]:
        n, pic = r["icon"], Image.open(ART/(r["id"]+".png")).convert("RGBA")
        assert n < 64 and n not in seen and pic.getchannel("A").getextrema() == (0, 255), r["id"]
        seen.add(n)
        for cell, top in ((128, 0), (64, 1024)):   # 1 px clear edge against bleeding
            atlas.paste(pic.resize((cell-2, cell-2), Image.LANCZOS), (n % 8*cell+1, top+n//8*cell+1))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(b"ETDI"+struct.pack("<II", *atlas.size)+atlas.tobytes())
    print(len(seen), "pictures ->", OUT)


if __name__ == "__main__":
    main()
