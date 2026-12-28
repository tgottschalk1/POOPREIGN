"""Lords of the Fallen boss themes -> 48 kHz wav with a clean loop, for tools/poopreign/build_music.py (source "lotf").

A Wwise event holds a switch container (one playlist per fight state); a playlist strings segments together from entry cue to exit cue, and a
segment's tail rings on over the next one. A phase is written as: every segment before the looped one, the looped one, then the start of its
second pass with the first pass's tail over it; the loop goes from there to there, so it never shows a seam."""
import json, math, subprocess, wave
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[2]; OUT = ROOT / "extracted/lotf"; RATE = 48000; LEVEL = -15.0

def fnv(n):
    v = 2166136261
    for c in n.lower().encode(): v = ((v * 16777619) ^ c) & 0xffffffff
    return v

def event(name):
    p = next((OUT / "json/Audio/Wwise/Events/Music").rglob(f"Play_Music_{name}.json")); d = json.loads(p.read_text(encoding="utf8"))
    return {int(h["Id"]): h for h in next(x for x in d if x["Type"] == "AkAudioEventData")["Data"]["Hierarchies"]}

def media(ids):
    from lotf_audio import WEM, WAV, dotnet
    WEM.mkdir(exist_ok=True); WAV.mkdir(exist_ok=True); need = [i for i in ids if not (WEM / f"{i}.wem").exists()]
    if need: lst = OUT / f"music_ids_{need[0]}.txt"; lst.write_text("\n".join(map(str, need))); print(*dotnet("wem", lst, WEM)[-2:]); lst.unlink()
    for i in ids:
        if not (WAV / f"{i}.wav").exists(): subprocess.run([str(ROOT / "tools/vgmstream/vgmstream-cli.exe"), "-i", "-o", str(WAV / f"{i}.wav"), str(WEM / f"{i}.wem")], capture_output=True, check=True)

def pcm(i):
    from lotf_audio import WAV
    with wave.open(str(WAV / f"{i}.wav")) as w:
        n, r = w.getnchannels(), w.getframerate(); d = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, n).astype(np.float32) / 32768
    d = d[:, :2] if n > 1 else np.repeat(d, 2, 1)
    if r != RATE: t = np.arange(int(len(d) * RATE / r)) * r / RATE; d = np.stack([np.interp(t, np.arange(len(d)), d[:, c]) for c in (0, 1)], 1).astype(np.float32)
    return d

def gain(h):
    b = (h["Data"].get("ContainerHierarchy") or h["Data"].get("BaseParams") or {}).get("PropBundle", {}); return sum(x["Value"] for x in b.get("Props", []) if x["Id"] in (0, "Volume"))

def segment(H, sid):
    """(audio, entry sample, exit sample)"""
    s = H[sid]; d = s["Data"]; ms = lambda x: int(round(x * RATE / 1000)); n = ms(d["Duration"]); out = np.zeros((n, 2), np.float32)
    for t in d.get("ChildIds") or d["ContainerHierarchy"].get("ChildIds"):
        trk = H[int(t)]["Data"]; g = 10 ** (gain(H[int(t)]) / 20)
        for k, c in enumerate(trk["Playlist"]):
            src = pcm(c["SourceId"]); a = max(0.0, c["PlayAt"] + c["BeginTrimOffset"]); b = min(d["Duration"], c["PlayAt"] + c["SrcDuration"] + c["EndTrimOffset"])
            first = a - c["PlayAt"]
            if first < 0: a -= first; first = 0.0          # the clip starts before its file does: silence until then
            piece = src[ms(first):ms(first) + ms(b) - ms(a)].copy(); clip0 = max(0.0, c["PlayAt"] + c["BeginTrimOffset"]) / 1000; tt = a / 1000 + np.arange(len(piece)) / RATE - clip0
            for au in trk["ClipAutomations"]:
                if au["ClipIndex"] != k: continue
                x, y = zip(*[(q["From"], q["To"]) for q in au["GraphPoints"]]); y = [10 ** (v * 96.3 / 20) if au["AutoType"] == "Volume" and v < -1 else (1 + v if au["AutoType"] == "Volume" else v) for v in y]
                piece *= np.interp(tt, x, y)[:, None].astype(np.float32)
            at = ms(a); piece = piece[:n - at]; out[at:at + len(piece)] += piece * g
    m = d["Markers"]; pos = [x["Position"] for x in m if not (x.get("Name") or x.get("MarkerName"))]
    return out, ms(pos[0]), ms(pos[-1])

