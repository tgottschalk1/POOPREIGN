"""Valheim sounds for one creature: the effect lists the game plays (Character hit / death, MonsterAI alerted / idle,
FootStep step effects, the weapon items' start / trigger / hit effects, projectile hit effects) resolved to their ZSFX
audio clips (pitch / volume ranges as the ZSFX), decoded to WAV for the Boss Lab audio module (mod/audio/<dst>/).

    from vh_audio import build
    sounds = build(cfg, clips_meta, clip_ids, attacks)   # -> {"hurt": {"files": [...], "volume": .5, "pitch": [.9, 1]}, ...}

Clip-timed sounds go into audio.json "clips" (played by lab::audio as the clip runs): footsteps at the locomotion
clips' foot plants (vh_extract "steps"), an attack's start effect at its clip start and trigger effect at its hit.
Controller sounds (hurt, death, alert, idle, hit, projectile impacts) are "samples" the valheim controller plays.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vh_unity as vu  # noqa: E402
import vh_items  # noqa: E402
from vh_env import ROOT  # noqa: E402

STEP_MATERIALS = (4, 1, 0x80, 0x40)  # Stone, Default, GenericGround, Grass: the Sparring Grounds' floor
STEP_MOTIONS = {"walk": (0x40, 1), "run": (2, 1)}  # Walk / Jog, Run / Jog


def _deref(owner, ptr, env):
    if not ptr or not ptr.get("m_PathID"):
        return None
    af = owner.assets_file
    if ptr["m_FileID"] == 0:
        obj = af.objects.get(ptr["m_PathID"])
    else:
        ext = af.externals[ptr["m_FileID"] - 1].path.rsplit("/", 1)[-1].lower()
        target = next((f for n, f in env.cabs.items() if n.lower() == ext), None)
        obj = target.objects.get(ptr["m_PathID"]) if target else None
    return obj


class Sounds:
    def __init__(self, env, out):
        self.env, self.out, self.written = env, out, {}

    def zsfx(self, go):
        """[(files, volume, pitch)] of every ZSFX under a prefab."""
        found = []
        for node, _ in vu.walk(go):
            z = vu.script_reader(node, "ZSFX")
            if z is None:
                continue
            t = z.read_typetree()
            files = []
            for cp in t.get("m_audioClips", []):
                obj = _deref(z, cp, self.env)
                if obj is None:
                    continue
                clip = obj.read()
                name = f"{clip.m_Name}.wav"
                if name not in self.written:
                    try:
                        data = next(iter(clip.samples.values()))
                    except Exception as e:  # noqa: BLE001
                        print(f"WARNING audio {clip.m_Name}: {e}", flush=True)
                        continue
                    (self.out / name).write_bytes(data)
                    self.written[name] = True
                files.append(name)
            if files:
                vol = (float(t.get("m_minVol", 1)) + float(t.get("m_maxVol", 1))) / 2
                found.append((files, vol, [round(float(t.get("m_minPitch", 1)), 3), round(float(t.get("m_maxPitch", 1)), 3)]))
        return found

    def effect_list(self, owner, effects):
        """An EffectList's sounds as one role: the first ZSFX found across its enabled prefabs."""
        for e in (effects or {}).get("m_effectPrefabs", []):
            if not e.get("m_enabled", 1):
                continue
            obj = _deref(owner, e.get("m_prefab"), self.env)
            if obj is None:
                continue
            found = self.zsfx(obj.read())
            if found:
                files, vol, pitch = found[0]
                return {"files": files, "volume": round(vol, 3), "pitch": pitch}
        return None


