"""Lords of the Fallen creature sounds -> extracted/lotf/audio/<key>/ (audio.json + wav), in the DLL's own pack format (src/lab/audio.cpp).

    tools/.venv/Scripts/python.exe tools/lotf/lotf_audio.py key ...

The game's animations carry sound notifies (AkAudioEvent + time) on the montage or on the sequence itself; an event is resolved through its
own Wwise hierarchy: layers play together, a random container picks one file per play, volumes add up from the sound to its mixers.
Creatures whose clips name no swing sound get their folder's whoosh / attack-voice events at the first hit (marked "ours" in audio.json)."""
import json, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from lotf_extract import OUT, ROOT, roster
from build_lotf_enemy import windows
J = OUT / "json"; WEM = OUT / "wem"; WAV = OUT / "wav"; EXP = Path(__file__).resolve().parent / "LotfExport"
FOLDER = dict(bellman="BellBoy", visage="UmbralTank", hallowedbrother="HallowedBrother", umbralassassin="UmbralChaser|UmbralAssassin|Assassin_Umbral", plagueknight="PlagueKnight", rhogarhound="RhogarHound", brotherknight="BrotherKnight",
              marauder="Marauder", axesthrall="AxesThrall", venatorix="Venatorix", putrid="Putrid", radiantwitch="RadiantWitch", charredspirit="CharredSpirit", umbralmama="UmbralMama|Umbral_Mama", strider="Strider",
              pieta="Pieta", spurned="FireGiant", tancred="Chastener", reinhold="Chastener", hushed="SwampKnight", lightreaper="LampHunter")

# events placed by hand, seconds from the clip's start (its blow lands at the attack's own area time); its animations carry no sound notifies
T_ = "Play_UmbralTank_"
HAND = {"visage": {"Headbutt": [(0.5, T_ + "HeadButtLoad"), (1.85, T_ + "HeadButtRelease"), (2.02, T_ + "LandingDust")], "JumpHeadbutt": [(0.3, T_ + "HeadButtLoad"), (0.95, T_ + "Jump"), (1.6, T_ + "HeadButtRelease"), (1.63, T_ + "Landing")],
    **{n: [(0.9, T_ + "Jump"), (t, T_ + "Landing"), (t, T_ + "LandingDust")] for n, t in (("JumpForward", 1.92), ("JumpOnSpot", 1.81), ("JumpBackward", 1.67))},
    "ChargeAttack_start": [(0.1, "Play_VO_UmbralTank_Aggro"), (0.9, T_ + "Hands_Floor"), (1.5, T_ + "FSCharge")], "ChargeAttack_loop": [(t, T_ + "FSCharge") for t in (0.1, 0.65, 1.2, 1.75)] + [(0.05, T_ + "Rattle")], "ChargeAttack_end": [(0.25, T_ + "Landing"), (0.3, T_ + "LandingDust")],
    "OpenShell": [(0.75, T_ + "OpenUp"), (0.8, "Play_VO_UmbralTank_OpenUp")], "CloseShell": [(1.6, T_ + "CloseShell")], "DirectProjectileSpit": [(0.6, "Play_VO_UmbralTank_Peek_ShockwaveProjectiles"), (1.55, T_ + "Projectile_Launch")],
    "RageClumps_Spawn": [(0.5, T_ + "MultiProjectiles_Charge")] + [(t, T_ + "MultiProjectiles_Launch") for t in (2.0, 2.55)],
    "PeakOpenShockwave": [(0.4, T_ + "OpenUp"), (0.5, "Play_VO_UmbralTank_OpenUp"), (2.6, T_ + "Peek_ShockwaveActivation"), (3.18, T_ + "Shockwave")]}}
LEVEL = -29.0   # median loudness (dB RMS with the volume applied) of a creature's cues, where the MHW / RoR2 / Valheim packs sit after their source gain

