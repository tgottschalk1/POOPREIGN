"""MONSTER HUNTER: WORLD monster data tables used by think mode (own reader, layouts checked against Rathalos's known
values: rage 650 / 100 s, HR stamina 750-850 / tired 50 s).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_dtt.py em043

Header (16 bytes): u32 magic 0x18091001, u32 version, u32 monster type (SharpPluginLoader MonsterType), u32 hash.
.dtt_agr (anger), records of 0x40 bytes (one per rank, LR / HR / MR):
    u32 trigger damage, f32 enraged seconds, f32 x3 multipliers (speed, attack, defence side; Rathalos 1.1),
    f32 x10 anger build multiplier by HP tenth (100-90 % first), f32 (0.1 Rathalos)
.dtt_sta (stamina), records of 0x18 bytes (0x20 when kind = 2; one per rank) + a trailing f32:
    f32 tired seconds, u32 stamina min, u32 stamina max, u32 kind, u32 100, u32 refill
"""
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RANK_HR = 1


def _data(em, ext):
    p = ROOT / f"extracted/mhw/files/em/{em}/00/data/{em}.{ext}"
    d = p.read_bytes()
    if struct.unpack_from("<I", d, 0)[0] != 0x18091001:
        raise ValueError(f"{p}: not a dtt table")
    return d


def anger(em):
    d = _data(em, "dtt_agr")
    out = []
    for o in range(16, len(d) - 0x3F, 0x40):
        trig, dur = struct.unpack_from("<If", d, o)
        mult = struct.unpack_from("<3f", d, o + 8)
        hp = struct.unpack_from("<10f", d, o + 20)
        out.append({"trigger": trig, "duration_s": round(dur, 3), "mult": [round(x, 3) for x in mult],
                    "hp_mult": [round(x, 3) for x in hp], "tail": round(struct.unpack_from("<f", d, o + 60)[0], 3)})
    return out


def stamina(em):
    d = _data(em, "dtt_sta")
    out = []
    o = 16
    while o + 0x18 <= len(d) - 4:
        tired, lo, hi, kind, hundred, refill = struct.unpack_from("<f5I", d, o)
        out.append({"tired_s": round(tired, 3), "max": [lo, hi], "kind": kind, "refill": refill})
        o += 0x20 if kind == 2 else 0x18  # kind 2 records carry two more u32 (Deviljho, Jyuratodus, Anjanath ...)
    return out


def tired_speed(em):
    """Body playback rate while tired: the trailing f32 of .dtt_sta (11 monsters' recordings show exactly this rate)."""
    return round(struct.unpack("<f", _data(em, "dtt_sta")[-4:])[0], 3)


def hr(records):
    return records[min(RANK_HR, len(records) - 1)] if records else None


def think_data(em):
    """The think config's rage / stamina blocks (High Rank record)."""
    a, s = anger(em)[0], hr(stamina(em))  # anger: record 0 = Low / High Rank (poedb agrees on all 18 pages)
    return ({"trigger": a["trigger"], "duration_s": a["duration_s"], "hp_mult": a["hp_mult"], "mult": a["mult"]},
            {"max": s["max"], "tired_s": s["tired_s"], "refill": s["refill"], "drain_per_s": 1.0,
             "tired_speed": tired_speed(em)})


if __name__ == "__main__":
    for em in sys.argv[1:] or ["em002"]:
        print(em, json.dumps({"anger": anger(em), "stamina": stamina(em)}))
