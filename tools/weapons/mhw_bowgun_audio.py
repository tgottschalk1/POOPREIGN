"""Sound packs of the bowguns from the owner's MHW files -> extracted/mhw/audio/bowgun_pack/mhw_<key>/ (audio.json + wav).
tools/daybreak/bowgun_stage.py copies them into the addon stream; nothing is written to mod/.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_bowgun_audio.py [lbg hbg]"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
import mhw_weapon_audio as W  # noqa: E402
import mhw_bowgun_data  # noqa: E402

PACKS = ROOT / "extracted/mhw/audio/bowgun_pack"
CLS = {"lbg": (13, "lbg"), "hbg": (12, "hbg")}


def build(key):
    G, (n, cls) = W.G, CLS[key]
    wp, data = f"wp{n}", PACKS / f"mhw_{key}.json"
    PACKS.mkdir(parents=True, exist_ok=True)
    data.write_text(json.dumps(mhw_bowgun_data.build(key)), encoding="utf-8")
    pl = G.FILES / "sound/pl"
    G.TABLES = sorted((p.stem for p in pl.glob(f"hm_{wp}*.wwev")), key=len) + W.SHARED_TABLES
    G.BANKS = [f"wp_{cls}_cmn", f"wp_{cls}_bs_001"] + W.SHARED_BANKS
    G.WORK, G.DATA, G.OUT = ROOT / f"extracted/mhw/audio/hunter_{wp}", data, PACKS / f"mhw_{key}"
    G.LMT, G.CHARGE_LEVELS, G.BANK = W.mhw_hunter.lmt_path(wp), [], wp
    W.mhw_audio.render = W.with_parts(cls)
    pack, report = G.build(False)
    pack["weapon"] = f"{key} ({wp})"
    G.write(pack)
    silent = sorted(set(json.loads(data.read_text(encoding="utf-8"))["attacks"]) - set(pack["roles"]))
    print(key, "silent shots:", silent, json.dumps(report)[:600])
    for role in ("shot_normal", "shot_pierce", "reload_fast", "reload_slow", "draw", "dodge_F"):
        print("  ", role, [(e["t"], e["req"], len(e["files"])) for e in pack["roles"].get(role, [])])


if __name__ == "__main__":
    for k in sys.argv[1:] or CLS:
        build(k)