def rms(p):
    import wave, numpy as np
    with wave.open(str(p)) as w: d = np.frombuffer(w.readframes(min(w.getnframes(), w.getframerate() * 6)), "<i2").astype(float) / 32768
    d = d[np.abs(d) > 1e-4]; return 20 * float(np.log10(np.sqrt((d ** 2).mean()))) if len(d) > 500 else -60.0

def dotnet(*a):
    r = subprocess.run(["dotnet", "bin/Release/net10.0/LotfExport.dll", *map(str, a)], cwd=EXP, capture_output=True, text=True, encoding="utf8", errors="replace"); return [l for l in r.stdout.splitlines() if not l.startswith("[")]

def index():
    """event name -> package path (without extension)"""
    out = {}
    for l in (OUT / "index.tsv").read_text(encoding="utf8").splitlines():
        m = re.search(r"Content/(Audio/Wwise/Events/.*/([^/]+))\.uasset", l.split("\t")[0])
        if m: out.setdefault(m[2], m[1])
    return out

def notifies(d):
    """[(time, event name, chance)] of a montage's or sequence's own sound notifies"""
    by = {e["Name"]: e for e in d}; root = next((e for e in d if e["Type"] in ("AnimMontage", "AnimSequence")), None); out = []
    for n in (root or {}).get("Properties", {}).get("Notifies", []):
        e = by.get((n.get("Notify") or {}).get("ObjectName", "").split(":")[-1].rstrip("'").split(".")[-1]); x = re.search(r"AkAudioEvent'([^']+)'", json.dumps((e or {}).get("Properties", {})))
        if x: out.append((max(0.0, n["LinkValue"]), x[1], n.get("NotifyTriggerChance", 1.0)))
    return root, out

def resolve(name, idx):
    """event -> layers [(files, volume dB)]; every layer plays, one of its files each time"""
    p = J / (idx[name] + ".json")
    if not p.exists(): return []
    d = next((e for e in json.loads(p.read_text(encoding="utf8")) if e["Type"] == "AkAudioEventData"), None)
    if not d or "Data" not in d: return []
    H = {int(h["Id"]): h for h in d["Data"]["Hierarchies"]}
    def bundle(h): return h["Data"].get("PropBundle") or (h["Data"].get("BaseParams") or {}).get("PropBundle") or {}
    def vol(h): return sum(float(x["Value"]) for x in bundle(h).get("Props", []) if x["Id"] in (0, "Volume"))
    def up(i):   # the containers and mixers above it, as far as the bank holds them
        t, n = 0.0, 0
        while i in H and n < 12: t += vol(H[i]); i = int((H[i]["Data"].get("BaseParams") or {}).get("DirectParentId") or 0); n += 1
        return t
    kids = {}
    for i, h in H.items():
        q = (h["Data"].get("BaseParams") or {}).get("DirectParentId") if isinstance(h["Data"], dict) else None
        if q: kids.setdefault(int(q), []).append(i)
    def leaves(i):
        h = H.get(i)
        if not h: return []
        if h["Type"].startswith("Sound"):
            s = h["Data"].get("Source", {}).get("SourceId"); return [([str(s)], up(i))] if s else []
        sub = [leaves(k) for k in kids.get(i, [])]; sub = [x for x in sub if x]
        if not sub: return []
        if re.search("Random|Sequence|Switch", h["Type"]): return [(sorted({f for x in sub for f in x[0][0]}), max(x[0][1] for x in sub))]
        return [y for x in sub for y in x]
    out = []
    for h in H.values():
        if h["Type"] == "EventAction" and h["Data"].get("EventActionType") == "Play": out += [(f, v + vol(h)) for f, v in leaves(int(h["Data"]["ReferencedId"]))]
    return out[:4]

def times(u, clip):
    """clip-time sound notifies of every montage / sequence that plays this animation"""
    folders = [J / u["mesh"].rsplit("/", 1)[0]]; out = []
    for a in u["attacks"]:   # hand-written creatures borrow another folder's montages
        if a.get("montage"): folders += [p.parent for p in J.rglob(a["montage"] + ".json") if p.parent not in folders]
    return [x for f in folders for x in in_folder(f, clip)]

