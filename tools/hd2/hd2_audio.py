"""HELLDIVERS 2 sounds for one unit -> mod/audio/<dst>/ (WAVs + audio.json) and the hd2 controller's sound roles.

    from hd2_audio import build
    roles = build(key, cfg, clips_meta, clip_ids)   # {"fire": {"files": [...], "volume": 1, "pitch": [1, 1]}, ...}

Where the game names its sounds (all Wwise event ids, found 2026-11-07):
- weapon fire: the ProjectileWeapon / SprayWeapon component's audio fields (the first event id in the component);
- grenade explosion: ExplosionInfo audio event;
- death: HealthComponent DeathSoundIDs; voice: AiEnemyComponent VO idle / alert events;
- clip-timed: AnimationEventTriggerSettings (unit path -> animation event thin hash -> sound event), played at the
  clips' beats (hd2_extract clips.json "events").
Banks: every wwise_bank holding the event (extracted/hd2/wwise_events.json). HD2 XOR-scrambles each bank's BKHD
version / id (filediver / Hellextractor #25): undone on export; wwiser makes the TXTPs, vgmstream renders them
(tools/mhw/mhw_audio.render: random containers -> one WAV per variant).
"""
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tools/mhw"))
import hd2_archive as ar  # noqa: E402
import hd2_datalib as dl  # noqa: E402

WORK = ROOT / "extracted/hd2/audio"
WWISER = ROOT / "tools/vgmstream/wwiser.pyz"
XOR_VERSION, XOR_ID = 0x0000008C ^ 0x9211BC20, 0x50C63A23 ^ 0xF3D64A1B


def events_index():
    return {int(k): v for k, v in json.loads((ROOT / "extracted/hd2/wwise_events.json").read_text()).items()}


def export_bank(dd, name):
    """A wwise_bank resource -> WORK/<stem>.bnk with its BKHD version / id un-scrambled; the stem."""
    stem = name.split("/")[-1]
    out = WORK / f"{stem}.bnk"
    if not out.exists():
        h = int(name, 16) if re.fullmatch(r"[0-9a-f]{16}", name) else name
        b = bytearray(dd.read(h, "wwise_bank"))
        i = b.find(b"BKHD")
        b = b[i:]
        v, bid = struct.unpack_from("<II", b, 8)
        if v > 1000:  # scrambled
            struct.pack_into("<II", b, 8, v ^ XOR_VERSION, bid ^ XOR_ID)
        WORK.mkdir(parents=True, exist_ok=True)
        out.write_bytes(bytes(b))
    return stem


def bank_txtp(stem):
    """wwiser TXTPs of a bank (WORK/txtp_<stem>) and event id -> TXTP stem."""
    tdir = WORK / f"txtp_{stem}"
    if not tdir.exists():
        subprocess.run([sys.executable, str(WWISER), "-d", "none", "-g", "-go", tdir.name, f"{stem}.bnk"], cwd=WORK,
                       capture_output=True, text=True)
    dump = WORK / f"{stem}.xml"
    if not dump.exists():
        subprocess.run([sys.executable, str(WWISER), "-d", "xml", "-dn", dump.stem, f"{stem}.bnk"], cwd=WORK, capture_output=True, text=True)
    xml = dump.read_text(encoding="utf8", errors="replace") if dump.exists() else ""
    index = {}
    for m in re.finditer(r'name="CAkEvent" index="(\d+)">\s*<field[^>]*/>\s*<field[^>]*/>\s*<field [^>]*name="ulID" value="(\d+)"', xml):
        index[int(m.group(2))] = f"{stem}-{int(m.group(1)):04d}-event"
    return tdir, index


