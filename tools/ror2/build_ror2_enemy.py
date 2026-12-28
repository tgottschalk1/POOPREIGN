"""Build (and optionally install) one Risk of Rain 2 character from data/ror2_roster.json as a native Nightreign enemy.

    tools/.venv/Scripts/python.exe tools/ror2/build_ror2_enemy.py <key> [--install] [--extract]

Sources: extracted/ror2/<key>/ (ror2_extract.py: model, skeleton, Havok clips, controller, gameplay data).
Nightreign side (same verified tools as the Sekiro roster): donor chrbnd/behbnd clone, NrTool unity-model (FLVER +
texbnd), nr-skeleton, native physics preview, nr-anims + pack-anims, tae-json (attack/projectile events from native
template payloads), tae-native-states (critical protocols), nr-rig-retarget, nr-graph-remap (native roles + forced
request slots). AI table from the character's AISkillDrivers (RoR2's own data-driven AI) and entity states; param rows
(NpcParam/think/BehaviorParam/AtkParam_Npc/Bullet/ThrowParam) from CharacterBody stats and state damage
coefficients. Installs mod/chr/<dst>*, bosses/RiskOfRain2/<Folder>/ and extracted/sekiro/roster_specs/<dst>.json
(appended by build_sekiro_regulation.py with every other import).
"""
import argparse
import copy
from datetime import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaling.profile import pipeline_profile
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import build_sekiro_enemy as sek  # noqa: E402  (Build runner, donors, donor_lengths)
import sekiro_params  # noqa: E402  (receiver rows, visual donors, bullet search row)
import ror2_states  # noqa: E402
import ror2_audio  # noqa: E402
import ror2_controller  # noqa: E402
import ror2_fxr  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = sek.TOOL
SRC = ROOT / "extracted/ror2"
LEVEL = pipeline_profile("ror2")["source_level"]
HP_SCALE = pipeline_profile("ror2")["hp_by_kind"]
ATK_BASE = 600000000
ELEMENT_WORDS = [(("fireball", "flame", "magma", "lava", "meteor", "solar", "burn", "ignite", "incinerat"), "fire"),
                 (("lightning", "electric", "thunder", "spark", "zap"), "lightning"),
                 (("void", "lunar", "wisp", "ember", "nova", "laser", "orb", "beam", "spike", "glass"), "magic")]


def roster():
    return json.loads((ROOT / "data/ror2_roster.json").read_text())["models"]


def world_scale():
    """Global RoR2 -> Nightreign size factor (roster world_scale): the extractor scales the geometry, every gameplay
    distance/speed here scales with it (AI ranges, move speed, capsules, projectiles, blasts, effects)."""
    return float(json.loads((ROOT / "data/ror2_roster.json").read_text()).get("world_scale", 1.0))


def capsule_of(cfg, gameplay, unit):
    """Body capsule in Nightreign metres (RoR2 CapsuleCollider or a reviewed roster capsule, both RoR2 metres)."""
    cap = cfg.get("capsule") or gameplay.get("capsule") or {"radius": 0.5, "height": 1.8}
    k = unit * cfg.get("capsule_scale", 1.0)
    # Floor: a capsule much thinner / shorter than the player's (Beetle 0.15 x 0.3 m) was stood on and pressed into the
    # floor by the player's controller; native small enemies keep >= 0.3 m.
    radius = max(0.3, float(cap["radius"]) * k)
    return {"radius": round(radius, 3), "height": round(max(0.9, 2.2 * radius, float(cap["height"]) * k), 3)}


def stat(stats, name):
    if name == "Damage" and stats.get("override_damage"):
        return stats["override_damage"]
    return (stats.get(f"base{name}") or 0) + (stats.get(f"level{name}") or 0) * (LEVEL - 1)


# ---------------------------------------------------------------------------------------------- clips & roles

class Clips:
    def __init__(self, src):
        self.meta = {int(k): v for k, v in json.loads((src / "clips.json").read_text()).items()}
        # Unity's source duration can end between sampled frames. All schedules
        # use the duration of the encoded clip that Nightreign actually plays.
        for clip in json.loads((src / "clips/manifest.json").read_text())["clips"]:
            if clip["anim_id"] in self.meta:
                self.meta[clip["anim_id"]]["duration"] = clip["duration"]
        self.controller = json.loads((src / "controller.json").read_text())
        self.by_state = {}
        for layer in self.controller["layers"]:
            for st in layer["states"]:
                ids = [i for i in st.get("clip_ids", []) if i is not None]
                if ids:
                    self.by_state.setdefault(st["name"], []).append((layer["name"], ids, st))

    def state(self, name, layer=None):
        """Best clip id for an animator state name (blend trees: the Forward clip)."""
        for lname, ids, st in self.by_state.get(name, []):
            if layer and lname != layer:
                continue
            fwd = [i for i in ids if "forward" in self.meta[i]["name"].lower()]
            return (fwd or ids)[0]
        if layer:
            return self.state(name)
        return None

    def find(self, *names, layers=("Body",)):
        for n in names:
            for layer in (*layers, None):
                c = self.state(n, layer)
                if c is not None:
                    return c
        low = {k.lower(): k for k in self.by_state}
        for n in names:
            for k_low, k in low.items():
                if n.lower() in k_low:
                    c = self.state(k)
                    if c is not None:
                        return c
        return None

    def duration(self, clip):
        return self.meta[clip]["duration"]


def locomotion(clips, cfg):
    over = {k: (clips.find(v) if isinstance(v, str) else v) for k, v in cfg.get("loco", {}).items()}  # state names allowed
    idle = over.get("idle") or clips.find("Idle", "IdleLoop", "Idle, Single", "Hover", "FlyIdle")
    walk = over.get("walk") or clips.find("Walk", "Run", "Locomotion", "Move", "Fly", "Movement", "WalkForward") or idle
    run = over.get("run") or clips.find("Sprint", "Run", "Walk", "Fly") or walk
    death = over.get("death") or clips.find("Death", "DeathA", "Die", "Death1") or idle
    hurt = over.get("hurt") or clips.find("Hurt", "Hurt1", "Flinch1", "Flinch", "LightImpact", "Stun", "Hit", layers=("Body", "Flinch", "Impact")) or idle
    stun = over.get("stun") or clips.find("Stun", "StunLoop", "Hurt2", "Hurt", layers=("Body", "Flinch")) or hurt
    spawn = over.get("spawn") or clips.find("Spawn", "Spawn1", "SpawnState")
    # A single-frame "run" (Stone Titan's Run state is its idle pose) never replaces a real walk cycle, and vice versa.
    if walk is not None and run is not None and "run" not in over and clips.duration(run) < 0.1 <= clips.duration(walk):
        run = walk
    if walk is not None and run is not None and "walk" not in over and clips.duration(walk) < 0.1 <= clips.duration(run):
        walk = run
    # a body without a movement cycle (Vagrant, Jellyfish: one idle frame + additive sway layers) travels on its
    # breathing idle, not on a frozen frame ("no animation" in the 2026-10-12 test)
    breathing = next((cid for cid, m in clips.meta.items() if m.get("name") == "Idle (breathing)"), None)
    if breathing is not None:
        if "walk" not in over and (walk is None or clips.duration(walk) < 0.1 or walk == idle):
            walk = breathing
        if "run" not in over and (run is None or clips.duration(run) < 0.1):
            run = walk
    return {"idle": idle, "walk": walk, "run": run, "death": death, "hurt": hurt, "stun": stun, "spawn": spawn}


def measured_idle(key, clips, fallback):
    """The base-layer clip the original plays while standing (RoR2 reference lab), when it has been captured and is a
    looping clip of this character; else the heuristic pick (which chose Mithrix's one-pose logbook idle)."""
    ref = ROOT / "data" / "reference" / "ror2" / f"{key}.json"
    if not ref.exists():
        return fallback
    scenarios = json.loads(ref.read_text(encoding="utf-8")).get("scenarios", {})
    tops = {(sc["movement"].get("idle_clips") or [None])[0] for sc in scenarios.values()}
    if len(tops) != 1 or None in tops:
        return fallback  # not unanimous: keep the heuristic pick
    name = tops.pop()
    if any(w in name.lower() for w in ("run", "walk", "sprint", "move", "rm", "fire", "attack", "spawn")):
        return fallback  # a locomotion / action clip caught between frames is not an idle
    for cid, meta in clips.meta.items():
        if meta.get("name") == name and meta.get("loop") and meta.get("duration", 0) > 0.3:
            if cid != fallback:
                print(f"idle: {clips.meta.get(fallback, {}).get('name')} -> {name} (measured in RoR2)")
            return cid
    return fallback


def roles(loco, size, crit):
    # Native receivers copy their protocol events (jump tables: Death State, stagger) onto the clip they map to. A
    # character without its own death / stun clip falls back to its idle or locomotion - those must never receive
    # them: Mithrix's idle carried the critical-death "Death State" jump table and froze him whenever it played
    # (Boss Lab trace 2026-10-11).
    plain = {loco["idle"], loco["walk"], loco["run"], None}
    death = loco["death"] if loco["death"] not in plain else None
    stun = loco["stun"] if loco["stun"] not in plain else None
    loco = {**loco, "death": death, "stun": stun}
    r = {"0": loco["idle"], "20": loco["idle"], "2000": loco["walk"], "2001": loco["walk"], "2002": loco["walk"], "2003": loco["walk"],
         "2300": loco["walk"], "2100": loco["run"], "6001": loco["walk"],
         **{k: loco["idle"] for k in ("5000", "5001", "5002", "5003", "5010", "5011", "5012", "5013")},
         "10000": loco["death"], "10001": loco["death"]}
    for k in ("8030", "8031", "8032", "8033", "8140", "8141", "8142", "8143"):
        r[k] = loco["hurt"]
    states = []
    receivers = {}
    if size == "human" and crit != "none":
        receivers = {"8500": loco["stun"], "8501": loco["stun"], "8700": loco["stun"],
                     "11010": loco["stun"], "11060": loco["stun"], "11011": loco["death"], "11061": loco["death"],
                     "11012": loco["death"], "11062": loco["death"]}
        if crit == "backstab":
            receivers.update({"11000": loco["stun"], "11070": loco["stun"], "11001": loco["death"], "11071": loco["death"]})
    elif size == "large":
        receivers = {"8700": loco["stun"], "11050": loco["stun"], "11060": loco["stun"], "11051": loco["death"], "11061": loco["death"]}
    receivers = {k: v for k, v in receivers.items() if v is not None}
    r.update(receivers)
    used = set()
    for native, clip in receivers.items():
        if clip not in used:
            used.add(clip)
            states.append({"animation": clip, "native_animation": int(native)})
    return {k: {"to": v, "role": "Risk of Rain 2 clip"} for k, v in r.items() if v is not None}, states