def in_folder(folder, clip):
    out = []
    if not hasattr(times, "cache"): times.cache = {}
    if folder not in times.cache:
        c = times.cache[folder] = []
        for p in folder.rglob("AS_*.json") if any(folder.rglob("AS_*.json")) else folder.rglob("*.json"):
            try: root, n = notifies(json.loads(p.read_text(encoding="utf8")))
            except ValueError: continue
            if root and n: c.append((p.stem, root, n))
    for stem, root, n in times.cache[folder]:
        if root["Type"] == "AnimSequence":
            if stem == clip["anim"]: out += [(t, e, c) for t, e, c in n]
            continue
        segs = [s for tr in root["Properties"].get("SlotAnimTracks", [])[:1] for s in tr["AnimTrack"]["AnimSegments"]]
        ref = lambda s: re.sub(r".*'([^':.]+).*", r"\1", (s.get("AnimReference") or {}).get("ObjectName", ""))
        same = [s for s in segs if ref(s) == clip["anim"]]
        if not same: continue
        if not clip.get("segs"): out += [((t - s["StartPos"]) * s["AnimPlayRate"] + s["AnimStartTime"], e, c) for t, e, c in n for s in same[:1]]
        else: out += [(t - same[0]["StartPos"], e, c) for t, e, c in n]
    return out