def unit_events(cfg, game):
    """role -> Wwise event id, and animation event thin hash -> event id, for one roster unit."""
    ev = events_index()
    roles = {}
    for w in game.get("weapons", []):
        if w.get("kind") in ("projectile", "spray") and "flare" not in w["entity"] and "fire" not in roles:
            ent = w["entity"]
            h = int(ent, 16) if ent.startswith("0x") else ent
            for table in ("ProjectileWeaponComponentData", "SprayWeaponComponentData"):
                b = dl.component(table, h)
                if b:
                    ids = [struct.unpack_from("<I", b, o)[0] for o in range(0, len(b) - 3, 4)]
                    found = [i for i in ids if i in ev]
                    if found:
                        roles["fire"] = found[0]
                        break
    hb = dl.component("HealthComponentData", cfg["entity"])
    if hb:
        tl = dl.typelib()
        off = next(m["offset"] for m in tl[dl.dl_hash("HealthComponent")]["members"] if m["array_len"] == 10 and m["size"] == 40)
        deaths = [struct.unpack_from("<I", hb, off + 4 * k)[0] for k in range(10)]
        deaths = [d for d in deaths if d in ev]
        if deaths:
            roles["death"] = deaths[0]
    ab = dl.component("AiEnemyComponentData", cfg["entity"])
    if ab:
        for role, o in (("idle", 536), ("alert", 680)):
            v = struct.unpack_from("<I", ab, o)[0] if o + 4 <= len(ab) else 0
            if v in ev:
                roles[role] = v
    triggers = {}
    d = dl.blob("animation_event_trigger_settings")
    off, _ = dl.instance(d, "AnimationEventTriggerSettings")
    ao, cnt = struct.unpack_from("<QQ", d, off)
    esize = dl.typelib()[dl.dl_hash("AnimationEventTrigger")]["size"]
    unit_h = ar.murmur64a(cfg["unit"])
    for k in range(cnt):
        path, tao, tcnt = struct.unpack_from("<QQQ", d, off + ao + 24 * k)
        if path != unit_h:
            continue
        for t in range(tcnt):
            ae, se = struct.unpack_from("<II", d, off + tao + esize * t)
            if se in ev:
                triggers[ae] = se
    return roles, triggers


def trim_wav(path, limit, fade=0.05):
    """Cut a WAV to `limit` seconds with a linear fade-out (in place)."""
    import wave
    import numpy as np
    with wave.open(str(path)) as w:
        params = w.getparams()
        n = w.getnframes()
        if n <= params.framerate * limit:
            return
        data = np.frombuffer(w.readframes(n), dtype=np.int16 if params.sampwidth == 2 else np.int32).copy()
    ch = params.nchannels
    keep = int(params.framerate * limit)
    data = data[:keep * ch].reshape(-1, ch).astype(np.float64)
    nf = min(keep, int(params.framerate * fade))
    data[-nf:] *= np.linspace(1.0, 0.0, nf)[:, None]
    out = data.astype(np.int16 if params.sampwidth == 2 else np.int32)
    with wave.open(str(path), "wb") as w:
        w.setparams(params)
        w.writeframes(out.tobytes())


def weapon_event(entity):
    """The first Wwise event id in a weapon entity's ProjectileWeapon / SprayWeapon component (its fire sound)."""
    ev = events_index()
    h = int(entity, 16) if isinstance(entity, str) and entity.startswith("0x") else entity
    for table in ("ProjectileWeaponComponentData", "SprayWeaponComponentData"):
        b = dl.component(table, h)
        if b:
            found = [i for i in (struct.unpack_from("<I", b, o)[0] for o in range(0, len(b) - 3, 4)) if i in ev]
            if found:
                return found[0]
    return None


def wav_stats(path):
    """(seconds, peak 0-1) of a rendered WAV."""
    import wave
    import numpy as np
    with wave.open(str(path)) as w:
        n, sr = w.getnframes(), w.getframerate()
        x = np.frombuffer(w.readframes(n), dtype=np.int16 if w.getsampwidth() == 2 else np.int32)
    return n / max(1, sr), (float(np.abs(x).max()) / (32768.0 if x.dtype == np.int16 else 2 ** 31)) if len(x) else 0.0


def pick_bank_event(ev, bank, used, render, dur=(0.4, 1.8), min_variants=2):
    """The loudest multi-variant event of `bank` that no role uses, its variants `dur` seconds long - HD2's Wwise events
    carry no names, so this is a heuristic (2026-12-14: bots_berserker -> 0x82b1fd1e, 6 x ~1 s, the loudest - the
    chainsaw swing by elimination). Roster "melee_sound" (event id, or null = none) overrides it."""
    best, best_peak = None, 0.0
    for e in sorted(k for k, bs in ev.items() if bank in bs and k not in used):
        files = render(e)
        if len(files) < min_variants:
            continue
        stats = [wav_stats(WORK / "wav" / f) for f in files]
        if not all(dur[0] <= d <= dur[1] for d, _ in stats):
            continue
        peak = max(p for _, p in stats)
        if peak > best_peak:
            best, best_peak = e, peak
    return best


