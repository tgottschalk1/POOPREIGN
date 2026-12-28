"""Wait in a running expedition until a night boss appears: every `--every` seconds ask the DLL for a census
(logs/lab_cmd.txt "poopreign census") and print boss-class characters named "(Night Boss" / "(Night" by Smithbox's
NpcParam names, until one shows up or `--minutes` pass. The player should be invincible (lab command "invincible").

    tools/.venv/Scripts/python.exe tools/poopreign/watch_night.py [--minutes 20] [--every 60]
"""
import argparse
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--every", type=float, default=60)
    a = ap.parse_args()
    names = {e["ID"]: (e["Entries"][0] if e["Entries"] else "") for e in
             json.loads((ROOT / "tools/smithbox/Assets/PARAM/NR/Param Row Names/English/NpcParam.json").read_text(encoding="utf-8"))["Entries"]}
    census = ROOT / "logs/poopreign_census.json"
    end = time.time() + a.minutes * 60
    while time.time() < end:
        before = census.stat().st_mtime if census.exists() else 0
        (ROOT / "logs/lab_cmd.txt").write_text("poopreign census\n")
        for _ in range(30):
            time.sleep(1)
            if census.exists() and census.stat().st_mtime != before:
                break
        try:
            chars = json.loads(census.read_text())["chars"]
        except Exception:  # noqa: BLE001 (being written)
            continue
        npc = lambda c: c.get("npc") or c["raw58"][4]
        found = sorted({names.get(npc(c), str(npc(c))) for c in chars
                        if ("Night Boss" in names.get(npc(c), "") or "(Night" in names.get(npc(c), "") and "Horde" not in names.get(npc(c), ""))
                        and "Morgott" not in names.get(npc(c), "")})  # the Fell Omen day raid is tagged (Night Boss)
        print(time.strftime("%H:%M:%S"), len(chars), "characters; night bosses:", found or "-", flush=True)
        if found:
            return 0
        time.sleep(max(0, a.every - 30))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
