"""MONSTER HUNTER: WORLD Great Sword sounds for the DLL's MHW mode (docs/MHW_GREATSWORD.md), from the owner's MHW install.

Route (as tools/mhw/mhw_audio.py for monsters): every hunter motion's timeline (w00_00.lmt TIML) fires sound request ids
at frames. Hunter request ids are split over several request tables (sound/pl/*.wwev, 129-byte entries at the end of
the file: u16 request id, u32 Wwise event at +4):
    1-99       pl_att_fottstep_snd_ev  footsteps            111-155   pl_armor_equip_snd_ev  armour rustle
    195-1819   pl_prop_cmn_snd_ev      body / props         1000-1951 pl_voice               hunter voice (male 1)
    5000-5195  hm_wp00_snd_ev          Great Sword handling 25100+    hm_wp00_epvsp_snd_ev   effect sounds (charge)
-> Wwise events in the hunter / weapon banks (wwiser TXTP -> vgmstream wav). Output: mod/audio/mhw_gs/audio.json
{"roles": {role: [{"t": s, "files": [...], "volume": v}]}, "charge_levels": [[files] x3], ...} + the wav files.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_gs_audio.py [--install]
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_lmt  # noqa: E402
import mhw_audio  # noqa: E402

FILES = ROOT / "extracted/mhw/files"
WORK = ROOT / "extracted/mhw/audio/hunter_gs"
DATA = ROOT / "data/weapons/mhw_greatsword.json"
LMT = FILES / "hm/wp/wp00/mot/w00_00/w00_00.lmt"
OUT = ROOT / "mod/audio/mhw_gs"
TABLES = ["hm_wp00_snd_ev", "pl_att_fottstep_snd_ev", "pl_armor_equip_snd_ev", "pl_voice", "pl_prop_cmn_snd_ev",
          "hm_wp00_epvsp_snd_ev"]
BANKS = ["wp_two_cmn", "wp_two_bs_001", "wp00_two_epvsp", "wp_cmn_epvsp", "pl_att_cmn", "pl_arm_00_cmn",
         "pl_body_00_cmn", "pl_leg_00_cmn", "pl_prop_cmn", "pl_act_vo_event", "pl_act_vo_m_01_m", "hm_cm00_epvsp"]
# loudness per request family (MHW mixes footsteps / cloth far below the weapon and the voice)
GAIN = [(1, 99, 0.35), (100, 199, 0.4), (195, 999, 0.5), (1000, 1999, 0.8), (5000, 5999, 1.0), (25000, 25999, 1.0)]
# The three charge-level flashes are not on any motion timeline (MHW plays them from code while motion 125 holds):
# effect sounds 25101 / 25102 / 25103 of hm_wp00_epvsp (consecutive Wwise events 1257294758 / 57 / 56, one per level).
CHARGE_LEVELS = [25101, 25102, 25103]
BANK = "wp00"  # motion bank


def table(name):
    """{request id: [Wwise event ids]} of one request table."""
    path = FILES / "sound/pl" / f"{name}.wwev"
    data = path.read_bytes()
    count = struct.unpack_from("<I", data, 8)[0]
    base = len(data) - 129 * count
    out = {}
    for k in range(count):
        rid, ev = struct.unpack_from("<H", data, base + 129 * k)[0], struct.unpack_from("<I", data, base + 129 * k + 4)[0]
        if ev:
            out.setdefault(rid, []).append(ev)
    return out


def requests():
    req = {}
    for t in TABLES:
        for rid, evs in table(t).items():
            req.setdefault(rid, evs)
    return req


def bank_index():
    """{Wwise event id: TXTP stem prefix} over all hunter banks, and the TXTP folder."""
    WORK.mkdir(parents=True, exist_ok=True)
    names = []
    for b in BANKS:
        src = FILES / f"sound/wwise/Windows/{b}.nbnk"
        if not src.exists():
            print(f"missing bank {b} (extract it with tools/mhw/mhw_chunk.py)")
            continue
        dst = WORK / f"{b}.bnk"
        if not dst.exists():
            shutil.copy2(src, dst)
        names.append(dst.name)
    index = {}
    for bank in names:
        dump = WORK / f"{Path(bank).stem}.xml"
        if not dump.exists():
            subprocess.run([sys.executable, str(mhw_audio.WWISER), "-d", "xml", "-dn", dump.stem, bank], cwd=WORK, check=True,
                           capture_output=True, text=True)
        xml = dump.read_text(encoding="utf8", errors="replace")
        for m in re.finditer(r'name="CAkEvent" index="(\d+)">\s*<field[^>]*/>\s*<field[^>]*/>\s*<field [^>]*name="ulID" value="(\d+)"', xml):
            index[int(m.group(2))] = f"{Path(bank).stem}-{int(m.group(1)):04d}-event"
    txtp = WORK / "txtp"
    if not txtp.exists():
        subprocess.run([sys.executable, str(mhw_audio.WWISER), "-d", "none", "-g", "-go", txtp.name, *names], cwd=WORK,
                       check=True, capture_output=True, text=True)
    return index, txtp


def gain(rid):
    return next((g for lo, hi, g in GAIN if lo <= rid <= hi), 0.7)


def build(install=False):
    cfg = json.loads(DATA.read_text(encoding="utf-8"))
    req = requests()
    index, txtp = bank_index()
    cache = WORK / "wav"
    cache.mkdir(exist_ok=True)
    data = LMT.read_bytes()
    motions = mhw_lmt.read(LMT)[1]
    pad = {k: v for k, v in cfg.get("hold_pad_s", {}).items() if k != "comment"}
    roles, used, missing = {}, set(), {}

    def files_of(rid):
        for ev in req.get(rid, []):
            files = mhw_audio.render(ev, index, txtp, cache)
            if files:
                return files
        missing[rid] = missing.get(rid, 0) + 1
        return []

    for role, raw in cfg["motions"].items():
        spec = raw if isinstance(raw, dict) else {"bank": raw[0], "motion": raw[1]}
        if spec["bank"] != BANK or spec["motion"] not in motions:
            continue
        start = float(spec.get("from", 0))  # motions entered part-way (MHW link targets): their clock starts there
        seen = set()
        for frame, rid in mhw_audio.timeline_sounds(data, motions[spec["motion"]]):
            if frame < start:
                continue
            frame -= start
            if (round(frame), rid) in seen:
                continue
            seen.add((round(frame), rid))
            files = files_of(rid)
            if not files:
                continue
            used.update(files)
            roles.setdefault(role, []).append({"t": round(frame / mhw_audio.SRC_FPS, 4), "req": rid, "files": files,
                                               "volume": gain(rid)})
    charge = []
    for rid in CHARGE_LEVELS:
        files = files_of(rid)
        used.update(files)
        charge.append(files)
    pack = {"game": "Monster Hunter: World", "weapon": "Great Sword (wp00)", "roles": roles, "charge_levels": charge,
            "no_repeat_roles": sorted(pad), "routing": __doc__.splitlines()[0]}
    report = {"roles_with_sound": len(roles), "events": sum(len(v) for v in roles.values()), "wav": len(used),
              "charge_levels": [len(c) for c in charge], "unresolved_requests": dict(sorted(missing.items()))}
    if install:
        write(pack)
    return pack, report


def write(pack):
    used = {f for evs in pack["roles"].values() for e in evs for f in e["files"]} | {f for c in pack["charge_levels"] for f in c}
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for f in used:
        shutil.copy2(WORK / "wav" / f, OUT / f)
    (OUT / "audio.json").write_text(json.dumps(pack, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--install", action="store_true")
    a = ap.parse_args()
    pack, report = build(a.install)
    print(json.dumps(report, indent=1))
    for role, evs in pack["roles"].items():
        print(role, [(e["t"], e["req"], len(e["files"])) for e in evs])
