"""MHW hunter sounds of the generic MHW weapons (data/weapons/mhw_<key>.json) -> mod/audio/mhw_<key>/audio.json + wav,
by the Great Sword's route (tools/weapons/mhw_gs_audio.py): motion timeline request ids -> request tables -> Wwise.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_weapon_audio.py <key|all> [--install]
Needs (mhw_chunk.py extract): sound/pl/hm_wpNN*.wwev, wp_<cls>_cmn / wp_<cls>_bs_001 / wpNN_*epvsp*.nbnk.
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/weapons"), str(ROOT / "tools/mhw")]
import mhw_gs_audio as G  # noqa: E402
import mhw_audio  # noqa: E402
import mhw_hunter  # noqa: E402
import mhw_par_bank as par  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

CLS = {"sns": (1, "one"), "db": (2, "sou"), "ls": (3, "swo"), "hammer": (4, "ham"), "hh": (5, "hue"), "lance": (6, "lan"),
       "gl": (7, "gun"), "sa": (8, "saxe"), "cb": (9, "caxe"), "ig": (10, "rod")}
SHARED_TABLES = [t for t in G.TABLES if "wp00" not in t] + ["pl_wp_cmn_snd_ev", "hm_wp_cmn_snd_ev", "hm_wp_cmn_epvsp_snd_ev",
                                                           "hm_cm00_epvsp_snd_ev"]
SHARED_BANKS = [b for b in G.BANKS if "two" not in b]


RENDER = mhw_audio.render


def with_parts(cls):
    """mhw_audio.render + the swing events of the shared weapon-part bank (media in wp_<cls>_bs_001)."""
    bank = par.WORK / f"wp_{cls}_bs_001.bnk"
    if not bank.exists():
        shutil.copy2(par.WIN / f"{bank.stem}.nbnk", bank)
    media = par.media_index(bank)

    def render(event, index, txtp, cache):
        files = RENDER(event, index, txtp, cache)
        if files:
            return files
        for src in par.sources(event):
            if src not in media:
                continue
            name = f"{bank.stem}_{src}.wav"
            if not (cache / name).exists():
                subprocess.run([str(mhw_audio.VGM), "-s", str(media.index(src) + 1), "-o", str(cache / name), str(bank)],
                               capture_output=True)
            if (cache / name).exists():
                files.append(name)
        return files
    return render


def build(key, install):
    n, cls = CLS[key]
    wp = f"wp{n:02d}"
    win, pl = G.FILES / "sound/wwise/Windows", G.FILES / "sound/pl"
    G.TABLES = sorted((p.stem for p in pl.glob(f"hm_{wp}*.wwev")), key=len) + SHARED_TABLES
    G.BANKS = [f"wp_{cls}_cmn", f"wp_{cls}_bs_001"] + sorted(p.stem for p in win.glob(f"{wp}_*.nbnk") if p.stat().st_size > 100) + SHARED_BANKS
    G.WORK = ROOT / f"extracted/mhw/audio/hunter_{wp}"
    G.DATA = ROOT / f"data/weapons/mhw_{key}.json"
    G.OUT = ROOT / f"mod/audio/mhw_{key}"
    G.LMT = mhw_hunter.lmt_path(wp)
    G.CHARGE_LEVELS = []
    G.BANK = wp
    mhw_audio.render = with_parts(cls)
    pack, report = G.build(False)
    pack["weapon"] = f"{key} ({wp})"
    if install:
        G.write(pack)
    attacks = set(json.loads(G.DATA.read_text(encoding="utf-8"))["attacks"])
    report["silent_attacks"] = sorted(attacks - set(pack["roles"]))
    print(key, json.dumps(report))


if __name__ == "__main__":
    keys = list(CLS) if sys.argv[1] == "all" else [a for a in sys.argv[1:] if a in CLS]
    for k in keys:
        build(k, "--install" in sys.argv)