MOVE_CLIPS = ("Walk", "WalkF", "WalkB", "Run", "TurnL", "TurnR")
# HD2's Wwise events carry no names: bots_tank 0x533c9aad (9.6 s, the steadiest, quietest low loop of the bank = engine
# rumble; the louder 23-27 s events are firing / alarm tails), bots_scoutwalker 0x8e3b9c8d (6 x 0.5 s low thud = a
# footfall). Roster "move_sound": {"loop": "0x.." | null, "loop_volume", "loop_pitch", "steps": "0x.." | null,
# "step_volume", "step_pitch", "step_times": [phase...]} overrides; "move_sound": false = silent.
MOVE_DEFAULTS = {"loop": 0x533c9aad, "loop_volume": 0.55, "loop_pitch": 1.0}
FS_STEPS = {"steps": 0x8e3b9c8d, "step_volume": 0.9, "step_pitch": 0.55, "step_times": [0.01, 0.5]}


def seamless_loop(src, dst, seconds, skip=1.0, xfade=0.2):
    """A `seconds`-long seamless loop cut from the steady part of `src` (equal-power crossfade of the tail into the head)."""
    import wave
    import numpy as np
    with wave.open(str(src)) as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).reshape(-1, ch).astype(np.float64)
    L, X = int(seconds * sr), int(xfade * sr)
    need = L + X
    a = int(min(skip * sr, max(0, len(x) - need)))
    seg = x[a:a + need]
    if len(seg) < need:  # a short source: tile it
        seg = np.tile(x, (need // max(1, len(x)) + 1, 1))[:need]
    t = np.linspace(0, np.pi / 2, X)[:, None]
    head = seg[:X] * np.sin(t) + seg[L:L + X] * np.cos(t)
    out = np.concatenate([head, seg[X:L]]) if L > X else head[:L]
    pk = float(np.abs(out).max()) or 1.0
    out = out * (0.6 * 32768.0 / pk)  # the engine bed is a quiet source (peak 0.17): level it, the roster volume sets the mix
    with wave.open(str(dst), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.clip(out, -32768, 32767).astype(np.int16).tobytes())


def move_config(key, cfg):
    """The engine / tread sound of a vehicle (tanks, Factory Strider): None = none."""
    ms = cfg.get("move_sound")
    if ms is False:
        return None
    if ms is None and not (key.endswith("_tank") or key == "factory_strider"):
        return None
    d = {**MOVE_DEFAULTS, **(FS_STEPS if key == "factory_strider" else {}), **(ms if isinstance(ms, dict) else {})}
    for k in ("loop", "steps"):
        if isinstance(d.get(k), str):
            d[k] = int(d[k], 16)
    return d


def build(key, cfg, clips_meta, clip_ids, game, extra=None, strikes=None):
    """`extra`: more roles -> Wwise event ids (rocket fire / explosion, jetpack explosion) from the builder.
    `strikes`: melee clip name -> blow times (s): the unit's melee swing sound plays at each blow (audio.json clip events,
    played in sync with the clip by lab/audio.cpp; owner 2026-12-13 "no sound effects when attacking")."""
    import mhw_audio
    dd = ar.DataDir()
    ev = events_index()
    dst = cfg["dst"]
    out = ROOT / "mod/audio" / dst
    out.mkdir(parents=True, exist_ok=True)
    roles_ev, triggers = unit_events(cfg, game)
    nade = next((w for w in game.get("weapons", []) if w.get("kind") == "throwable" and (w.get("explosion") or {}).get("audio")), None)
    if nade:
        roles_ev["explode"] = nade["explosion"]["audio"]
    for role, event in (extra or {}).items():
        if event and event in ev:
            roles_ev[role] = event
    cache = WORK / "wav"
    cache.mkdir(parents=True, exist_ok=True)
    rendered = {}

    def render(event):
        if event in rendered:
            return rendered[event]
        files = []
        for bank in ev.get(event, []):
            stem = export_bank(dd, bank)
            tdir, index = bank_txtp(stem)
            files = mhw_audio.render(event, index, tdir, cache)
            if files:
                break
        for f in files:
            shutil.copy2(cache / f, out / f)
        rendered[event] = files
        return files

    roles = {}
    for role, event in roles_ev.items():
        files = render(event)
        if files:
            roles[role] = {"files": files, "volume": 1.0, "pitch": [0.97, 1.03]}
    # looping Wwise events render as long files (the Hulk's cannon: a 20-minute loop, the Heavy Devastator 23 s): played
    # once per shot they stacked into one endless machine-gun sound (owner 2026-11-08). The fire sound is cut to one shot
    # (1.3 x the shot interval + a tail, faded out); every other sample to 6 s.
    gun = next((w for w in game.get("weapons", []) if w.get("rpm")), None)
    shot = 60.0 / max(1.0, float(gun.get("rpm") if gun else 300.0))
    for role, r in roles.items():
        limit = max(0.25, min(1.2, shot * 1.3 + 0.15)) if role == "fire" else 1.6 if role == "rocket_fire" else 6.0
        for f in r["files"]:
            trim_wav(out / f, limit)
    clips = {}
    for name, cid in clip_ids.items():
        meta = clips_meta.get(cid) or clips_meta.get(str(cid)) or {}
        events = []
        for e in meta.get("events", []):
            fn = e["function"]
            h = int(fn, 16) if re.fullmatch(r"[0-9a-f]{8}", fn) else ar.murmur64a(fn) >> 32
            if h in triggers:
                files = render(triggers[h])
                if files:
                    events.append({"t": e["time"], "event": fn, "files": files, "volume": 1.0})
        if events:
            clips[str(cid)] = events
    if strikes and cfg.get("melee_sound", True):  # roster melee_sound: event id, or null / false = silent
        own = next((b for r in ("death", "idle", "alert") if roles_ev.get(r) for b in ev.get(roles_ev[r], []) if "/bots_" in b), None)
        swing = cfg.get("melee_sound", True)
        swing = (int(swing, 16) if isinstance(swing, str) else int(swing)) if swing is not True else \
            (pick_bank_event(ev, own, set(roles_ev.values()), render) if own else None)
        files = render(swing) if swing else []
        for f in files:
            trim_wav(out / f, 1.6)
        for name, times in strikes.items():
            cid = clip_ids.get(name)
            if cid is None or not files:
                continue
            clips.setdefault(str(cid), []).extend({"t": round(max(0.0, float(t) - 0.12), 3), "event": f"melee:{swing:08x}", "files": files, "volume": 1.0}
                                                  for t in times)
        if files:
            print(f"audio {dst}: melee swing {swing:#010x} ({len(files)} variants) at {sum(len(t) for t in strikes.values())} blows", flush=True)
    mv = move_config(key, cfg)
    if mv:
        for name in MOVE_CLIPS:
            cid = clip_ids.get(name)
            meta = clips_meta.get(cid) or clips_meta.get(str(cid)) or {}
            dur = float(meta.get("duration") or 0)
            if cid is None or dur < 0.4:
                continue
            ev_ = clips.setdefault(str(cid), [])
            if mv.get("loop"):
                src = render(mv["loop"])
                if src:
                    f = f"move_{name}_{dur:.2f}.wav"
                    seamless_loop(out / src[0], out / f, dur)
                    ev_.append({"t": 0.0, "event": f"move:{mv['loop']:08x}", "files": [f], "volume": mv["loop_volume"], "cutoff": True, "end": round(dur + 0.5, 3),
                                "pitch_min": mv["loop_pitch"] * .98, "pitch_max": mv["loop_pitch"] * 1.02})
            if mv.get("steps"):
                files = render(mv["steps"])
                for f_ in files:
                    trim_wav(out / f_, 1.0)
                for ph in mv.get("step_times", []):
                    if files:
                        ev_.append({"t": round(float(ph) * dur, 3), "event": f"step:{mv['steps']:08x}", "files": files,
                                    "volume": mv["step_volume"], "pitch_min": mv["step_pitch"] * .95, "pitch_max": mv["step_pitch"] * 1.05})
        print(f"audio {dst}: move sound loop {mv.get('loop') and hex(mv['loop'])} steps {mv.get('steps') and hex(mv['steps'])}", flush=True)
    samples = sorted({f for r in roles.values() for f in r["files"]} | {f for c in clips.values() for e in c for f in e["files"]})
    (out / "audio.json").write_text(json.dumps({"model": dst, "game": "HELLDIVERS 2", "clips": clips, "samples": samples, "events": roles}, indent=1))
    print(f"audio {dst}: {len(samples)} samples, roles {sorted(roles)}, clip events {sum(len(c) for c in clips.values())} "
          f"(triggers {len(triggers)})", flush=True)
    return roles