# ---------------------------------------------------------------------------------------------- attacks / AI

SLOTS = {0: "primary", 1: "secondary", 2: "utility", 3: "special"}


INTERVAL_FIELDS = ("baseFireInterval", "fireInterval", "baseTimeBetweenShots", "timeBetweenShots", "baseRefireInterval")
DURATION_FIELDS = ("baseFlamethrowerDuration", "flamethrowerDuration", "baseBeamDuration", "beamDuration", "baseFiringDuration")
SPREAD_FIELDS = ("totalYawSpread", "projectileYawSpread", "spreadYaw", "waveProjectileArc", "rangeSpreadDegrees", "yawSpread")


def skill_slot(s):
    fam = (s.get("family") or "").lower()
    for slot in ("primary", "secondary", "utility", "special"):
        if slot in fam:
            return slot
    return s.get("slot")


# The bullets' own target search (Bullet.autoSearchNPCThinkID). Sekiro's row sees 40 m: the Voidling (spawns 40 m
# away), Grandparent and Beetle Queen shoot from further, their shots never found the player and flew straight
# ("only hit if I'm right up in its face", owner 2026-10-22). RoR2's AI ranges reach 100+ m; tall shooters fire down.
ROR2_SEARCH_THINK = 69990101
ROR2_SEARCH_ROW = {"param": "NpcThinkParam", "id": ROR2_SEARCH_THINK, "copy_from": sekiro_params.SEARCH_DONOR,
                   "name": "RoR2 bullet target search (long range)",
                   "set": {"eye_dist": 150, "eye_angX": 180, "eye_angY": 180, "searchEye_dist": 150, "searchEye_angY": 180,
                           "searchEye_angX": 180, "BattleStartDist": 150, "eye_BeginDist": 0, "eye_BackOffsetDist": 0}}