def render(name, target, state=None):
    """one fight state of an event -> wav; returns the identity with its loop"""
    H = event(name); sw = next(h for h in H.values() if h["Type"] == "MusicSwitchContainer"); nodes = sw["Data"]["DecisionTree"]["Nodes"][0]["Children"]
    end = fnv("End"); pick = [n for n in nodes if (int(n["Key"]) == fnv(state) if state else int(n["Key"]) not in (0, end))]
    if len(pick) != 1: raise ValueError(f"{name}: {len(pick)} playlists for state {state}: {[n['Key'] for n in nodes]}")
    seq = H[int(pick[0]["AudioNodeId"])]; lst = seq["Data"]["Playlist"]; lst = lst[0] if isinstance(lst, list) else lst; ids = [int(c["SegmentId"]) for c in lst["Children"]]
    loop = next((i for i, c in enumerate(lst["Children"]) if c["LoopInfo"]["Loop"] == 0), None)
    if loop is None and lst["LoopInfo"]["Loop"] != 0: raise ValueError(name + ": nothing loops")
    if loop is None: loop = 0
    tracks = {t for i in ids for t in (H[i]["Data"].get("ChildIds") or H[i]["Data"]["ContainerHierarchy"].get("ChildIds"))}
    media(sorted({c["SourceId"] for t in tracks for c in H[int(t)]["Data"]["Playlist"]}))
    segs = [segment(H, i) for i in ids]; body = segs[loop:]; plan = segs[:loop] + body; starts = []; cur = plan[0][1]
    for a, en, ex in plan: starts.append(cur - en); cur += ex - en          # an entry cue lies on the exit cue before it
    first = starts[loop] + segs[loop][1]; period = cur - first; tail = max(max(s + len(a) for (a, *_), s in zip(plan, starts)) - cur, 0) + 1
    total = cur + tail; mix = np.zeros((total, 2), np.float32)
    def put(a, at):
        lo, hi = max(0, at), min(total, at + len(a))
        if hi > lo: mix[lo:hi] += a[lo - at:hi - at]
    for (a, *_), s in zip(plan, starts): put(a, s)
    for (a, *_), s in zip(body, starts[loop:]): put(a, s + period)
    ls, le = first + tail, first + tail + period; quiet = max(0, int(np.argmax(np.abs(mix).max(1) > 0.002)) - RATE // 50); quiet = min(quiet, ls)
    mix = mix[quiet:le]; ls -= quiet; le -= quiet                          # no silent run-up before the first note
    a, b = mix[ls - RATE // 2:ls].ravel(), mix[le - RATE // 2:le].ravel(); seam = float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))   # 1.0: the half second before the jump equals the one before its target
    rms = 20 * math.log10(float(np.sqrt((mix[ls:le] ** 2).mean()))); g = LEVEL - rms; peak = 20 * math.log10(float(np.abs(mix).max()) * 10 ** (g / 20)); g -= max(0.0, peak + 0.5)
    mix *= 10 ** (g / 20)
    with wave.open(str(target), "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(RATE); w.writeframes((mix * 32767).astype("<i2").tobytes())
    return dict(event="Play_Music_" + name, state=state or "Start", segments=ids, loop_start=ls, loop_end=le - 1, gain_db=round(g, 1), source_rms_db=round(rms, 1), seam=round(seam, 3))