def build(cfg, clips_meta, clip_ids, attacks):
    dst = cfg["dst"]
    out = ROOT / "mod/audio" / dst
    out.mkdir(parents=True, exist_ok=True)
    env = vu.load_for(cfg["prefab"])
    root = vu.prefab(env, cfg["prefab"])
    snd = Sounds(env, out)
    roles = {}
    hum = vu.script_reader(root, "Humanoid") or vu.script_reader(root, "Character")
    ai = vu.script_reader(root, "MonsterAI") or vu.script_reader(root, "AnimalAI")
    if hum is not None:
        t = hum.read_typetree()
        for role, field in (("hurt", "m_hitEffects"), ("death", "m_deathEffects")):
            r = snd.effect_list(hum, t.get(field))
            if r:
                roles[role] = r
    if ai is not None:
        t = ai.read_typetree()
        for role, field in (("alert", "m_alertedEffects"), ("idle", "m_idleSound")):
            r = snd.effect_list(ai, t.get(field))
            if r:
                roles[role] = r
    # FootStep: the walk / run step effect on the arena's materials
    for node, _ in vu.walk(root):
        fs = vu.script_reader(node, "FootStep")
        if fs is None:
            continue
        effects = fs.read_typetree().get("m_effects", [])
        for role, motions in STEP_MOTIONS.items():
            pick = None
            for mat in STEP_MATERIALS:
                for motion in motions:
                    pick = pick or next((e for e in effects if e["m_motionType"] & motion and e["m_material"] & mat), None)
            if pick:
                for p in pick.get("m_effectPrefabs", []):
                    obj = _deref(fs, p, env)
                    found = snd.zsfx(obj.read()) if obj is not None else []
                    if found:
                        roles[f"step_{role}"] = {"files": found[0][0], "volume": round(found[0][1], 3), "pitch": found[0][2]}
                        break
        break
    # weapon items: start (clip start), trigger (at the hit event), hit (when it lands); projectile hit effects
    items = {}
    if hum is not None:
        t = hum.read_typetree()
        ptrs = list(t.get("m_defaultItems", [])) + list(t.get("m_randomWeapon", [])) + [p for s in t.get("m_randomSets", []) for p in s["m_items"]]
        for ptr in ptrs:
            go = vh_items.deref_go(hum, ptr)
            idr = vu.script_reader(go, "ItemDrop") if go is not None else None
            if idr is not None:
                items[go.m_Name] = idr
    for a in attacks:
        idr = items.get(a["name"])
        if idr is None:
            continue
        sh = idr.read_typetree()["m_itemData"]["m_shared"]
        for part, field in (("start", "m_startEffect"), ("trigger", "m_triggerEffect"), ("hit", "m_hitEffect")):
            r = snd.effect_list(idr, sh.get(field))
            if r:
                roles[f"{a['name']}_{part}"] = r
        if a.get("kind") == "projectile":
            proj = sh.get("m_attack", {}).get("m_attackProjectile")
            pgo = vh_items.deref_go(idr, proj) if proj and proj.get("m_PathID") else None
            pr = vu.script_reader(pgo, "Projectile") if pgo is not None else None
            if pr is not None:
                r = snd.effect_list(pr, pr.read_typetree().get("m_hitEffects"))
                if r:
                    roles[f"{a['projectile']['impact']}_hit"] = r
    # clip-timed sounds
    clips = {}
    for name, cid in clip_ids.items():
        meta = clips_meta.get(cid) or clips_meta.get(str(cid))
        events = []
        if meta and meta.get("steps"):
            step = roles.get("step_run" if name in ("Loco Run", cfg.get("loco", {}).get("run")) else "step_walk") or roles.get("step_walk")
            if step:
                events += [{"t": round(t, 3), "event": "step", "files": step["files"], "volume": step["volume"]} for t in meta["steps"]]
        for a in attacks:
            if a["clip"] != name:
                continue
            for part, t in (("start", 0.0), ("trigger", a["hit_time"])):
                r = roles.get(f"{a['name']}_{part}")
                if r:
                    events.append({"t": round(t, 3), "event": f"{a['name']}_{part}", "files": r["files"], "volume": r["volume"]})
        if events:
            clips[str(cid)] = sorted(events, key=lambda e: e["t"])
    samples = sorted({f for r in roles.values() for f in r["files"]})
    (out / "audio.json").write_text(json.dumps({"model": dst, "game": "Valheim", "clips": clips, "samples": samples, "events": roles}, indent=1))
    print(f"audio {dst}: {len(samples)} samples, roles {sorted(roles)}", flush=True)
    return roles