def plan_attacks(cfg, gameplay, clips, model, loco, key=None):
    """Every AISkillDriver that fires a skill -> attack head (+ chained steps), TAE events and damage sources.
    States that play several animator states (prep/loop/exit) become chained steps; continuous fire (flame breath,
    minigun) repeats its hit event at the source tick/fire interval; projectile fans use one multi-shot bullet."""
    stats = gameplay["stats"]
    damage = stat(stats, "Damage")
    configs = gameplay["configs"]
    dummy_names = model["dummy_names"]
    groups = {g["name"]: g for g in gameplay["hitbox_groups"]}
    skills = {}
    for s_ in gameplay["skills"]:
        if s_.get("defs") and skill_slot(s_):
            skills.setdefault(skill_slot(s_), s_)
    overrides = cfg.get("attack_overrides", {})
    attacks, events, sources, judge = {}, {}, [], [100]
    measured = ror2_controller.load_reference(key) if key else {}  # RoR2 reference lab, per entity state
    sounds, heads = [], []
    chains, fire_times, aliases, skill_defs = {}, {}, {}, {}
    clip_owners, state_clips, animation_aliases = {}, {}, set()
    next_alias = [max(clips.meta) + 1]

    def alias(c, animated=False):
        """Dedicated copy of clip c for a firing state without its own animation: its TAE events must not ride on
        the idle / locomotion clip (they would fire whenever the body idles)."""
        nid = next_alias[0]
        next_alias[0] += 1
        clips.meta[nid] = {**clips.meta[c], "name": clips.meta[c]["name"] + " (attack copy)", "events": []}
        aliases[nid] = c
        if animated:
            animation_aliases.add(nid)
        return nid

    def dummy_for(muzzles):
        for m in muzzles:
            if m in dummy_names:
                return dummy_names[m]
        return next(iter(dummy_names.values()), 100) if dummy_names else 100

    def new_judge():
        judge[0] += 1
        return judge[0]

    def num(f, names, default=None):
        for n in names:
            v = f.get(n)
            if isinstance(v, (int, float)) and v > 0:
                return float(v)
        return default

    emitted = set()  # (state, clip): TAE events live on the clip, shared by every attack that plays it
    by_slot = {}  # several drivers may use one skill (chase-and-bite near/far): one attack, merged distance range
    entries = []
    for rank, d in enumerate(gameplay["ai"]):
        slot = SLOTS.get(d["skillSlot"])
        if slot is not None and slot in skills:
            entries.append((rank, d, slot, skills[slot]["defs"][0]))
    # Skills RoR2 swaps in at runtime (Mithrix ult/lunar shards, False Son laser, Voidling vacuum): reviewed extras
    for k, extra in enumerate(cfg.get("extra_attacks", [])):
        d = {"customName": extra["state"].rsplit(".", 1)[-1], "skillSlot": 100 + k, "minDistance": extra.get("min", 0.0),
             "maxDistance": extra.get("max", 60.0), "minUserHealthFraction": extra.get("min_hp", float("-inf")),
             "maxUserHealthFraction": extra.get("below_hp", float("inf")), "weight": extra.get("weight")}
        entries.append((len(gameplay["ai"]) + k, d, f"extra{k}", {"state": extra["state"], "cooldown": extra.get("cooldown", 0)}))
    for rank, d, slot, sdef in entries:
        if slot in by_slot:
            head = by_slot[slot]
            heads.append((rank, head, d, sdef))
            attacks[head]["min"] = min(attacks[head]["min"], float(max(0.0, d["minDistance"])))
            attacks[head]["max"] = max(attacks[head]["max"], float(min(d["maxDistance"], 60.0)) if math.isfinite(d["maxDistance"]) else 60.0)
            continue
        if not sdef["state"]:
            continue
        sub = []   # (state info, clip, main?, hold seconds or None)
        last = None
        for st in ror2_states.analyze(sdef["state"], configs, depth=10)["steps"]:
            short = st["state"].rsplit(".", 1)[-1]
            ov = overrides.get(short, {})
            if ov.get("skip"):
                continue
            for k in ("kind", "fire_in"):
                if k in ov:
                    st[k] = ov[k]
            st["fields"].update(ov.get("fields", {}))
            st["muzzles"] = list(dict.fromkeys(([ov["muzzle"]] if ov.get("muzzle") else []) + st["muzzles"] +
                                               [l for l in st["literals"] if l in dummy_names]))
            st["override"] = ov
            ids = []
            if ov.get("anim_state"):  # reviewed clip for states whose motion is procedural in RoR2 (Magma Worm)
                st["anims"] = [(None, ov["anim_state"])]
            seen_names = set()
            for layer, name in st["anims"]:
                if name in ("BufferEmpty", "Empty", "Idle") or name in seen_names:
                    continue  # the same animator state on several layers (full body / additive / override) plays once
                seen_names.add(name)
                c = clips.state(name, layer)
                if c is not None and c not in ids:
                    ids.append(c)
            for field, value in st["fields"].items():  # entity-state sounds play when the state starts
                if isinstance(value, str) and value.startswith("Play_") and "exit" not in field.lower() and not field.lower().startswith(("end", "stop")) and not value.lower().endswith(("_end", "_winddown", "_stop")):
                    sounds.append((ids[0] if ids else (last or loco["idle"]), 0.0, value, 1.0))
            for es in cfg.get("extra_sounds", []):  # component-driven RoR2 sounds (roster): on the state's clip
                if es.get("state") == short and es.get("event"):
                    sounds.append((ids[0] if ids else (last or loco["idle"]), float(es.get("t", 0.0)), es["event"], float(es.get("volume", 1.0))))
            ms_ = measured.get(short) or {}
            tl = (ms_.get("clip_timeline") or {}).get("clips") or []
            if not ids and ror2_controller.projectile_waves(st["fields"]):
                # FireEyeBlast is an empty dispatcher in Voidling's animator.
                # Use its observed firing substate, not the previous wind-up.
                for _, name_ in tl:
                    if "windup" in name_.lower():
                        continue
                    cid = next((cid for cid, meta in clips.meta.items() if meta.get("name") == name_), None)
                    if cid is None:
                        continue
                    ids = [cid]
                    st["anims"] += [(layer, name) for name, options in clips.by_state.items()
                                    for layer, cids, _ in options if cid in cids]
                    break
            machine_ = sdef.get("machine") or "Body"
            if tl and machine_ == "Body" and ms_.get("duration_median"):
                # measured clip chain of the state (RoR2's animator transitions: enter -> windup -> slam): play it as
                # consecutive steps with the measured times; crossfade leftovers / locomotion at the start are dropped
                segs = []
                for i_, (t_, name_) in enumerate(tl):
                    end_ = tl[i_ + 1][0] if i_ + 1 < len(tl) else float(ms_["duration_median"])
                    c_ = next((cid for cid, m_ in clips.meta.items() if m_.get("name") == name_), None)
                    if c_ is None or end_ - t_ < 0.1 or any(w in name_.split("|")[-1].lower() for w in ("run", "walk", "idle", "spawn")):
                        continue
                    segs.append((t_, end_, c_))
                # the chain starts at the state's own animation; anything before it is the previous state's clip still
                # showing on the layer (Beetle Queen ChargeSpit began on the SummonEggs clip)
                declared = set(ids)
                while segs and segs[0][2] not in declared:
                    segs.pop(0)
                if len(segs) >= 2:
                    ids = [c_ for _, _, c_ in segs]
                    st["seg_durations"] = {c_: round(e_ - t_, 3) for t_, e_, c_ in segs}
                    hit = ms_.get("first_hit")
                    hit_seg = next(((t_, c_) for t_, e_, c_ in segs if hit is not None and t_ <= hit < e_), None)
                    if hit_seg:
                        ov = {**ov, "main": None}
                        st["measured_main"], st["measured_at"] = hit_seg[1], round(hit - hit_seg[0], 3)
                    if ov.get("slam_clip"):  # reviewed: fire on the clip phase that visually lands (Stone Titan fist: the spike rises on the slam)
                        slam = next((c_ for _, _, c_ in segs if ov["slam_clip"].lower() in clips.meta[c_]["name"].lower()), None)
                        if slam is not None:
                            ov = {**ov, "main": None}
                            st["measured_main"], st["measured_at"] = slam, float(ov.get("slam_at", 0.0))
            if not ids:
                hold = num(st["fields"], ("baseDuration", "duration"), 0) or float(ms_.get("duration_median") or 0)
                if st["kind"] is None and hold >= 0.4:      # wind-up without its own animation (charge laser, spin-up)
                    sub.append((st, last or loco["idle"], False, min(hold, 4.0)))
                elif st["kind"] is not None:
                    sub.append((st, alias(last or loco["idle"]), True, None))
                continue
            # Different states may play the same source animation, but their
            # damage/release events must never be merged into one native TAE.
            resolved = {}
            for c in ids:
                pair = (st["state"], c)
                if pair not in state_clips:
                    if c in clip_owners and clip_owners[c] != st["state"]:
                        state_clips[pair] = alias(c, animated=True)
                    else:
                        clip_owners[c] = st["state"]
                        state_clips[pair] = c
                resolved[c] = state_clips[pair]
            ids = [resolved[c] for c in ids]
            if st.get("seg_durations"):
                st["seg_durations"] = {resolved.get(c, c): d for c, d in st["seg_durations"].items()}
            if st.get("measured_main") in resolved:
                st["measured_main"] = resolved[st["measured_main"]]
            main = clips.state(ov["main"]) if ov.get("main") else st.get("measured_main")
            main = resolved.get(main, main)
            f_ = st["fields"]
            entry_, exit_ = num(f_, ("baseEntryDuration", "entryDuration")), num(f_, ("baseExitDuration", "exitDuration"))
            body_ = num(f_, DURATION_FIELDS)
            if len(ids) == 3 and entry_ and exit_ and body_ and not ov.get("main"):
                # RoR2's entry / main / exit states (Elder Lemurian Flamebreath: Prep 0.3 s, flames 1.3 s at
                # tickFrequency, Exit 1 s): each clip lasts its phase, the attack ticks from the main phase's start
                st["seg_durations"] = {ids[0]: round(entry_, 3), ids[1]: round(body_, 3), ids[2]: round(exit_, 3)}
                st["measured_main"], st["measured_at"] = ids[1], 0.0
                main = ids[1]
            if main is None and len(ids) > 1:
                main = next((c for c in ids if clips.meta[c]["name"].split("|")[-1].split(",")[0].lower() == short.lower()), None)
                if main is None:
                    main = next((c for c in ids if short.lower() in clips.meta[c]["name"].lower()), max(ids, key=clips.duration))
            elif main is None:
                main = ids[0]
            repeat = int(ov.get("repeat", 1))
            loop_span = None
            if "repeat" not in ov and st["kind"] is not None:  # sustained fire longer than its loop clip: replay the clip
                f_ = st["fields"]
                freq_ = num(f_, ("tickFrequency", "fireFrequency", "missileSpawnFrequency", "beamTickFrequency", "damageTickFrequency"))
                tick_ = ov.get("interval") or (1.0 / freq_ if freq_ else num(f_, INTERVAL_FIELDS))
                span_ = ov.get("duration") or num(f_, DURATION_FIELDS)
                if tick_ and span_ and span_ > clips.duration(main) * 1.2 and not ror2_controller.projectile_waves(f_):
                    loop_span = num(f_, ror2_controller.DURATION_FIELDS) or (st.get("seg_durations") or {}).get(main) or span_
                    # Bake the repeated pose into ONE state clip. Re-requesting
                    # a .13 s loop each tick adds frame delays and cannot carry
                    # attacks whose first event is later than that short loop.
                    st["loop_span"] = loop_span
            for c in ids:
                sub.append((st, c, c == main, None))
            for _ in range(repeat - 1):  # held fire (minigun, beams): replay the firing clip
                sub.append((st, main, True, None))
            last = ids[-1]
        if not sub:
            continue
        chains[slot] = sub
        skill_defs[slot] = sdef
        keys = []
        for i, (st, clip, is_main, hold) in enumerate(sub):
            key = f"9{rank:02d}{i:02d}0" if i == 0 else f"8{rank:02d}{i:02d}0"
            keys.append(key)
            attacks[key] = {"animation": clip, "min": 0, "max": 99}
            if hold is not None and hold < clips.duration(clip):
                attacks[key]["cancel_at"] = round(hold, 3)
            if is_main and st["override"].get("effects"):
                attacks[key]["effects"] = copy.deepcopy(st["override"]["effects"])
            if not is_main or st["kind"] is None or (st["state"], clip) in emitted:
                continue  # TAE events live on the clip: a replayed clip already carries them
            emitted.add((st["state"], clip))
            f, ov = st["fields"], st["override"]
            evs = events.setdefault(clip, [])
            dur = clips.duration(clip)
            meta = clips.meta[clip]
            window = None
            for p in st["hit_params"] + st.get("guess_params", []):
                if p in meta["windows"]:
                    window = meta["windows"][p]
                    break
            if window is None and ov.get("marker") and (meta.get("markers") or {}).get(ov["marker"]) is not None:
                t0 = meta["markers"][ov["marker"]]
                window = [t0, t0 + 0.15]
            if window is None:
                default_at = st["measured_at"] if st.get("measured_main") == clip and st.get("measured_at") is not None else                     (0.05 if st["fire_in"] == "OnEnter" else min(dur * 0.45, 1.5))
                if st.get("measured_at") is None and st["fire_in"] != "OnEnter" and num(f, ("baseFireDuration",)) and num(f, ("projectileCount",)):
                    # FixedUpdate volleys (FireMegaFireball: shot i at FloorToInt(age / fireDuration x count)) start at 0
                    default_at = 0.0
                t0 = ov.get("at", default_at)
                window = [t0, t0 + 0.1]
            start, end = window[0], max(window[1], window[0] + 1 / 30)
            freq = num(f, ("tickFrequency", "fireFrequency", "missileSpawnFrequency", "beamTickFrequency", "damageTickFrequency"))
            tick = ov.get("interval") or (1.0 / freq if freq else num(f, INTERVAL_FIELDS))
            span = num(f, DURATION_FIELDS) or max(0.3, (dur - start) * 0.8)
            span = ov.get("duration", span)
            if st.get("loop_span"):
                span = st["loop_span"]
            ticks = max(1, min(ov.get("max_ticks", 12), int(span / tick))) if tick else 1
            if st.get("loop_span") and tick:
                ticks = max(1, math.ceil(span / tick))
            coef = ov.get("coef") or num(f, ("damageCoefficient", "baseDamageCoefficient", "damageCoefficientPerBounce", "blastDamageCoefficient",
                                             "bombDamageCoefficient", "novaDamageCoefficient", "projectileDamageCoefficient", "fistDamageCoefficient",
                                             "waveProjectileDamageCoefficient", "blastAttackDamageCoefficient"))
            if coef is None and num(f, ("totalDamageCoefficient",)):
                coef = num(f, ("totalDamageCoefficient",)) / ticks
            if coef is None and num(f, ("baseDamagePerSecondCoefficient", "damagePerSecondCoefficient")) and tick:
                coef = num(f, ("baseDamagePerSecondCoefficient", "damagePerSecondCoefficient")) * tick
            coef = coef or 1.0
            j = new_judge()
            src = {"judge": j, "kind": st["kind"], "damage": round(coef * damage), "state": st["state"], "clip": clip,
                   "fields": {k: v for k, v in f.items() if isinstance(v, (int, float))}}
            times = [start + k * tick for k in range(ticks)] if ticks > 1 else [start]
            event_duration = st.get("loop_span") or dur
            times = [t for t in times if t < event_duration - 0.02] or [start]
            waves = ror2_controller.projectile_waves(f)
            if waves:
                # TAE is authored in the unretimed clip's clock. The controller
                # stretches it to the source state duration; retain every wave.
                times = [t * dur / waves[0] for t in waves[1]]
            n_before = len(evs)
            if st["kind"] == "melee":
                group = None
                for p in st["hit_params"] + st["hitbox_groups"]:
                    g = p.split(".")[0]
                    if g in groups:
                        group = groups[g]
                        break
                group = group or (next(iter(groups.values())) if groups else None)
                src["hitbox"] = group["boxes"] if group else []
                src["dummy"] = dummy_for(st["muzzles"])
                # Several hit-box groups with their own windows in the clip (Imp DoubleSlash: right hand 0.57-0.63 s, left
                # hand 0.80-0.90 s): each group hits in its own window. One box in a window between both missed once the
                # override layer made the hands really swing (0 of 13 slashes, 2026-10-12 agent test).
                wins = sorted((w, g) for name_, w in meta["windows"].items() if name_.endswith(".hitBoxActive")
                              for g in [name_.split(".")[0]] if g in groups and ov.get("at") is None)
                if len(wins) > 1 and ticks == 1:
                    for k_, (w, g) in enumerate(wins):
                        jk = j if k_ == 0 else new_judge()
                        if k_ > 0:
                            sources.append({**src, "judge": jk, "hitbox": groups[g]["boxes"], "dummy": src["dummy"]})
                        else:
                            src["hitbox"] = groups[g]["boxes"]
                        evs.append({"type": 1, "start": round(w[0], 4), "end": round(max(w[1], w[0] + 1 / 30), 4),
                                    "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": jk}]})
                    times = []
                for t in times:
                    evs.append({"type": 1, "start": round(t, 4), "end": round(t + max(end - start, 1 / 30), 4),
                                "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": j}]})
                # A melee state that also fires a BlastAttack (Mithrix WeaponSlam: the hammer's OverlapAttack plus the
                # 12-unit blast at SlamZone when blast.hitBoxActive rises) keeps both. The blast was dropped, so the slam
                # only hurt when the hammer head touched the player (owner 2026-10-22: "most attacks aren't landing").
                bw = meta["windows"].get("blast.hitBoxActive")
                blast_r = ov.get("radius") or num(f, ("blastRadius", "blastAttackRadius", "radius"))
                if bw and blast_r and st["muzzles"]:
                    jb = new_judge()
                    sources.append({**src, "judge": jb, "kind": "blast", "radius": float(blast_r), "hitbox": [],
                                    "dummy": dummy_for(list(reversed(st["muzzles"])))})
                    evs.append({"type": 1, "start": round(bw[0], 4), "end": round(bw[0] + 0.07, 4),
                                "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": jb}]})
            elif st["kind"] == "beam":
                # RoR2 continuous beam (Voidling SpinBeamAttack: BulletAttack radius beamRadius, 400 units, 30 ticks/s
                # from EyeMuzzle while the head spins): a capsule between the muzzle and its beam end (roster
                # beam_dummies) that hits once per tick - short windows apart, one attack window at a time
                muzzle_ = (st["muzzles"] or ["Muzzle"])[0]
                src["dummy"] = dummy_for([muzzle_])
                src["dummy2"] = dummy_names.get(f"{muzzle_}:BeamEnd", -1)
                src["radius"] = float(ov.get("radius") or num(f, ("beamRadius", "radius"), 2.0))
                if src["dummy2"] < 0:
                    raise ValueError(f"{st['state']}: beam needs roster beam_dummies for {muzzle_}")
                for t in times:
                    evs.append({"type": 1, "start": round(t, 4), "end": round(t + min(0.1, tick * 0.5 if tick else 0.1), 4),
                                "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": j}]})
            elif st["kind"] == "blast" and not (st["fire_in"] == "OnEnter" and st["muzzles"] and not ov.get("radius")):
                src["dummy"] = dummy_for(list(reversed(st["muzzles"])))
                src["radius"] = float(ov.get("radius") or num(f, ("blastAttackRadius", "blastRadius", "radius"), 3.0))
                for t in times:
                    # RoR2 BlastAttack hits once, in one frame: a short window (the hit-box curve window kept the Parent's
                    # slam damaging for 0.5 s after it landed - "hitbox persists too long", 2026-10-12)
                    evs.append({"type": 1, "start": round(t, 4), "end": round(t + 0.07, 4),
                                "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": j}]})
            else:  # projectile, hitscan bullet, or a blast at the aim point (laser): released from the muzzle
                if st["kind"] == "blast":
                    src["kind"], src["speed"] = "bullet", 400.0
                    src["blast"] = float(f.get("blastRadius") or f.get("radius") or 3.0)
                src["range"] = num(f, ("maxDistance", "bulletMaxDistance", "range"), 80.0)
                src["dummy"] = dummy_for(st["muzzles"] or ["MuzzleMouth", "Muzzle", "Head"])
                prefab = f.get("projectilePrefab") or f.get("projectilePrefabs")
                src["projectile"] = prefab.get("object") if isinstance(prefab, dict) else None
                if num(f, ("projectileSpeed", "bulletSpeed")):
                    src["speed"] = num(f, ("projectileSpeed", "bulletSpeed"))
                count = int(ov.get("count") or num(f, ("projectileCount", "bulletCount", "baseBulletCount", "numberOfFireballs", "projectileNumber",
                                                       "waveProjectileCount", "numMissilesPerWave", "totalProjectileCount", "orbCountMax"), 1))
                spread = ov.get("spread") or num(f, SPREAD_FIELDS)
                muzzle_ids = [dummy_names[m] for m in st["muzzles"] if m in dummy_names] or [src["dummy"]]
                mb_ = (measured.get(st["state"].rsplit(".", 1)[-1]) or {}).get("bullets")
                if mb_ and "count" not in ov and abs(mb_["per_run"] - 1.0) < 0.2:
                    # measured: one BulletAttack per state with N pellets (Lesser Wisp embers: 3 pellets, 0-4 deg, at
                    # entry) - one hitscan volley, not N shots spaced out in time
                    count = int(mb_["count"] or 1)
                    spread = 2.0 * float(mb_.get("max_spread") or 0) if count > 1 else 0
                    times = [round(float(mb_["t_median"] or 0.0) + 0.02, 4)]
                    src["kind"] = "bullet"
                    src["range"] = float(mb_.get("max_distance") or src["range"])
                if count > 1 and spread:  # fan: one multi-shot release
                    src["fan"] = (min(count, 12), spread)
                    shots = [(t, muzzle_ids[0]) for t in times]
                elif count <= 1 and len(muzzle_ids) > 1:  # one shot from each muzzle (Greater Wisp's two hands)
                    shots = [(t, m) for t in times for m in muzzle_ids[:4]]
                elif count > 1 and ticks == 1:
                    gap = num(f, ("baseFireDuration", "fireDuration"), 0.12 * count) / count
                    shots = [(times[0] + k * gap, muzzle_ids[k % len(muzzle_ids)]) for k in range(min(count, 8))]
                else:
                    shots = [(t, muzzle_ids[0]) for t in times]
                for t, dmy in (shots if st.get("loop_span") else shots[:16]):
                    evs.append({"type": 2, "start": round(t, 4), "end": round(t + 0.1, 4),
                                "set": [{"offset": 0, "i32": dmy}, {"offset": 8, "i32": j}], "sample": {"anim": 3024, "judge": 301}})
                thick = num(f, ("radius",))
                if src["kind"] == "bullet" and not src.get("projectile") and thick and thick >= 1.0 and num(f, ("maxDistance",), 99) <= 30:
                    # a thick short-range BulletAttack (Elder Lemurian flame breath: 3 m radius, 20 m): a bullet born inside
                    # the target never hits it (0 of 24 at 0.4 m, 2026-10-12), so a 1.5 m sphere at the mouth covers
                    # point-blank on the same ticks
                    j2 = new_judge()
                    sources.append({"judge": j2, "kind": "blast", "damage": src["damage"], "state": st["state"] + ".Close", "clip": clip,
                                    "fields": {}, "dummy": src["dummy"], "radius": 1.5})
                    for t, _ in shots[:16]:
                        evs.append({"type": 1, "start": round(t, 4), "end": round(t + 0.07, 4),
                                    "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": j2}]})
            fire_times[(st["state"], clip)] = sorted({e["start"] for e in evs[n_before:]})
            for k_ in ("speed", "homing", "blast", "projectile", "sun", "element", "range", "at_target", "fuse"):  # reviewed per-attack values
                if k_ in ov:
                    src[k_] = ov[k_]
            sources.append(src)
            if ov.get("meatballs") or ov.get("secondary"):  # secondary projectile spray (worm meatballs, slam waves, spike fan)
                mb = ov.get("meatballs") or ov["secondary"]
                start = mb.get("at", start)
                j2 = new_judge()
                sources.append({"judge": j2, "kind": "projectile", "damage": round(mb.get("coef", 1.0) * damage), "state": st["state"] + ".Meatballs",
                                "clip": clip, "fields": {}, "dummy": src.get("dummy", dummy_for(st["muzzles"])), "speed": mb.get("speed", 16.0),
                                "fan": (mb.get("count", 6), mb.get("spread", 300)) if mb.get("count", 6) > 1 else None,
                                "element": mb.get("element", "fire"), "projectile": mb.get("projectile", "MagmaMeatball"),
                                "sun": mb.get("sun"), "homing": mb.get("homing")})
                evs.append({"type": 2, "start": round(start, 4), "end": round(start + 0.1, 4),
                            "set": [{"offset": 0, "i32": src.get("dummy", dummy_for(st["muzzles"]))}, {"offset": 8, "i32": j2}], "sample": {"anim": 3024, "judge": 301}})
        head = keys[0]
        attacks[head].update(min=float(max(0.0, d["minDistance"])), max=float(min(d["maxDistance"], 60.0)) if math.isfinite(d["maxDistance"]) else 60.0)
        if len(keys) > 1:
            attacks[head]["combo_branches"] = [{"chance": 100, "clips": [int(k) for k in keys[1:]]}]
            attacks[head]["combo_require_range"] = False
        fire = min((e["start"] for k in keys for e in events.get(attacks[k]["animation"], []) if e["type"] == 2), default=None)
        if fire is not None:
            attacks[head]["track_until"] = round(min(3.0, fire), 3)
            attacks[head]["aim_tolerance_deg"] = 10
        heads.append((rank, head, d, sdef))
        by_slot[slot] = head
    separate_attack_windows(events)
    # roster extra_sounds on the body's own clips (Magma Worm / Grandparent: RoR2 plays them from body components)
    for es in cfg.get("extra_sounds", []):
        clip_ = loco.get(es.get("state")) if es.get("state") in ("spawn", "idle", "death", "hurt") else None
        if clip_ is not None and clip_ >= 0 and es.get("event"):
            sounds.append((clip_, float(es.get("t", 0.0)), es["event"], float(es.get("volume", 1.0))))
    return attacks, events, sources, heads, sounds, {"chains": chains, "fire": fire_times, "aliases": aliases,
            "animation_aliases": animation_aliases, "skill_defs": skill_defs}