def main(keys):
    R = roster(); idx = index(); plan = {}; want = set()
    for k in keys:
        u = R[k]; clips = {}; ln = json.loads((OUT / "raw" / k / "anims.json").read_text()); dur = lambda c: sum(x[2] for x in c["segs"]) if c.get("segs") else ln[c["anim"]]["length"]
        for name, c in u["clips"].items():
            seen = []
            for t, e, ch in sorted(times(u, c)):
                if e.startswith("Play_") and e in idx and 0 <= t < dur(c) and not any(x[1] == e and abs(x[0] - t) < 0.06 for x in seen): seen.append((t, e, ch, None))
            clips[c["id"]] = seen + [(t, e, 1.0, "ours") for t, e in HAND.get(k, {}).get(name, [])]
        mine = sorted(e for e in idx if e.startswith("Play_") and re.search(rf"/({FOLDER[k]})", idx[e]) and not re.search("Loop|Cine|Mounted|MainMenu", e) and "NPC_VO" not in idx[e] and not re.search({"tancred": "Chastener_?B", "reinhold": "Chastener_?A"}.get(k, "^$"), e))
        whoosh = [e for e in mine if re.search("Whoosh|Swing", e)]; voice = [e for e in mine if re.search("VO.*(Attack|Effort|Combat)", e)]; hurt = [e for e in mine if re.search("VO.*(Pain|Hurt|Hit|Damage|Impact)", e)]; die = [e for e in mine if re.search("Death|Die|Dying", e)]
        for a in u["attacks"]:
            cid = u["clips"][a["clip"]]["id"]; s = clips[cid]; hits = [h["t"][0] for h in a.get("hits", [])] or ([w[0] for w in windows(a["montage"], u["damage_table"])] if a.get("montage") else [a["area"]["time"]] if a.get("area") else sorted({round(x["at"], 2) for x in a.get("spawns", []) if x["kind"] != "fx"})[:3])
            for h in hits:
                if whoosh and not any(abs(t - h) < 0.5 for t, *_ in s): s.append((max(0.0, h - 0.12), whoosh[len(whoosh) // 2 if a.get("cooldown", 6) < 9 else -1], 1.0, "ours"))
            if hits and voice and not any(re.search("VO", x[1]) for x in s): s.append((max(0.0, hits[0] - 0.35), voice[cid % len(voice)], 0.6, "ours"))
        for n, pool in (("StaggerF", hurt), ("StaggerB", hurt), ("StaggerL", hurt), ("StaggerR", hurt), ("Stunned", hurt), ("Death", die or hurt)):
            if n in u["clips"] and pool and not clips[u["clips"][n]["id"]]: clips[u["clips"][n]["id"]].append((0.05, pool[len(n) % len(pool)], 1.0, "ours"))
        plan[k] = (clips, dict(events=len(mine), whoosh=len(whoosh), voice=len(voice), hurt=len(hurt), death=len(die))); want |= {x[1] for v in clips.values() for x in v}
    miss = sorted(e for e in want if not (J / (idx[e] + ".json")).exists())
    for i in range(0, len(miss), 150): print("events:", dotnet("json", "/(" + "|".join(map(re.escape, miss[i:i + 150])) + r")\.uasset$")[-1:])
    layers = {e: resolve(e, idx) for e in want}; ids = {f for v in layers.values() for fs, _ in v for f in fs}
    WEM.mkdir(exist_ok=True); WAV.mkdir(exist_ok=True); need = sorted(i for i in ids if not (WEM / f"{i}.wem").exists())
    if need: lst = OUT / f"wem_ids_{'_'.join(keys)[:80]}.txt"; lst.write_text("\n".join(need)); print(*dotnet("wem", lst, WEM)[-4:], sep="\n"); lst.unlink()   # one list per run: runs may overlap
    def dec(i):
        if not (WAV / f"{i}.wav").exists() and (WEM / f"{i}.wem").exists(): subprocess.run([str(ROOT / "tools/vgmstream/vgmstream-cli.exe"), "-i", "-o", str(WAV / f"{i}.wav"), str(WEM / f"{i}.wem")], capture_output=True)
    with ThreadPoolExecutor(6) as pool: list(pool.map(dec, sorted(ids)))
    for k, (clips, info) in plan.items():
        out = OUT / "audio" / k; out.mkdir(parents=True, exist_ok=True); used = set(); C = {}; silent = {}
        for f in out.glob("*"): f.unlink()   # only this tool writes here
        for cid, s in clips.items():
            for t, e, ch, by in s:
                good = [([f for f in fs if (WAV / f"{f}.wav").exists()], v) for fs, v in layers[e]]; good = [(fs[:8], v) for fs, v in good if fs]
                if not good: silent[e] = silent.get(e, 0) + 1
                for fs, v in good:
                    C.setdefault(str(cid), []).append({"t": round(t, 4), "event": e, "files": [f"{f}.wav" for f in fs], "volume": 1.0, "db": v, **({"chance": round(ch, 2)} if ch < 1 else {}), **({"basis": "ours"} if by else {})}); used |= set(fs)
        import statistics
        lv = {f: rms(WAV / f"{f}.wav") for f in used}; cues = [x for c in C.values() for x in c]
        gain = 10 ** (max(-14.0, min(18.0, LEVEL - statistics.median(lv[x["files"][0][:-4]] + x["db"] for x in cues))) / 20) if cues else 1.0
        for x in cues: loud = 10 ** ((-13.0 - lv[x["files"][0][:-4]]) / 20); x["volume"] = round(max(0.02, min(10 ** (x.pop("db") / 20) * gain, loud, 3.0)), 3)   # no cue above -13 dB
        for f in used: (out / f"{f}.wav").write_bytes((WAV / f"{f}.wav").read_bytes())
        (out / "audio.json").write_text(json.dumps({"model": R[k]["dst"], "game": "Lords of the Fallen", "clips": C, "unresolved": silent}, indent=1))
        atk = [str(R[k]["clips"][a["clip"]]["id"]) for a in R[k]["attacks"]]
        print(f"{k}: {len(C)} clips with sound ({sum(a in C for a in atk)}/{len(atk)} attacks), {sum(len(x) for x in C.values())} cues, {len(used)} files {sum((WAV / (f + '.wav')).stat().st_size for f in used) >> 20} MB, {info}, gain {gain:.2f}, unresolved {silent}")

if __name__ == "__main__": main(sys.argv[1:] or list(FOLDER))
