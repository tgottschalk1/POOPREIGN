"""Read DS1 source effect/audio/map dependencies; never convert or install assets.

All output is ignored source evidence under extracted/ds1_expansion/source.
No subprocesses, game access, native effect donors, builds, or tests.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "extracted/ds1_expansion/source"
sys.path.insert(0, str(ROOT / "tools/audio"))
from ds1_fev import parse as read_fev
from soulstruct.containers import Binder
from soulstruct.darksouls1r.maps import MSB


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")


def main():
    root = Path(os.environ.get("DS1_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS REMASTERED"))
    effects = {}
    # Index source locations only. Do not mistake DS1 .ffx for a supported
    # modern .fxr and do not rewrite its header to try to make it native.
    for path in sorted((root / "sfx").glob("*.ffxbnd.dcx")):
        for entry in Binder.from_path(path).entries:
            name = entry.name.replace("\\", "/").split("/")[-1]
            match = re.fullmatch(r"f(\d+)\.ffx", name, re.I)
            if match:
                effects.setdefault(str(int(match[1])), []).append({
                    "archive": path.relative_to(root).as_posix(), "entry": name,
                    "bytes": len(entry.data), "sha256": hashlib.sha256(entry.data).hexdigest(),
                    "header": entry.data[:16].hex(),
                    "version": struct.unpack_from("<H", entry.data, 6)[0] if len(entry.data) >= 8 else None})
    for folder in sorted(SOURCE.glob("c[0-9][0-9][0-9][0-9]")):
        tae = json.loads((folder / "tae.json").read_text(encoding="utf-8-sig"))
        combat = json.loads((folder / "combat.json").read_text())
        # Event110 stops a SLOT, and event112 selects a floor-material effect.
        # Neither is a direct source effect resource dependency.
        wanted = {int(e["params"]["FFX ID"]) for a in tae for e in a["events"]
                  if e["type"] in (96, 100, 108, 109, 118) and int(e["params"].get("FFX ID", "-1")) > 0}
        wanted.update(int(b[k]) for b in combat["projectile_dependencies"]["bullets"].values()
                      for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick") if b.get(k, -1) > 0)
        write(folder / "effect_resources.json", {
            "status": "SOURCE_ONLY_NOT_CONVERTED", "direct_references": sorted(wanted),
            "resources": {str(i): effects.get(str(i), []) for i in sorted(wanted)},
            "missing": sorted(i for i in wanted if str(i) not in effects),
            "limitations": "This is only the direct dependency set. Nested effects, textures, models and shaders still require a DS1 FXR v1 parser; no original effect has been adapted to Nightreign."})
        bank_names = [f"frpg_{folder.name}", f"fdlc_{folder.name}", "frpg_main", "fdlc_main"]
        banks = {name: read_fev(root / f"sound/{name}.fev") for name in bank_names if (root / f"sound/{name}.fev").is_file()}
        audio, missing = [], []
        for a in tae:
            for event in a["events"]:
                if event["type"] not in (128, 129):
                    continue
                kind = int(re.match(r"-?\d+", event["params"].get("Sound Type", "-1"))[0])
                sid = int(event["params"].get("Sound ID", "-1"))
                prefix = {0: "a", 1: "c", 5: "s", 8: "c"}.get(kind)
                sound = f"c{folder.name[1:]}99999" if sid == 999999999 else f"{prefix}{sid:09}" if prefix else None
                found = next(((bank, data["events"][sound]) for bank, data in banks.items() if sound in data["events"] and data["events"][sound]), None)
                row = {"animation": a["id"], "at": event["start"], "kind": kind, "id": sid, "event": sound}
                if found:
                    row.update(bank=found[0], waves=found[1])
                    audio.append(row)
                else:
                    missing.append(row)
        write(folder / "audio_resources.json", {"status": "SOURCE_ONLY_NOT_INSTALLED", "resolved": audio, "unresolved": missing,
                                                  "limitations": "FEV references only; samples have not been decoded, packaged or listened to. Native build_boss_audio still supplies playback after original clips are converted."})
        print(f"Read {folder.name}: {len(wanted)} effect IDs; {len(audio)} resolved/{len(missing)} unresolved source audio events")
    maps = {}
    for name, entities in [("m13_01_00_00", [1310800, *range(1310120, 1310126)]), ("m14_01_00_00", [6004]), ("m16_00_00_00", list(range(1600800, 1600805)))]:
        msb = MSB.from_path(root / f"map/MapStudio/{name}.msb")
        maps[name] = [{"entity": c.entity_id, "model": c.model.name, "npc": c.character_id, "think": c.ai_id,
                       "position": list(c.translate), "rotation_degrees": list(c.rotate)} for c in msb.characters if c.entity_id in entities]
    pinwheel = MSB.from_path(root / "map/MapStudio/m13_00_00_00.msb")
    # Fourteen clone slots share thirteen regions; export exact positions,
    # never invent destination offsets around the player's current location.
    regions = []
    for region in pinwheel.get_regions():
        if 1302600 <= region.entity_id <= 1302612:
            regions.append({"entity": region.entity_id, "position": list(region.translate), "rotation_degrees": list(region.rotate)})
    write(SOURCE / "encounter_layouts.json", {"characters": maps, "pinwheel_regions": regions})


if __name__ == "__main__":
    main()