def separate_attack_windows(events):
    """Nightreign runs one attack behaviour (TAE 1) of a character at a time: a window opening while another is still
    open never hits (Mithrix WeaponSlam's 12-unit blast inside the hammer's window: 0 of 6 slams hurt, 2026-10-22
    agent test; separated, the same slam hit for 209 from 14 m). Each window ends just before the next one opens, so
    every hit keeps its source time."""
    for clip, evs in events.items():
        attacks = sorted((e for e in evs if e["type"] == 1), key=lambda e: e["start"])
        for a, b in zip(attacks, attacks[1:]):
            if b["start"] < a["end"]:
                a["end"] = round(max(a["start"] + 1 / 60, b["start"] - 1 / 120), 4)


def ambient_sounds(cfg, gameplay, clips, loco):
    """Footsteps (clip Footstep events -> FootstepHandler string), spawn and death sounds from the character's states."""
    out = []
    step = gameplay.get("footstep")
    if step:
        for clip, meta in clips.meta.items():
            for e in meta["events"]:
                if e["function"] == "Footstep":
                    out.append((clip, e["time"], step, 0.6))
    for clip, meta in clips.meta.items():  # AnimationEvents.PlaySound(stringParameter): Mithrix's kneel / jump-away
        for e in meta["events"]:
            sp = e.get("string") or e.get("stringParameter") or ""
            if e["function"] == "PlaySound" and isinstance(sp, str) and sp.startswith("Play_"):
                out.append((clip, e["time"], sp, 1.0))
    namespaces = {s["defs"][0]["state"].rsplit(".", 1)[0] for s in gameplay["skills"] if s.get("defs") and s["defs"][0]["state"]}
    for state, fields in gameplay["configs"].items():
        if state.rsplit(".", 1)[0] not in namespaces:
            continue
        for field, value in fields.items():
            if not (isinstance(value, str) and value.startswith("Play_")) or "devotion" in field.lower():
                continue
            if "Spawn" in state and loco.get("spawn"):
                out.append((loco["spawn"], 0.0, value, 1.0))
            elif "Death" in state or "death" in field.lower():
                out.append((loco["death"], 0.0, value, 1.0))
    return out


# ---------------------------------------------------------------------------------------------- params

SILENT_BULLET = {**{k: -1 for k in ("sfxId_Bullet", "sfxId_Hit", "sfxId_Flick", "sfxId_ForceErase")},
                 **{k: -1 for k in ("seId_Bullet1", "seId_Bullet2", "seId_Hit", "seId_Flick")},
                 "isHitBothTeam": 0}  # some native visual donors hit both teams: the Vagrant / Magma Worm blew themselves up
