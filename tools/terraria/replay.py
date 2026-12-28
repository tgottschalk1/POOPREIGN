"""usage: replay.py <recording.jsonl> <sheets folder> <out dir> [frame ...]   (default: 6 frames spread over the fight)
Pictures of a recorded fight (bridge_client.py --out) drawn with the DLL's own BuildSprites: packs the recording for TerrariaTests --replay, then one .png contact sheet."""
import json, os, struct, subprocess, sys
from pathlib import Path
from PIL import Image
sys.path.insert(0, str(Path(__file__).parent))
from bridge_client import NPC, NPC_KEYS, PROJ, PROJ_KEYS
ROOT = Path(__file__).resolve().parents[2]; EXE = Path(os.environ.get("TERRARIA_TESTS", ROOT / "build_hk/RelWithDebInfo/TerrariaTests.exe"))
def main(rec, sheets, out, *wanted):
    rec, out = Path(rec), Path(out); out.mkdir(parents=True, exist_ok=True); lines = rec.read_text().splitlines(); rows = [json.loads(l) for l in lines]
    floor = max(r["player"][1] for r in rows) + 21; pack = out / (rec.stem + ".bin")
    with pack.open("wb") as f:
        f.write(struct.pack("<f", floor))
        for r in rows:
            f.write(struct.pack("<4i2f", r["tick"], int(bool(r["day"])), len(r["npcs"]), len(r["projs"]), *r["player"]))
            for n in r["npcs"]: f.write(NPC.pack(*(n[k] for k in NPC_KEYS)))
            for p in r["projs"]: f.write(PROJ.pack(*(p[k] for k in PROJ_KEYS)))
    wanted = [int(w) for w in wanted] or [int(len(rows) * k) for k in (.08, .25, .42, .6, .77, .94)]
    subprocess.run([str(EXE), "--replay", str(pack), str(sheets), str(out), *map(str, wanted)], check=True); pack.unlink()
    shots = [Image.open(out / f"{rec.stem}_{w}.bmp").convert("RGB") for w in wanted if (out / f"{rec.stem}_{w}.bmp").exists()]
    sheet = Image.new("RGB", (1290 * min(2, len(shots)), 730 * ((len(shots) + 1) // 2)))
    for i, s in enumerate(shots): sheet.paste(s, (i % 2 * 1290, i // 2 * 730))
    sheet.save(out / f"{rec.stem}.png"); [(out / f"{rec.stem}_{w}.bmp").unlink(missing_ok=True) for w in wanted]
if __name__ == "__main__": main(*sys.argv[1:])