ENEMY_ONLY = {"opposeTarget": 1, "friendlyTarget": 0, "selfTarget": 0}  # attacks hit the player side only, never the owner
# RoR2 fires along the AI's aim ray (at the target, pitch included); a Nightreign NPC bullet launches toward the body's
# target within lockShootLimitAng of its muzzle axis (0 = straight along the muzzle, the old behaviour)
AIM_AT_TARGET = {"lockShootLimitAng": 90}


# Final native bullet motion per RoR2 state (short name), in source order: the DLL flies each projectile's RoR2
# ghost (lab/ror2_fx) with exactly this motion, so the effect and the native bullet that deals the hit stay together.
BULLET_MOTION = {}


def host_strikes(cfg, sources, ror2):
    """The RoR2 impact host's strike for every attack the DLL hit runtime delivers (ror2.json step hits): the damage,
    element, damage level and knockback of the attack's AtkParam (param_rows), as a sphere in front of the host, which
    the DLL sets down where the RoR2 attack meets the player (lab::mc_host). One host's animation graph only plays
    strikes from its ~57 event slots, so attacks share a strike when their delivery matches: damage in 8 % steps,
    knockback in 0.5 m steps (both below what the eye / the health bar tells apart). Rewrites each hit's "strike"."""
    used = {h["judge"] for sk in ror2["skills"].values() for st in sk["steps"] for h in st.get("hits", [])}
    by_judge, out = {}, {}
    for s in sources:
        if s["judge"] not in used:
            continue
        dmg = 0 if s.get("reaction_only") else max(1, int(s["damage"]))
        dmg_q = int(round(math.exp(round(math.log(max(1, dmg)) / math.log(1.08)) * math.log(1.08)))) if dmg else 0
        elem = s.get("element") or cfg.get("element") or next((e for words, e in ELEMENT_WORDS if any(w in (str(s.get("projectile")) + s["state"]).lower() for w in words)), None)
        elem = elem if elem in ("fire", "magic", "lightning") else "physical"
        level = s.get("dmg_level", 2 if dmg < 150 else 3)
        knock = round(float(s.get("knockback", 1.0)) * 2) / 2
        tag = f"D{dmg_q}{elem[0].upper()}{level}K{int(knock * 10)}"
        by_judge[s["judge"]] = f"StrikeRor2{tag}"
        out.setdefault(tag, {"name": f"ror2_{tag.lower()}", "kind": "melee", "clips": [f"StrikeRor2{tag}"], "start": 0.0, "end": 0.1,
                             "damage_nr": dmg_q, "element": elem, "dmg_level": level, "radius": 0.65, "knockback": knock,
                             "forward": 1.6, "comment": f"Risk of Rain 2 strike {dmg_q} {elem} lv{level} kb{knock}"})
    for sk in ror2["skills"].values():
        for st in sk["steps"]:
            for h in st.get("hits", []):
                if h["judge"] in by_judge:
                    h["strike"] = by_judge[h["judge"]]
    return list(out.values())


def param_rows(cfg, gameplay, sources, unit, variant_index=0):
    if variant_index == 0:
        BULLET_MOTION.clear()
    dst = cfg["dst"]
    stats = gameplay["stats"]
    var = int(dst[1:]) * 10 + variant_index
    npc = 60000000 + int(dst[1:]) * 1000 + variant_index * 10
    hp = round(stat(stats, "MaxHealth") * cfg.get("hp_scale", HP_SCALE[cfg["kind"]]))
    size = cfg["size"]
    if size == "human":
        poise = cfg.get("poise", {"enemy": 60, "miniboss": 120, "boss": 250}[cfg["kind"]])
    else:
        poise = cfg.get("poise", 400)
    cap = capsule_of(cfg, gameplay, unit)
    ws = ror2_controller.WORLD       # player-relative ranges and blast radii stay RoR2's
    vs = ror2_controller.SPEED       # projectile speeds (as the controller's move speed)
    rows = [{"param": "NpcParam", "id": npc, "copy_from": sekiro_params.DONOR_NPC, "name": cfg["name"], "set": {
        "behaviorVariationId": var, "hp": hp, "superArmorDurability": poise, "saRecoveryRate": 0.29, "isNoDamageMotion": 0,
        "isSkipWeakDamageAnim": 1 if cfg["kind"] != "enemy" else 0, "toughness": 0, "turnVellocity": float(cfg.get("turn_speed_deg", 180)),
        "hitRadius": cap["radius"], "hitHeight": cap["height"], "chrHitRadius": cap["radius"], "chrHitHeight": cap["height"],
        **{f"modelDispMask{i}": 1 for i in range(32)}}},
        {"param": "NpcThinkParam", "id": npc, "copy_from": sekiro_params.DONOR_THINK, "name": cfg["name"] + " DLL controller", "set": {
            # no native logic or goals (the DLL drives the body), but the body sees the player: the engine's target is
            # what NPC bullets aim at when they launch (Bullet lockShootLimitAng). Without a target every RoR2 shot
            # left along its muzzle's fixed axis (Elder Lemurian flames straight ahead, wisp embers over the player).
            "logicId": 0, "battleGoalID": 0, "eye_dist": 80, "eye_angX": 90, "eye_angY": 180, "ear_dist": 0, "nose_dist": 0,
            "searchEye_dist": 80, "searchEye_angY": 180, "BattleStartDist": 80, "SightTargetForgetTime": 600,
            "goalAction_ToCaution": 0, "goalAction_ToCautionImportant": 0, "goalAction_ToSearchLv1": 0, "goalAction_ToSearchLv2": 0,
            "goalAction_ToDisappear": 0, "rangedAttackId": -1, "idAttackCannotMove": -1}}]
    projectiles = gameplay.get("projectiles", {})
    report = []
    for s in sources:
        j = s["judge"]
        atk_id = ATK_BASE + var * 1000 + j
        if s["kind"] == "telegraph":  # area telegraph carrier: no attack, stays at the attacker's feet while the ring shows
            rows.append({"param": "Bullet", "id": atk_id, "copy_from": sekiro_params.VISUALS["emitter"], "name": f"RoR2 {s['state']}",
                         "set": {"atkId_Bullet": -1, "life": round(float(s.get("life", 1.0)), 3), "dist": 0, "initVellocity": 0,
                                 "maxVellocity": 0, "minVellocity": 0, "accelInRange": 0, "accelOutRange": 0, "gravityInRange": 0,
                                 "gravityOutRange": 0, "hitRadius": 0, "hitRadiusMax": -1, "numShoot": 1, "homingAngle": 0, "hormingStopRange": 0,
                                 "autoSearchNPCThinkID": 0, "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0, "HitBulletID": -1,
                                 "intervalCreateBulletId": -1, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)}, **SILENT_BULLET,
                                 "FollowType": 2, "sfxId_Bullet": s["fx_bullet"], "bulletSfxDeleteType_byLifeDead": 1,
                                 "bulletSfxDeleteType_byForceErase": 1}})
            rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + j, "copy_from": sekiro_params.DONOR_BEHAVIOR,
                         "set": {"variationId": var, "behaviorJudgeId": j, "refType": 1, "refId": atk_id}})
            report.append({"judge": j, "kind": "telegraph"})
            continue
        if s["kind"] == "aimline":  # aiming laser carrier: no attack, aimed at the target, stands still at the muzzle
            rows.append({"param": "Bullet", "id": atk_id, "copy_from": sekiro_params.VISUALS["emitter"], "name": f"RoR2 {s['state']}",
                         "set": {"atkId_Bullet": -1, "life": round(float(s.get("life", 0.13)), 3), "dist": 0.5, "initVellocity": 0.01,
                                 "maxVellocity": 0.01, "minVellocity": 0.01, "accelInRange": 0, "accelOutRange": 0, "gravityInRange": 0,
                                 "gravityOutRange": 0, "hitRadius": 0, "hitRadiusMax": -1, "numShoot": 1, "homingAngle": 0, "hormingStopRange": 0,
                                 "autoSearchNPCThinkID": ROR2_SEARCH_THINK, "shootAngle": 0, "shootAngleInterval": 0,
                                 "shootAngleXInterval": 0, "HitBulletID": -1, "intervalCreateBulletId": -1, "spEffectIDForShooter": 0,
                                 **{f"spEffectId{i}": 0 for i in range(5)}, **SILENT_BULLET, **AIM_AT_TARGET,
                                 "sfxId_Bullet": s["fx_bullet"], "sfxId_Hit": -1, "sfxId_Flick": -1}})
            rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + j, "copy_from": sekiro_params.DONOR_BEHAVIOR,
                         "set": {"variationId": var, "behaviorJudgeId": j, "refType": 1, "refId": atk_id}})
            report.append({"judge": j, "kind": "aimline"})
            continue
        dmg = 0 if s.get("reaction_only") else max(1, int(s["damage"]))  # MHW roar / wind / tremor: stagger only
        values = {**ENEMY_ONLY, "atkPhys": dmg, "atkMag": 0, "atkFire": 0, "atkThun": 0, "atkStam": max(1, dmg // 8), "atkSuperArmor": max(5, dmg // 6),
                  "dmgLevel": s.get("dmg_level", 2 if dmg < 150 else 3), "knockbackDist": s.get("knockback", 1.0), "isDisableParry": 0 if (cfg["size"] == "human" and s["kind"] == "melee") else 1}
        elem = s.get("element") or cfg.get("element") or next((e for words, e in ELEMENT_WORDS if any(w in (str(s.get("projectile")) + s["state"]).lower() for w in words)), None)
        if elem in ("fire", "magic", "lightning"):
            values[{"fire": "atkFire", "magic": "atkMag", "lightning": "atkThun"}[elem]] = dmg // 2
            values["atkPhys"] = dmg - dmg // 2
        for i in range(16):
            values[f"hit{i}_Radius"] = 0
            values[f"hit{i}_DmyPoly1"] = -1
            values[f"hit{i}_DmyPoly2"] = -1
        if s["kind"] == "melee":
            boxes = s.get("hitbox") or []
            for i, box in enumerate(boxes[:16]):
                values[f"hit{i}_Radius"] = round(max(0.7, box["radius"]), 3)  # small bodies still reach a Nightreign capsule
                values[f"hit{i}_DmyPoly1"], values[f"hit{i}_DmyPoly2"] = box["dummies"]
            if not boxes:
                values.update(hit0_Radius=round(1.2 * ws, 3), hit0_DmyPoly1=s["dummy"], hit0_DmyPoly2=-1)
        elif s["kind"] == "blast":
            values.update(hit0_Radius=round(s["radius"] * ws, 3), hit0_DmyPoly1=s["dummy"], hit0_DmyPoly2=-1)
        elif s["kind"] == "beam":  # a capsule from the muzzle to its beam end: it sweeps with whatever carries the muzzle
            values.update(hit0_Radius=round(s["radius"] * ws, 3), hit0_DmyPoly1=s["dummy"], hit0_DmyPoly2=s["dummy2"])
        if s["kind"] in ("melee", "blast", "beam"):
            rows.append({"param": "AtkParam_Npc", "id": atk_id, "copy_from": sekiro_params.DONOR_ATTACK, "name": f"RoR2 {s['state'].split('.')[-1]}", "set": values})
            rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + j, "copy_from": sekiro_params.DONOR_BEHAVIOR,
                         "set": {"variationId": var, "behaviorJudgeId": j, "refType": 0, "refId": atk_id}})
            report.append({"judge": j, "kind": s["kind"], "damage": dmg})
            continue
        # projectile / hitscan bullet
        p = projectiles.get(s.get("projectile") or "", {})
        simple = p.get("ProjectileSimple", {})
        # RoR2 BulletAttack / laser blasts are hitscan (instant): a near-instant Nightreign bullet, not a dodgeable shot
        speed = float(s.get("speed") or simple.get("desiredForwardSpeed") or simple.get("velocity") or (400.0 if s["kind"] == "bullet" else 40.0)) * vs
        if s["kind"] == "bullet" and not s.get("projectile"):
            speed = max(speed, 400.0 * vs)
        life = float(simple.get("lifetime") or 5.0)
        blast = s.get("blast") or p.get("ProjectileImpactExplosion", {}).get("blastRadius") or p.get("ProjectileExplosion", {}).get("blastRadius")
        blast = blast * ws if blast else blast
        steer = p.get("ProjectileSteerTowardTarget", {})
        homing = float(steer.get("rotationSpeed") or 0)
        if not homing and "ProjectileDirectionalTargetFinder" in p:
            homing = 90
        values_b = {"hit0_Radius": 0, "hit0_DmyPoly1": -1}
        rows.append({"param": "AtkParam_Npc", "id": atk_id, "copy_from": sekiro_params.DONOR_ATTACK, "name": f"RoR2 {s.get('projectile') or s['state'].split('.')[-1]}",
                     "set": {**values, "isDisableParry": 1}})
        visual = sekiro_params.VISUALS[cfg.get("projectile_visual") or {"lightning": "lightning", "fire": "fire", "magic": "magic"}.get(elem, "magic")]
        bullet = {"atkId_Bullet": atk_id, "life": round(min(life, 10.0), 3), "dist": round(min(speed * life, float(s.get("range") or 80) * ws), 2),
                  "initVellocity": speed, "maxVellocity": speed, "minVellocity": speed, "accelInRange": 0, "accelOutRange": 0,
                  "gravityInRange": 0, "gravityOutRange": 0, "hitRadius": 0.4, "hitRadiusMax": -1, "numShoot": 1,
                  "homingAngle": homing or 360, "hormingStopRange": 2.0 if not homing else 0, "autoSearchNPCThinkID": ROR2_SEARCH_THINK,
                  "shootAngle": 0, "shootAngleInterval": 0, "shootAngleXInterval": 0, "HitBulletID": -1, "intervalCreateBulletId": -1,
                  "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)}, **SILENT_BULLET, **AIM_AT_TARGET}
        if s.get("fx_bullet", -1) > 0 or s.get("fx_hit", -1) > 0:  # RoR2 ghost / impact as native effects on the bullet itself
            visual = sekiro_params.VISUALS["emitter"]
            bullet.update(sfxId_Bullet=s.get("fx_bullet", -1), sfxId_Hit=s.get("fx_hit", -1), sfxId_Flick=s.get("fx_hit", -1))
        if s.get("fx_bullet", -1) > 0:
            # the ghost goes with its bullet: deleted on hit, at the end of its life and on erasure (the persistent
            # ghosts used to linger where the bullet ended - "projectiles never disappear", 2026-10-12)
            bullet.update(bulletSfxDeleteType_byHit=1, bulletSfxDeleteType_byLifeDead=1, bulletSfxDeleteType_byForceErase=1)
        # Aim. RoR2 fires along the AI's aim ray; a DLL-driven NPC has no engine target, so its bullets leave along the
        # muzzle's fixed axis (the launch lock, lockShootLimitAng, measured 2026-10-12: still 0 laser / flame hits).
        # The bullet's own target search (autoSearchNPCThinkID) + early homing turns it onto the player instead:
        if s["kind"] == "bullet" and not s.get("projectile"):
            # hitscan (BulletAttack, laser blasts, flame breath): a 200 m/s bullet that snaps onto the target
            # (2400 deg/s: a 4.8 m turn circle) until 0.3 m away - instant to the eye, as RoR2's hitscan
            flame = "flame" in s["state"].lower()
            bullet.update(initVellocity=200.0, maxVellocity=200.0, minVellocity=200.0, homingAngle=2400, hormingStopRange=0.3,
                          hitRadius=round(min(3.0, max(0.5, float(s["fields"].get("radius") or (1.0 if flame else 0.5)) * ws)), 2),
                          dist=round(min(200.0 * life, float(s.get("range") or 80) * ws), 2))
        elif not homing:
            # aimed straight shots: corrected early, released 3 m before the target (still dodgeable, as in RoR2)
            bullet.update(homingAngle=900, hormingStopRange=3.0)
        if "ProjectileCharacterController" in p:  # RoR2 ground waves (sunder, Mithrix waves) run along the ground
            bullet.update(FollowType=4)
        if s.get("homing"):
            bullet.update(homingAngle=s["homing"], hormingStopRange=0)
        if s.get("sun"):  # stationary damaging hazard (Grandparent's sun): repeated hits while it lives
            sun = s["sun"]
            bullet.update(initVellocity=0, maxVellocity=0, minVellocity=0, life=sun.get("life", 12.0), dist=0, hitRadius=round(sun.get("radius", 25.0) * ws, 2),
                          dmgHitRecordLifeTime=sun.get("interval", 1.0), homingAngle=0, hormingStopRange=0, autoSearchNPCThinkID=0)
        if s.get("fan"):  # projectile fan (Elder Lemurian mega fireballs): one release, source count and spread
            n, spread = s["fan"]
            # seeking fans keep steering (Voidling eye missiles: RoR2 ProjectileSteerTowardTarget); plain fans fly straight
            # unaimed fans keep their spread: a slow yaw correction, fast pitch correction (homingAngleX) so the fan
            # comes down / up onto the target's height
            bullet.update(numShoot=n, shootAngleInterval=int(round(spread / max(1, n - 1))), homingAngle=homing or s.get("homing") or 15,
                          homingAngleX=homing or s.get("homing") or 900,
                          hormingStopRange=3.0 if not (homing or s.get("homing")) else 0)
        if variant_index == 0:
            BULLET_MOTION.setdefault(s["state"].rsplit(".", 1)[-1], []).append({
                "speed": bullet["initVellocity"], "life": bullet["life"], "homing": float(bullet.get("homingAngle") or 0),
                "homing_x": float(bullet.get("homingAngleX") or bullet.get("homingAngle") or 0),
                "stop": float(bullet.get("hormingStopRange") or 0), "count": int(bullet.get("numShoot") or 1),
                "spread": float(bullet.get("shootAngleInterval") or 0) * max(0, int(bullet.get("numShoot") or 1) - 1),
                "ground": bullet.get("FollowType") == 4, "at_target": bool(s.get("at_target")), "still": bullet["initVellocity"] == 0,
                "blast": round(float(blast or 0), 3)})  # impact effect scale = blast radius (RoR2 EffectData.scale)
        child_fx = -1
        if s.get("at_target"):
            # RoR2 places it at the target's feet (Stone Titan FireFist: TitanPreFistProjectile, a 1 s fuse, then the fist
            # erupts with a 7 m blast): a still bullet born at the target (EmittePosType 3) carrying the warning glow,
            # whose expiry fires the explosion child with the eruption effect
            fuse = float(s.get("fuse", 1.0))
            bullet.update(EmittePosType=3, initVellocity=0, maxVellocity=0, minVellocity=0, dist=0, hitRadius=0,
                          life=round(fuse + 0.1, 3), homingAngle=0, hormingStopRange=0, launchConditionType=0, sfxId_Hit=-1, sfxId_Flick=-1)
            child_fx = s.get("fx_hit", -1)
            blast = blast or 5.0
        if blast and blast > 0.5:  # impact explosion: child bullet with the blast radius
            child = atk_id + 500
            rows.append({"param": "Bullet", "id": child, "copy_from": sekiro_params.VISUALS["emitter"], "name": f"RoR2 explosion {s.get('projectile')}",
                         "set": {"atkId_Bullet": atk_id, "life": 0.15, "dist": 0, "initVellocity": 0, "maxVellocity": 0, "minVellocity": 0,
                                 "hitRadius": round(float(blast), 2), "hitRadiusMax": -1, "numShoot": 1, "homingAngle": 0, "HitBulletID": -1,
                                 "autoSearchNPCThinkID": 0, "intervalCreateBulletId": -1, "spEffectIDForShooter": 0, **{f"spEffectId{i}": 0 for i in range(5)},
                                 **SILENT_BULLET, "sfxId_Bullet": child_fx}})
            if s.get("at_target"):  # the eruption after the fuse: the bullet emitter creates it once (not on a landing)
                bullet.update(intervalCreateBulletId=child, intervalCreateWaitTime=round(fuse, 3), intervalCreateTimeMin=60, intervalCreateTimeMax=60)
            else:
                bullet["HitBulletID"] = child
        rows.append({"param": "Bullet", "id": atk_id, "copy_from": visual, "name": f"RoR2 {s.get('projectile') or s['state']}", "set": bullet})
        rows.append({"param": "BehaviorParam", "id": 200000000 + var * 1000 + j, "copy_from": sekiro_params.DONOR_BEHAVIOR,
                     "set": {"variationId": var, "behaviorJudgeId": j, "refType": 1, "refId": atk_id}})
        report.append({"judge": j, "kind": s["kind"], "damage": dmg, "projectile": s.get("projectile"), "speed": round(speed, 2), "blast": blast and round(blast, 2)})
    if any(r["param"] == "Bullet" for r in rows):
        rows.append(ROR2_SEARCH_ROW)
    return rows, {"npc": npc, "variation": var, "hp": hp, "poise": poise, "attacks": report}


# ---------------------------------------------------------------------------------------------- build

def check_roster_height(cfg, model):
    """A cached extraction can predate a roster size change."""
    ys = [pos[1] for mesh in model["meshes"] for pos in mesh["positions"]]
    actual = max(ys) - min(ys)
    if not cfg.get("height_m"):
        return actual
    expected = float(cfg["height_m"])
    if abs(actual - expected) > 0.01:
        raise ValueError(f"{cfg['name']} cached mesh is {actual:.2f} m, expected {expected:.2f} m. Rebuild with --extract.")
    return actual


def build(key, install=False, reextract=False):
    cfg = roster()[key]
    dst, size = cfg["dst"], cfg["size"]
    src = SRC / key
    if reextract or not (src / "gameplay.json").exists():
        subprocess.run([sys.executable, str(ROOT / "tools/ror2/ror2_extract.py"), key], check=True)
    work = ROOT / "extracted/ror2/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = sek.Build(key, work)
    report = {"model": key, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        listing = b.nr("list", rf"^/chr/{dst}\.").stdout
        if listing.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        model = json.loads((src / "model.json").read_text())
        rest_height = check_roster_height(cfg, model)
        report["rest_height_m"] = round(rest_height, 3)
        gameplay = json.loads((src / "gameplay.json").read_text())
        if cfg.get("damage_stat"):  # reviewed damage stat (Mithrix phase 4 keeps phase-3 damage)
            gameplay["stats"]["override_damage"] = cfg["damage_stat"]
        clips = Clips(src)
        loco = locomotion(clips, cfg)
        loco["idle"] = measured_idle(key, clips, loco["idle"])
        crit = cfg.get("criticals", "riposte" if size == "human" else "stance")
        graph_roles, native_states = roles(loco, size, crit)
        attacks, events, sources, heads, sounds, plan = plan_attacks(cfg, gameplay, clips, model, loco, key)
        sounds += ambient_sounds(cfg, gameplay, clips, loco)
        unit = float(model.get("nr_scale") or world_scale())
        report["attacks"] = len(heads)
        report["nr_scale"] = unit
        if cfg.get("death_blast") and loco["death"] is not None:  # death implosion (Void Jailer)
            db = cfg["death_blast"]
            judge_id = 190
            sources.append({"judge": judge_id, "kind": "blast", "damage": round(db.get("coef", 2.0) * stat(gameplay["stats"], "Damage")),
                            "state": "DeathImplosion", "clip": loco["death"], "fields": {}, "radius": db.get("radius", 10.0),
                            "dummy": model["dummy_names"].get(db.get("dummy", "Chest"), next(iter(model["dummy_names"].values()), 100)),
                            "element": "magic"})
            events.setdefault(loco["death"], []).append({"type": 1, "start": db.get("at", 0.8), "end": db.get("at", 0.8) + 0.2,
                                                          "set": [{"offset": 0, "i32": 0}, {"offset": 8, "i32": judge_id}]})
        # clips: copy; attack-only copies; in-place locomotion (the controller moves the body)
        clip_dir = work / "clips"
        shutil.copytree(src / "clips", clip_dir)
        mf = json.loads((clip_dir / "manifest.json").read_text())
        for nid, sid in plan["aliases"].items():
            c = ror2_controller.retime_clip(json.loads((clip_dir / f"{sid}.json").read_text()), 1.0, nid)
            c.pop("root_motion", None)
            (clip_dir / f"{nid}.json").write_text(json.dumps(c))
            mf["clips"].append({"anim_id": nid, "duration": c["duration"], "source_entry": f"attack copy of {sid}", "status": "ok"})
        (clip_dir / "manifest.json").write_text(json.dumps(mf, indent=1))
        speed = gameplay["stats"].get("baseMoveSpeed") or 7.0
        if (loco["walk"] is None or loco["walk"] == loco["idle"]) and speed > 0 and loco["idle"] is not None:
            # no locomotion clip (wisps, Vagrant): glide = the idle pose, moved by the controller
            glide = max(clips.meta) + 1
            src_c = json.loads((clip_dir / f"{loco['idle']}.json").read_text())
            # a one-frame idle (0.03 s) carried almost no travel per loop: Voidling / Vagrant barely moved (0.3 m/s of 8.75)
            k_g = 1.0 / max(float(src_c["duration"]), 1e-3) if float(src_c["duration"]) < 0.5 else 1.0
            c = ror2_controller.retime_clip(src_c, k_g, glide)
            c.pop("root_motion", None)
            (clip_dir / f"{glide}.json").write_text(json.dumps(c))
            mf = json.loads((clip_dir / "manifest.json").read_text())
            mf["clips"].append({"anim_id": glide, "duration": c["duration"], "source_entry": "Glide", "status": "ok"})
            (clip_dir / "manifest.json").write_text(json.dumps(mf, indent=1))
            clips.meta[glide] = {**clips.meta[loco["idle"]], "name": "Glide (idle pose, travel)", "events": [], "duration": float(c["duration"])}
            loco["walk"] = loco["run"] = glide
        # Locomotion clips keep / get root motion (ror2_controller bakes the controller's cycles at the body's travel
        # speed): the engine's character controller moves the body, the DLL never writes its position.
        if not (src / "vfx" / "effects.json").exists():
            subprocess.run([sys.executable, str(ROOT / "tools/ror2/ror2_vfx.py"), key], check=True)
        dtracks = src / "dummy_tracks.json"
        if dtracks.exists():  # attack copies follow their source clip's dummies
            dt = json.loads(dtracks.read_text())
            for nid, sid in plan["aliases"].items():
                if str(sid) in dt["clips"]:
                    dt["clips"][str(nid)] = dt["clips"][str(sid)]
            (work / "dummy_tracks.json").write_text(json.dumps(dt))
        plan.update(events=events, sources=sources, capsule=capsule_of(cfg, gameplay, unit))
        ror2, vfx_data, used_clips = ror2_controller.build(cfg, gameplay, clips, loco, model, plan, src, clip_dir, sounds,
                                                          tracks_path=work / "dummy_tracks.json" if dtracks.exists() else None)
        durations = {c["anim_id"]: c["duration"] for c in json.loads((clip_dir / "manifest.json").read_text())["clips"]}
        try:  # RoR2 effects as native FXR (TAE 96 / bullet sfx / resident SpEffects); the overlay keeps what stays dynamic
            if cfg.get("source_fx"):  # RoR2's own particle system draws them (tools/ror2/export_effects.py, lab/ror2_fx)
                fx_report = {"status": "source runtime", "jobs": 0}
            else:
                fx_report = ror2_fxr.stage(key, cfg, model, ror2, vfx_data, plan, durations, events, work, b)
        except Exception as error:  # effects are additive; never block the character on them
            fx_report = {"status": "failed", "error": str(error)[-1200:]}
            print(f"WARNING FX {dst}: {str(error)[-400:]}", flush=True)
        report["fx"] = {k: v for k, v in fx_report.items() if k not in ("speffects", "effects")}
        (work / "fx_report.json").write_text(json.dumps(fx_report, indent=1))
        nr_clips = work / "nr_clips"
        b.nr("nr-anims", clip_dir, dst, nr_clips)

        donor = work / "donor"
        for name in (f"{sek.CHR_DONOR}.chrbnd", f"{sek.CHR_DONOR}.anibnd", f"{sek.CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = sek.BEHAVIOR_DONOR[size]
        if bdonor not in (sek.CHR_DONOR, "c4350"):
            b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{sek.TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{sek.TEMPLATE_DONOR[size]}.tae"
        dchr = donor / f"{sek.CHR_DONOR}.chrbnd.dcx.unpacked"
        danim = donor / f"{sek.CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", sek.CHR_DONOR, dst, stage)
        b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]

        aimed = dict(model)
        aimed["dummies"] = [{**d, "forward": [0.0, 0.0, -1.0], "up": [0.0, 1.0, 0.0]} if 100 <= d["id"] < 300 else d for d in model["dummies"]]
        if cfg.get("hide_renderers"):  # renderers RoR2 deactivates for this body (Mithrix phase 4: SpellBaseState hides HammerRenderer for good)
            aimed["meshes"] = [m_ for m_ in model["meshes"] if m_.get("renderer") not in set(cfg["hide_renderers"])]
        (work / "model_aimed.json").write_text(json.dumps(aimed))  # bullets launch along the dummy's forward axis
        b.nr("unity-model", work / "model_aimed.json", src / "textures", donor / f"{sek.CHR_DONOR}.chrbnd.dcx", work, dst)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "skeleton.json", dst, work / "skeleton.hkx")
        # hurtbox/ragdoll capsules fitted to the skinned mesh (RoR2 has no ragdoll); native preview as fallback
        physics = "fitted-capsules"
        ok = not b.run(sys.executable, ROOT / "tools/ror2/ror2_ragdoll.py", src, work / "ragdoll_source.json", allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{sek.CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx", work / "physics.hkx", allow_fail=True).returncode
        if not ok:
            physics = "native-preview"
            b.nr("nr-physics-preview", dchr / f"{sek.CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        report["physics"] = physics
        b.run(sys.executable, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{sek.CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        # Lock-on point (dummy 220) on every body: without it the lock point is the model origin, on the ground for a
        # small body (the 0.55 m Beetle could not be locked on). Large bodies also need 230 / 242 (stance-break range).
        lock = model["dummy_names"].get("Chest") or model["dummy_names"].get("Head") or 100
        copies = {"220": lock, **({"230": lock, "242": lock} if size == "large" else {})}
        (work / "dummy_copies.json").write_text(json.dumps({"copies": copies}))
        if b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True).returncode:
            print(f"WARNING {dst}: lock-on dummy 220 not added", flush=True)

        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{sek.CHR_DONOR}_div00.anibnd.dcx", danim / f"{sek.CHR_DONOR}_div00.blf", anibnd, nr_clips, dst, stage / "chr")
        manifest = json.loads((clip_dir / "manifest.json").read_text())["clips"]
        # source_attacks: RoR2's attacks run in the DLL (ror2.json step "hits") and the shared impact host delivers their
        # damage, so the body's own clips carry no TAE attack windows (type 1) or native bullets (type 2)
        tae_source = {c: [e for e in evs if e["type"] not in (1, 2)] for c, evs in events.items()} if cfg.get("source_attacks") else events
        tae_events = {"animations": {str(c["anim_id"]): {"events": tae_source.get(c["anim_id"], [])} for c in manifest}}
        (work / "tae_events.json").write_text(json.dumps(tae_events, indent=1))
        b.nr("tae-json", danim / f"{sek.CHR_DONOR}.tae", work / "tae_events.json", dst, anibnd, work / "tae_report.json",
             donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        donor_tae = bdir / f"{bdonor}.tae"
        if not donor_tae.exists():
            donor_tae = template_tae
        lengths = sek.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
        for s in native_states:
            dl = lengths.get(s["native_animation"], 0)
            s["time_scale"] = round(min(4.0, max(0.05, clips.duration(s["animation"]) / dl)), 4) if dl > 0 else 1.0
            s["event_types"] = [0, 67]
        native_states = [s for s in native_states if s["native_animation"] in lengths]
        (work / "native_states.json").write_text(json.dumps({"states": native_states}, indent=2))
        if native_states:
            b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")

        # RoR2 visuals are drawn by the DLL (vfx.json); no FromSoftware effects are attached to the clips.
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        essential = [v for v in (loco["idle"], loco["walk"], loco["run"], loco["death"], loco["hurt"], loco["stun"], loco["spawn"]) if v is not None]
        ranked = list(used_clips)
        graph = {"comment": "Generated by build_ror2_enemy.py: native roles -> RoR2 clips; controller clips first in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 "request_priority": list(dict.fromkeys(essential + ranked + sorted(clips.meta)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", nr_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        requestable = {int(k) for k in requests}
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        rows, info = param_rows(cfg, gameplay, sources, unit)
        rows += fx_report.get("speffects", [])
        strikes = host_strikes(cfg, sources, ror2) if cfg.get("source_attacks") else []
        hp = info["hp"]
        # every clip the controller requests must have a graph request slot
        def ok(c):
            return c is not None and c >= 0 and c in requestable
        dropped = []
        if not ok(ror2["idle"]):
            ror2["idle"] = loco["idle"]
        for k_ in ("death", "spawn", "hurt"):
            if not ok(ror2[k_]):
                ror2[k_] = -1
        for k_, c in ror2["loco"].items():
            if c >= 0 and not ok(c):  # -1: no cycle in that direction (the DLL turns the body and runs forward)
                ror2["loco"][k_] = ror2["loco"]["forward"] if ok(ror2["loco"]["forward"]) else ror2["idle"]
        for s_ in ror2["loco_sets"]:
            for k_ in ("forward", "back", "left", "right"):
                if k_ in s_ and not ok(s_[k_]):
                    dropped.append(s_.pop(k_))
        for name, skill in ror2["skills"].items():
            for st in skill["steps"]:
                if st["clip"] >= 0 and not ok(st["clip"]):
                    dropped.append(st["clip"]); st["clip"] = -1
                if st["move_clip"] >= 0 and not ok(st["move_clip"]):
                    dropped.append(st["move_clip"]); st["move_clip"] = -1
        for t in ror2["transitions"]:
            t["clips"] = [c for c in t["clips"] if ok(c)]
        for skill in ror2["skills"].values():  # projectile ghosts fly their native bullet's motion (lab/ror2_fx)
            for st in skill["steps"]:
                motions = BULLET_MOTION.get(st["state"], [])
                shots = [e for e in st.get("vfx", []) if e.get("type") == "projectile"]
                for i, e in enumerate(shots):  # a state firing its one bullet several times reuses that bullet's motion
                    if motions:
                        e["motion"] = motions[min(i, len(motions) - 1)]
                    else:  # bullet source under another state name (Magma Worm meatballs): the one with the same speed
                        same = [m for ms in BULLET_MOTION.values() for m in ms if abs(m["speed"] - float(e.get("speed") or -1)) < 0.05]
                        if same:
                            e["motion"] = same[0]
        (work / "ror2.json").write_text(json.dumps(ror2, indent=1))
        (work / "vfx.json").write_text(json.dumps(vfx_data))
        backstab = crit == "backstab"
        receivers = {"backstab": loco["stun"], "riposte": loco["stun"]}
        if size == "human" and crit != "none":
            rows += sekiro_params.receiver_rows(dst, size, receivers, backstab)
        elif size == "large":
            rows += sekiro_params.receiver_rows(dst, size, receivers, False)
        (work / "spec.json").write_text(json.dumps({"rows": rows}, indent=1))
        b.nr("param-check", work / "spec.json")
        looping = {loco["idle"], loco["walk"], loco["run"], ror2["idle"], *ror2["loco"].values()}
        animations = [{"id": i, "name": f"Risk of Rain 2 {m['name']}", "duration": m["duration"],
                       "loop": i in looping, "request": requests.get(str(i), -1)} for i, m in sorted(clips.meta.items())]
        boss = {"id": f"ror2.{key}", "display_name": cfg["name"], "source_game": "Risk of Rain 2", "kind": cfg["kind"], "origin": "import",
                # lab_partial: shelved for expeditions but kept in the Lab as an experimental PARTIAL test (Codex 2026-11-10)
                "status": "PARTIAL" if cfg.get("lab_partial") else "SHELVED" if cfg.get("shelved") else "IMPLEMENTED_PENDING_USER_TEST",
                "spawnable": True if cfg.get("lab_partial") else cfg.get("spawnable", True) and not cfg.get("shelved"),
                "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                "health_bar_name": cfg["name"], "test_arena": {"spawn_distance_m": round(max(4.0, capsule_of(cfg, gameplay, unit)["radius"] + cfg.get("spawn_distance_m", 8 if size == "human" else 14) * 0.6), 1)},
                "source": {"body": cfg["body"], "master": cfg["master"], "bundles": cfg["bundles"]},
                "controller": {"type": "ror2", "config": "ror2.json"},
                "pipeline": {"tool": "tools/ror2/build_ror2_enemy.py", "size": size, "physics": report.get("physics"), "critical": crit,
                             "hp": hp, "poise": info["poise"], "attacks": info["attacks"]},
                "notes": f"Original RoR2 model/textures/skeleton/{len(clips.meta)} clips; RoR2 BaseAI port over {len(ror2['drivers'])} skill drivers "
                         f"and {len(ror2['skills'])} skills; RoR2 effects drawn by the Boss Lab; height {rest_height:.2f} m. Gameplay testing by user pending."}
        if loco["spawn"] in requestable:
            boss["intro"] = [loco["spawn"]]  # successor intro; first spawns play ror2.json "spawn"
        for k in ("successor", "companions", "intro", "spawnable"):
            if k in cfg:
                boss[k] = cfg[k]
        if "intro" in cfg:  # animator state names allowed
            boss["intro"] = [c for c in ((clips.find(n) if isinstance(n, str) else n) for n in cfg["intro"]) if c in requestable]
        boss.update(cfg.get("boss_overrides", {}))
        # Retain complete install inputs so a validated staged build can be
        # installed later without rebuilding while an expedition package is live.
        (work / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
        (work / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
        (work / "audio_events.json").write_text(json.dumps(sounds))
        report.update(status="staged", hp=hp, requestable=len(requestable), dropped=dropped)
        if install:
            if strikes:
                sys.path.insert(0, str(ROOT / "tools/valheim"))
                import build_valheim_enemy as vh
                changed = vh.ensure_host_strikes(strikes, "impact_ror2")
                if changed and os.environ.get("ROR2_DEFER_HOST"):
                    # roster batch: rebuild the RoR2 host once afterwards (mc_impact_host.py impact_ror2 + build_minecraft_enemy.py impact_ror2)
                    print("impact host: new Risk of Rain 2 strikes registered; host rebuild deferred", flush=True)
                elif changed:
                    print("impact host: new Risk of Rain 2 strikes -> rebuilding minecraft.impact_ror2", flush=True)
                    subprocess.run([sys.executable, str(ROOT / "tools/minecraft/mc_impact_host.py"), "impact_ror2"], check=True)
                    subprocess.run([sys.executable, str(ROOT / "tools/minecraft/build_minecraft_enemy.py"), "impact_ror2", "--install"], check=True)
            install_package(key, cfg, stage, work, boss, ror2, animations, vfx_data)
            try:
                named = {e for v in (ror2.get("fx_sounds") or {}).values() for e in v}
                named |= {h["sound"] for sk in ror2.get("skills", {}).values() for st in sk.get("steps", []) for h in st.get("hits", []) if h.get("sound")}
                audio = ror2_audio.build(dst, ["Global", *cfg.get("banks", [])], sounds, named=named)
                report["audio"] = {"clips": len(audio["clips"]), "events": sum(len(v) for v in audio["clips"].values()), "unresolved": audio["unresolved"]}
            except Exception as error:  # audio is additive; never block the character on it
                report["audio"] = {"status": "failed", "error": str(error)[-500:]}
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2, default=str))
        print(work, report["status"], flush=True)
    return work


def install_package(key, cfg, stage, work, boss, ror2, animations, vfx_data):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    dst = cfg["dst"]
    backup = ROOT / "backups/ror2_roster" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
        if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
            raise RuntimeError(f"install hash mismatch {target}")
    sfx = stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"
    target = ROOT / "mod/sfx" / sfx.name
    if sfx.exists():
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.name)
        shutil.copy2(sfx, target)
    elif target.exists():  # a rebuild without native effects must not leave a stale binder behind
        backup.mkdir(parents=True, exist_ok=True)
        shutil.move(str(target), backup / target.name)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    folder = ROOT / "bosses/RiskOfRain2" / cfg["folder"]
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
    for old in [*folder.glob("ai_phase*.json"), folder / "ai.json"]:
        if old.exists():
            old.unlink()
    (folder / "ror2.json").write_text(json.dumps(ror2, indent=1) + "\n")
    (folder / "vfx.json").write_text(json.dumps(vfx_data) + "\n")
    sprites = ROOT / "mod/vfx" / dst
    if sprites.exists():
        shutil.rmtree(sprites)
    sprites.mkdir(parents=True)
    for f in (SRC / key / "vfx").glob("*.etdi"):
        shutil.copy2(f, sprites / f.name)
    import struct
    r = [[max(0.0, 1 - ((x - 31.5) ** 2 + (y - 31.5) ** 2) ** 0.5 / 32) ** 2 for x in range(64)] for y in range(64)]
    (sprites / "glow.etdi").write_bytes(b"ETDI" + struct.pack("<II", 64, 64) + bytes(
        b for row in r for v in row for b in (255, 255, 255, int(255 * v))))
    (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    record = {"id": boss["id"], "display_name": boss["display_name"], "source_game": "Risk of Rain 2", "model": dst, "kind": boss["kind"],
              "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
              "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["body"],
              "identity_review": "reviewed", "evidence": [f"Built by build_ror2_enemy.py ({work.name})"], "notes": boss["notes"]}
    entry = next((e for e in catalog["entries"] if e["id"] == boss["id"]), None)
    if entry:
        entry.update(record)
    else:
        catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--extract", action="store_true")
    a = p.parse_args()
    build(a.key, a.install, a.extract)
