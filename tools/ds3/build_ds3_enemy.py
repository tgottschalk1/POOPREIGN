"""Build (and optionally install) one DARK SOULS III roster model and all of its variants from data/ds3_roster.json.

    tools/.venv/Scripts/python.exe tools/ds3/build_ds3_enemy.py <key> [--install] [--skip-tool-build]

The Sekiro importer's pipeline (tools/convert/build_sekiro_enemy.py: native donors, graph remap, criticals, params,
projectiles, VFX) on DARK SOULS III sources (fresh workspace extracted/ds3/build/<dst>-<time>/):
  ds3_extract.py   chrbnd / anibnd / texbnd / FMOD banks; hk2014 clips (unbound tracks pruned, TAE motion aliases)
  bb-model         original FLVER2 0x20014 + textures + MTD defaults -> native model (shared ModelRig bone order)
  nr-skeleton      original skeleton; physics: native capsule preview (DS3 hk2014 ragdolls have no reader yet)
  nr-anims / nr-tae / tae-native-states   every clip; DS3 events through tools/ds3/tae_event_map_ds3_nr.json
  ds3_ai.py        per variant / phase controller tables from the original goals, every path evaluated
  ds3_params.py    DS3 rows in the Sekiro row builder (area-scaling SpEffect applied to HP and damage)
  tae-projectiles  original bullet releases (DS3 event 2 = Sekiro layout); ds3_vfx.py original effects (FXR3 v4)
  ds3_audio.py     original sounds (fdp_<chr> FMOD 4.44 banks); music: data/poopreign/music_catalog.json 'ds3' tracks
Installs mod/chr/<dst>*, mod/sfx/sfxbnd_<dst>, mod/audio/<dst>, bosses/DarkSouls3/<Folder>/, data/enemies.json and
extracted/sekiro/roster_specs/<dst>.json (read by tools/convert/build_sekiro_regulation.py, run afterwards).
"""
import argparse
import copy
from datetime import datetime
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import local_logging
local_logging.configure()
import build_sekiro_enemy as sekiro  # noqa: E402
import ds3_ai  # noqa: E402
import ds3_audio  # noqa: E402
import ds3_extract  # noqa: E402
import ds3_groups  # noqa: E402
import ds3_goal_eval as goal_eval  # noqa: E402
import ds3_params  # noqa: E402
import ds3_vfx  # noqa: E402
import attack_reach  # noqa: E402
from ds3_common import DST_BLOCK, MIRROR, OUT, PY, ROOT, TOOL, game_running, read_json, roster, write_json  # noqa: E402
sekiro.TOOL = TOOL

CHR_DONOR, BEHAVIOR_DONOR, TEMPLATE_DONOR = sekiro.CHR_DONOR, sekiro.BEHAVIOR_DONOR, sekiro.TEMPLATE_DONOR
PROJECTILE_TEMPLATE = sekiro.PROJECTILE_TEMPLATE
EVENT_MAP = ROOT / "tools/ds3/tae_event_map_ds3_nr.json"
# DS3 rows keep the HP / damage the source game's fight has (NpcParam x its 70xx area-scaling SpEffect, Champion Gundyr
# 4957, Midir 15861): no extra kind multiplier (Sekiro's x1.5 boss factor compensated for its posture deaths; DS3 has
# none). Nightreign applies its own spawn scaling on top for every import (~1.58 in the Boss Lab).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scaling.profile import pipeline_profile
HP_SCALE = pipeline_profile("ds3")["hp_by_kind"]
ATK_RATES = {"atkPhys": "physicsAttackPowerRate", "atkMag": "magicAttackPowerRate", "atkFire": "fireAttackPowerRate",
             "atkThun": "thunderAttackPowerRate", "atkDark": "darkAttackPowerRate"}


class Ds3Build(sekiro.Build):
    def run(self, *args, **kwargs):
        if args and str(args[0]) == str(PY):
            args = (PY, Path(__file__).parent / "local_logging.py", *args[1:])
        return super().run(*args, **kwargs)


def model_cfg(key):
    models = [m for m in roster()["models"] if m["key"] == key]
    if not models:
        raise KeyError(f"{key} is not in data/ds3_roster.json")
    return models[0], [m["key"] for m in roster()["models"]].index(key)


# DS3 aims its bullets with the shooter's AI lock; a Boss Lab NPC has no engine target, so a shot leaves along the
# muzzle's fixed axis. Every moving DS3 bullet searches for the player itself (a wide, long-range think row: the Angel
# shoots from high in the sky) and turns onto it early, releasing 2.5 m out so it stays dodgeable; fans turn gently
# so the spread survives (owner 2026-10-26: Angel / Sage / Soul of Cinder / Gael / Pontiff Knight shots all missed).
DS3_SEARCH_THINK = 69990103
DS3_SEARCH_ROW = {"param": "NpcThinkParam", "id": DS3_SEARCH_THINK, "copy_from": 1000100, "name": "DS3 bullet target search",
                  "set": {"eye_dist": 150, "eye_angX": 180, "eye_angY": 180, "searchEye_dist": 150, "searchEye_angY": 180, "searchEye_angX": 180, "BattleStartDist": 150, "eye_BeginDist": 0, "eye_BackOffsetDist": 0}}


def aim_bullets(spec):
    aimed = 0
    ds3_children = {r["set"][k] for r in spec if r["param"] == "Bullet" and r.get("source_game") == "DS3"
                    for k in ("HitBulletID", "intervalCreateBulletId") if r["set"].get(k, -1) > 0}
    for r in spec:
        if r["param"] != "Bullet":
            continue
        b = r["set"]
        if r.get("source_game") == "DS3":
            # Ground-following breaths, meteors, rain and child emitters depend on
            # their original pitch, homing and launch posture. The old blanket
            # 900/2400 deg/s correction bent these patterns toward the player.
            b["autoSearchNPCThinkID"] = DS3_SEARCH_THINK
            b["isEnableAutoHoming"] = 1
            b["nolockTargetDist"] = float(DS3_SEARCH_ROW["set"]["eye_dist"])
            speed = max(b.get("initVellocity", 0), b.get("maxVellocity", 0))
            straight_release = (r["id"] not in ds3_children and speed >= 8
                                and b.get("FollowType", 0) == 0
                                and not any(b.get(k, 0) for k in ("homingAngle", "shootAngle", "shootAngleXZ",
                                            "gravityInRange", "gravityOutRange", "shootAngleInterval", "shootAngleXInterval"))
                                and b.get("numShoot", 1) <= 1)
            if straight_release:
                b["homingAngle"] = 2400 if speed >= 40 else 900
                b["hormingStopRange"] = 0.3 if speed >= 40 else 3.0
                aimed += 1
            continue
        if max(b.get("initVellocity", 0), b.get("maxVellocity", 0)) <= 0.5 and not b.get("homingAngle", 0):
            continue  # stationary blasts / spawners
        b["autoSearchNPCThinkID"] = DS3_SEARCH_THINK
        # Homing without a lock-on needs isEnableAutoHoming ("home when not locked on"; DS3 rows are 0: DS3 aims them
        # through the shooter's lock, lockShootLimitAng) and a no-lock target range (-1 = the bullet's own range). Without
        # them the search row above was never used: every shot still left along the muzzle (owner 2026-10-28: Angel,
        # Sage, crossbow knight, Pontiff Knight, Gael miss; Elder Ghru's magic goes straight up, Pursuer's into the ground).
        b["isEnableAutoHoming"] = 1
        # -1 means "use the row's own 射程距離 (dist)", and 0 means "no target at all" (NR paramdef). Every DS2 bullet
        # was written with dist 0 (ds2_params.bullet_row), so -1 resolved to a 0 m target range: the search row and all
        # the homing below were dead and the shot flew straight out of the muzzle (owner: "projectiles not aimed at
        # the player"). An explicit range matching the search row makes it independent of dist for DS2 and DS3 alike.
        b["nolockTargetDist"] = float(DS3_SEARCH_ROW["set"]["eye_dist"])
        fan = b.get("numShoot", 1) > 1 or b.get("shootAngleInterval") or b.get("shootAngleXInterval")
        if not b.get("homingAngle"):
            b["homingAngle"] = 90 if fan else 360
            b["hormingStopRange"] = max(b.get("hormingStopRange", 0), 2.5)
            aimed += 1
        # The source aims these at launch through the shooter's lock-on; a DLL-driven NPC has none, so the bullet has to
        # turn onto the player itself, early and hard, then fly straight (still dodgeable): the rule measured on the RoR2
        # roster (ROR2_BATCH_PROGRESS.md "Aiming": 0 -> 5 / 9 / 29 hits). 90-360 deg/s could not turn a 65 m/s bolt
        # (Angel: ~10 m turn radius) or a shot leaving a raised muzzle (Elder Ghru, crossbow, Lorian, every DS2 shot:
        # 0 hits in the 2026-10-30 smoke test).
        speed = max(b.get("initVellocity", 0), b.get("maxVellocity", 0))
        if speed >= 8:
            if fan:  # keep the source spread in yaw, correct the pitch only
                if not b.get("shootAngleXInterval"):
                    b["homingAngleX"] = 900
            else:
                fast = speed >= 40
                b["homingAngle"] = max(b["homingAngle"], 2400 if fast else 900)
                b["hormingStopRange"] = max(b.get("hormingStopRange", 0), 0.3 if fast else 3.0)
    if any(r["param"] == "Bullet" and r["set"].get("autoSearchNPCThinkID") == DS3_SEARCH_THINK for r in spec) and DS3_SEARCH_ROW not in spec:
        spec.append(DS3_SEARCH_ROW)
    return aimed


def enemy_team(spec, cfg=None):
    """DS2 / DS3 NpcParam rows -> team 6 'Enemy'. The shared donor (NpcParam 46000000) is team 9 'Hostile Ally', whose
    members hit one another: one Ruin Sentinel's swing also hit the next Sentinel (owner 2026-10-28). Roster 'team_type'
    overrides it per model."""
    team = (cfg or {}).get("team_type", 6)
    for r in spec:
        if r["param"] == "NpcParam":
            r["set"]["teamType"] = team
    return team


def resident_effects(npcs, extra=()):
    """(DS3 effect id, dummy) of always-on visuals: the NpcParam's own SpEffects -> SpEffectVfxParam midst effects (Vordt
    11920 -> 622400 @ 200 body frost, 622402 @ 10 mace frost), plus SpEffects the map script adds at fight start
    (roster 'resident_speffects': Pontiff's burning / dark swords 10640 / 10641, m37 event 13705886). Phase SpEffects
    are not resident."""
    npc_rows, sp, vfx = ds3_params.table("NpcParam"), ds3_params.table("SpEffectParam"), ds3_params.table("SpEffectVfxParam")
    found = set()
    # Only SpEffects every variant of the model has: the visuals become per-clip TAE effects, and the clips are shared,
    # so one variant's own effect showed on all of them (the red-eyed watcher's 12242 -> 630462 put its red sword on
    # every Abyss Watcher, owner 2026-10-28).
    own = [{e for k, e in npc_rows[n].items() if k.lower().startswith("speffectid")} for n in dict.fromkeys(npcs)]
    effects = sorted(set.intersection(*own) if own else set()) + list(extra)
    for e in effects:
        if e <= 0 or e not in sp:
            continue
        for field in ("vfxId", "vfxId1", "vfxId2", "vfxId3", "vfxId4", "vfxId5", "vfxId6", "vfxId7"):
            v = vfx.get(sp[e].get(field, -1))
            if v and v.get("midstSfxId", -1) > 0:
                found.add((v["midstSfxId"], v["midstDmyId"] if v.get("midstDmyId", -1) > 0 else 220))
    return sorted(found)


def area_scaling(npc_id):
    """The DS3 area-scaling SpEffect (70xx) on the NpcParam row: HP rate and per-element attack power rates."""
    npc, sp = ds3_params.table("NpcParam")[npc_id], ds3_params.table("SpEffectParam")
    out = {"id": None, "hp": 1.0, **{k: 1.0 for k in ATK_RATES}}
    for k, e in npc.items():
        if k.lower().startswith("speffectid") and 7000 <= e < 8000 and e in sp:
            out["id"] = e
            out["hp"] *= sp[e].get("maxHpRate", 1.0)
            for field, rate in ATK_RATES.items():
                out[field] *= sp[e].get(rate, 1.0) or 1.0
    return out


def context(v, ph=None):
    """ds3_goal_eval context: think id, the variant's / phase's own SpEffects (incl. the NpcParam's resident ones, e.g.
    Crystal Sage's 10558 that gates his split teleport), HP range, map hit radius."""
    npc = ds3_params.table("NpcParam")[v["npc"]]
    own = ({e for k, e in npc.items() if k.lower().startswith("speffectid") and e > 0} | set(v.get("effects", [])))         - set(v.get("exclude_effects", []))  # resident states the fight starts out of (the Mimic's chest disguise 5405)
    if ph is None:
        return goal_eval.Context(think=v["think"], effects=own, radius=npc["hitRadius"],
                                 hp=tuple(v.get("hp_range", (0.0, 1.0))))
    return goal_eval.Context(think=v["think"], effects=own | set(ph.get("effects", [])),
                             radius=npc["hitRadius"], hp=(0.0, ph["below_hp"]))


STATUS = ("poizonAttackPower", "diseaseAttackPower", "bloodAttackPower", "freezeAttackPower", "curseAttackPower")
STATUS_BASE = 66000000  # private clones: STATUS_BASE + status index * 10000 + build-up (shared by every DS3 import)
_native = {}


def native_table(name):
    if name not in _native:
        rows = read_json(ROOT / f"extracted/nightreign/params/{name}.json")
        _native[name] = {r["id"]: r.get("fields", r) for r in (rows["rows"] if isinstance(rows, dict) else rows)}
    return _native[name]


def status_effect(ds3_effect, statuses, rows):
    """Nightreign SpEffect for a DS3 on-hit status build-up (poison / toxic / bleed / frost / curse = deathblight):
    the native row with the same id and build-up (DS3 and Nightreign share these families, e.g. frost 24008 = 90),
    else a native row of that status with the same build-up, else a private clone of the status's most used native
    hit row with the DS3 value (procs, icons and visuals stay native)."""
    sp, atk = native_table("SpEffectParam"), native_table("AtkParam_Npc")
    (field, value), = list(statuses.items())[:1]
    if sp.get(ds3_effect, {}).get(field) == value:
        return ds3_effect
    same = sorted(i for i, f in sp.items() if f.get(field) == value and not any(f.get(o) for o in STATUS if o != field))
    used = {}
    for f in atk.values():
        for k in range(5):
            e = f.get(f"spEffectId{k}", -1)
            if e in sp and sp[e].get(field, 0) > 0:
                used[e] = used.get(e, 0) + 1
    hit = [i for i in same if i in used]
    if hit:
        return hit[0]
    donor = max(used, key=used.get)
    new = STATUS_BASE + STATUS.index(field) * 10000 + int(value)
    if not any(r["param"] == "SpEffectParam" and r["id"] == new for r in rows):
        rows.append({"param": "SpEffectParam", "id": new, "copy_from": donor, "name": f"DS3 {field} {value}", "set": {field: value}})
    return new


def apply_statuses(rows, attack_base):
    """On-hit status build-up of every converted DS3 attack (DS3 AtkParam spEffect0..4 -> native spEffectId0..4)."""
    ds3_atk, ds3_sp = ds3_params.table("AtkParam_Npc"), ds3_params.table("SpEffectParam")
    applied = {}
    for r in list(rows):
        if r["param"] != "AtkParam_Npc" or not attack_base <= r["id"] < attack_base + 100000000:
            continue
        src = ds3_atk.get(r["id"] - attack_base, {})
        slot = 0
        for k in range(5):
            e = src.get(f"spEffect{k}", -1)
            statuses = {f: ds3_sp[e][f] for f in STATUS if e in ds3_sp and ds3_sp[e].get(f, 0)}
            if statuses and slot < 5:
                r["set"][f"spEffectId{slot}"] = status_effect(e, statuses, rows)
                applied[r["id"] - attack_base] = {"ds3": e, "native": r["set"][f"spEffectId{slot}"], **statuses}
                slot += 1
    return applied


def apply_bullet_statuses(rows, bullet_base):
    """On-hit status build-up carried by DS3 Bullet rows themselves (spEffectId0..4: frost breaths, curse / poison
    clouds; owner 2026-12-08 "breath does nothing": the shared converter zeroed them because DS3 ids are not native).
    Status build-ups map through status_effect(); other bullet effects (heals, buffs, scripted states) stay off."""
    ds3_bullet, ds3_sp = ds3_params.table("Bullet"), ds3_params.table("SpEffectParam")
    applied = {}
    for r in list(rows):
        if r["param"] != "Bullet" or not bullet_base <= r["id"] < bullet_base + 100000000:
            continue  # each variant's own block: ds3_params.source(variant) = DS3_ATK_BASE + variant x 100000000
        src = ds3_bullet.get(r["id"] - bullet_base)
        if not src:
            continue
        slot = 0
        for k in range(5):
            e = src.get(f"spEffectId{k}", -1)
            statuses = {f: ds3_sp[e][f] for f in STATUS if e in ds3_sp and ds3_sp[e].get(f, 0)}
            if statuses and slot < 5:
                r["set"][f"spEffectId{slot}"] = status_effect(e, statuses, rows)
                applied[r["id"] - bullet_base] = {"ds3": e, "native": r["set"][f"spEffectId{slot}"], **statuses}
                slot += 1
    return applied


def scale_rows(rows, scaling, hp_source, kind, hp_scale=None):
    """Area scaling (source game HP / damage as fought) plus the importer's kind multiplier on the built rows."""
    source_attacks = ds3_params.table("AtkParam_Npc")
    for r in rows:
        if r["param"] == "NpcParam":
            r["set"]["hp"] = max(1, round(hp_source * scaling["hp"] * (hp_scale or HP_SCALE[kind])))
        elif r["param"] == "AtkParam_Npc":
            # The shared Sekiro converter has no dark-damage input. DS3 does:
            # retain it in Nightreign's corresponding fifth elemental channel.
            source_id = (r["id"] - 1100000000) % 100000000
            dark = source_attacks.get(source_id, {}).get("atkDark", 0)
            if dark:
                r["set"]["atkDark"] = dark
            for field in ATK_RATES:
                if r["set"].get(field):
                    r["set"][field] = round(r["set"][field] * scaling[field])


def build(key, install=False, skip_tool_build=False):
    cfg, ordinal = model_cfg(key)
    chr_id, dst, size = cfg["chr"], cfg["dst"], cfg["size"]
    if not DST_BLOCK[0] <= int(dst[1:]) <= DST_BLOCK[1]:
        raise ValueError(f"{dst} is outside the reserved DS3 block c{DST_BLOCK[0]}-c{DST_BLOCK[1]}")
    work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = Ds3Build(chr_id, work)
    report = {"model": key, "source": chr_id, "dst": dst, "size": size, "status": "building", "steps": b.steps, "limitations": []}
    try:
        if not skip_tool_build:
            b.run("dotnet", "build", ROOT / "tools/NrTool/NrTool.csproj", "-c", "Release", "-o", TOOL.parent, "--no-restore")
        if b.nr("list", rf"^/chr/{dst}\.").stdout.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        variants = cfg["variants"]
        goals = sorted({v["goal"] for v in variants} | {ph["goal"] for v in variants for ph in v.get("phases", [])})
        src = ds3_extract.extract(chr_id, goals)
        tae = read_json(src / "tae.json")
        manifest = src / "export/clips/manifest.json"
        clips = {c["anim_id"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        native_clips = src / f"nr_animations_{dst}"
        if not native_clips.exists() or not any(native_clips.glob("a*.hkx")):
            b.nr("nr-anims", src / "export/clips", dst, native_clips)

        # Controller tables: every variant and phase evaluated against its own context.
        ai_tables, phase_tables, style_tables, essential, ranked, required = {}, {}, {}, [], [], set()

        def table(v, ph=None):
            group = ph["group"] if ph else v["group"]
            ai, loco = ds3_ai.build(chr_id, ph["goal"] if ph else v["goal"], group, (ph or v).get("goal_name"), size,
                                    (ph or v).get("loco"), ctx=context(v, ph), prefer_map=v.get("map"),
                                    activate_weights=(ph or v).get("activate_weights"))
            core = [ai["idle"], ai["death"], ai["walk"], ai["run"], *ai["turn"].values(),
                    *(ai["reposition"][k] for k in ("step_back", "strafe_left", "strafe_right", "leave")), loco["posture_break"]]
            essential.extend(core)
            weight = {k: max(band["weights"].get(k, 0) for band in ai["bands"]) for k in ai["attacks"]}
            for head in sorted((k for k in ai["attacks"] if k.startswith("9")), key=lambda k: -weight[k]):
                ranked.append((weight[head], ai["attacks"][head]["animation"]))
                for branch in ai["attacks"][head].get("combo_branches", []):
                    ranked.extend((weight[head], ai["attacks"][str(c)]["animation"]) for c in branch["clips"])
            required.update(core, (a["animation"] for a in ai["attacks"].values()))
            return ai, loco
        # Weapon variants: the clip group whose animations keep this variant's own weapon bones at full scale and hold
        # its goal's clips (tools/ds3/ds3_groups.py; DS3's compiled HKS picks it). Pinned groups stay.
        report["variant_groups"] = {}
        for v in variants:
            # not bosses (their groups are reviewed by hand) and not style variants (their root table is group 0 by
            # definition: Soul of Cinder's LargeSword, the wingless Corvian)
            if v["group"] == 0 and not v.get("group_locked") and not v.get("phases") and not v.get("styles") and v["kind"] != "boss":
                g, why = ds3_groups.variant_group(chr_id, v["npc"], 0, v["goal"], v.get("map"))
                report["variant_groups"][v["id"]] = {"group": g, **{k: val for k, val in why.items() if k in ("coverage", "scores", "reason")}}
                v["group"] = g
        for follow in followup_clips(cfg):
            required.add(follow)
            essential.append(follow)
        with ds3_params.source():
            for v in variants:
                ai_tables[v["id"]] = table(v)
                phase_tables[v["id"]] = []
                for ph in v.get("phases", []):
                    pai, ploco = table(v, ph)
                    required.update(ph.get("transition", []))
                    essential.extend(ph.get("transition", []))
                    phase_tables[v["id"]].append((ph, pai, ploco))
                # Weapon styles (Soul of Cinder): the switch goal's branch per style SpEffect, on the style's clip group;
                # 'root' styles return to the variant's own table.
                style_tables[v["id"]] = []
                for st in v.get("styles", []):
                    required.add(st["clip"])
                    essential.append(st["clip"])
                    if st.get("root"):
                        style_tables[v["id"]].append((st, None, None))
                        continue
                    sai, sloco = table(v, {"goal": v["goal"], "goal_name": st["goal_name"], "group": st["group"],
                                           "effects": st.get("effects", []), "below_hp": v.get("hp_range", (0.0, 1.0))[1]})
                    style_tables[v["id"]].append((st, sai, sloco))
        primary_ai, primary_loco = ai_tables[variants[0]["id"]]
        graph_roles, states = sekiro.roles(clips, variants[0]["group"], size, primary_loco)
        grabs_path = ROOT / "data/ds3_grabs.json"
        grabs = read_json(grabs_path)["models"].get(key, []) if grabs_path.exists() else []
        grabs = [g for g in grabs if g["owner"] in clips]
        grab_states = set()
        grab_aliases = {}
        source_tae_ids = {a["id"] for a in tae}
        for owner in sorted({g["owner"] for g in grabs}):
            # Distinct catches can share an owner motion (Mimic 4100), while
            # ThrowParam selects their original, distinct player receivers.
            kill = owner + 1 if owner + 1 in clips else owner
            for sid, motion, extra in ((owner, owner, {}), (owner + 1, kill, {}), (owner + 2, kill, {}), (owner + 3, owner, {"pose_at": 0})):
                graph_roles[str(sid)] = {"to": motion, "state_id": sid, "native_only": True, "role": "original DS3 grab owner", **extra}
                grab_states.add(sid)
                if sid not in source_tae_ids:
                    grab_aliases[str(sid)] = motion
        for v in variants:
            if grabs:
                v["grab_slots"] = sorted({g["slot"] for g in grabs})
                v["grab_owner_clips"] = sorted({g["owner"] for g in grabs})
                v["grab_type_slots"] = {str(g["source_type"]): g["slot"] for g in grabs}
        report["grabs"] = grabs

        # Donors (the reviewed native donors of the Sekiro roster).
        donor = work / "donor"
        for name in (f"{CHR_DONOR}.chrbnd", f"{CHR_DONOR}.anibnd", f"{CHR_DONOR}_div00.anibnd", "c4350.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = BEHAVIOR_DONOR[size]
        if bdonor not in (CHR_DONOR, "c4350"):
            b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        template_tae = donor / f"{TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{TEMPLATE_DONOR[size]}.tae"
        dchr, danim = donor / f"{CHR_DONOR}.chrbnd.dcx.unpacked", donor / f"{CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", CHR_DONOR, dst, stage)
        if bdonor != CHR_DONOR:
            b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]

        # Model, skeleton, physics.
        files = src / "files"
        textures = [files / f"{chr_id}.texbnd.dcx", files / f"{chr_id}.chrbnd.dcx"]
        for other in cfg.get("texture_sources", []):
            ds3_extract.ds3_source.character(other)
            textures += [MIRROR / f"chr/{other}.texbnd.dcx", MIRROR / f"chr/{other}.chrbnd.dcx"]
        common = MIRROR / "parts/common_body.tpf.dcx"
        textures += [common] if common.exists() else []
        # DS3 system textures materials name directly (the Ringed Knight's 'hole' material: Other\SysTex\holeblack_a)
        systex = ds3_extract.ds3_source.fetch("/other/systex.tpf.dcx")
        textures += [Path(systex)] if systex and Path(systex).exists() else []

        # Emissive maps far brighter than DS3's usual accents bloom white in Nightreign: roster 'emissive_gain'
        # {texture stem: linear gain} scales them inside bb-model (the Angel's wings, owner 2026-10-26).
        gains = cfg.get("emissive_gain", {})
        sekiro.ENV["NR_EMISSIVE_GAIN"] = ";".join(f"{k}={v}" for k, v in gains.items())
        sekiro.ENV["NR_SOURCE_REFLECTANCE"] = "1" if cfg.get("source_reflectance") else "0"

        def model(sources):
            return b.nr("bb-model", files / f"{chr_id}.chrbnd.dcx", ";".join(str(p) for p in sources if p.exists()),
                        MIRROR / "mtd/allmaterialbnd.mtdbnd.dcx", donor / f"{CHR_DONOR}.chrbnd.dcx", work, dst, src / "export/skeleton.json",
                        *([src / "export/bone_reassign.json"] if (src / "export/bone_reassign.json").exists() else []), allow_fail=True)
        result = model(textures)
        if result.returncode:
            # Textures shared from another character's binder (Pus of Man wears c1109_*): add those binders, once.
            others = sorted(set(re.findall(r"(?<![0-9A-Za-z_])(c\d{4})_\w+", result.stdout + result.stderr)) - {chr_id})
            if not others or "Missing source textures" not in result.stdout + result.stderr:
                raise RuntimeError(f"bb-model failed: {(result.stdout + result.stderr)[-1500:]}")
            for other in others:
                ds3_extract.ds3_source.character(other)
                textures += [MIRROR / f"chr/{other}.texbnd.dcx", MIRROR / f"chr/{other}.chrbnd.dcx"]
            report["texture_sources_added"] = others
            result = model(textures)
            if result.returncode:
                raise RuntimeError(f"bb-model failed: {(result.stdout + result.stderr)[-1500:]}")
        # Texture gate: every material must resolve an albedo (DS3's later '<shader>_snp_..._AlbedoMap_0' sampler names were
        # unknown to the converter and left Yhorm / Aldrich / Old Demon King / the Watchers untextured in game, 2026-10-26).
        untextured = [m["name"] for m in read_json(work / "model_report.json")["materials"] if not any(x.startswith("g_Diffuse=") for x in m["slots"])]
        report["untextured_materials"] = untextured
        if untextured:
            raise RuntimeError(f"materials without an albedo texture: {untextured}")
        # Offline pose gate: every skinned vertex posed at the skeleton's reference pose with the converted bind must stay
        # within 0.35 m (broken rigs showed 4.6 m, the spikes the owner saw in game 2026-10-26).
        # The check compares each converted mesh with the same mesh of the original model posed the same way: conversion
        # may not add displacement (some source meshes, e.g. Oceiros' hidden '#01#' weapon, already move at rest).
        b.nr("flver-skin-check", files / f"{chr_id}.chrbnd.dcx", src / "export/skeleton.json", work / "skin_check_source.json", 999,
             allow_fail=True)
        b.nr("flver-skin-check", work / f"{dst}.flver", src / "export/skeleton.json", work / "skin_check.json", 999)
        converted_check, source_check = read_json(work / "skin_check.json"), read_json(work / "skin_check_source.json")
        worse = [(m["material"], round(m["max_m"], 3), round(o["max_m"], 3)) for m, o in zip(converted_check["meshes"], source_check["meshes"])
                 if m["max_m"] > 0.35 and m["max_m"] > o["max_m"] + 0.05]
        report["skin_check"] = {"worst_m": converted_check["worst_m"], "source_worst_m": source_check["worst_m"], "worse_meshes": worse}
        if worse or len(converted_check["meshes"]) != len(source_check["meshes"]):
            raise RuntimeError(f"converted model poses worse than the original (mesh, converted m, source m): {worse}")
        report["dummy_check"] = dummy_check(b, files / f"{chr_id}.chrbnd.dcx", work / f"{dst}.flver", work)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "export/skeleton.json", dst, work / "skeleton.hkx")
        # Hurtboxes: capsules fitted to the model's own skin (tools/ds3/mesh_ragdoll.py) through the native ragdoll
        # builder; the humanoid preview left Aldrich / Midir / the Sand Worm hittable only where bone names matched.
        b.nr("flver-mesh-dump", work / f"{dst}.flver", work / "mesh_dump_physics.json")
        ok = not b.run(PY, ROOT / "tools/ds3/mesh_ragdoll.py", chr_id, work / "mesh_dump_physics.json", work / "ragdoll_skin.json",
                       allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{CHR_DONOR}.hkx", work / "ragdoll_skin.json", work / "skeleton.hkx",
                             work / "physics.hkx", allow_fail=True).returncode
        report["physics"] = "skin-fitted ragdoll" if ok else "native capsule preview"
        if not ok:
            b.nr("nr-physics-preview", dchr / f"{CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
            report["limitations"].append("physics: native capsule preview (skin-fitted ragdoll failed)")
        b.run(PY, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if ok and (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        if size == "large":
            write_json(work / "dummy_copies.json", {"copies": {"230": 220, "242": 220}})
            b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True)

        # Animations and events.
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{CHR_DONOR}_div00.anibnd.dcx", danim / f"{CHR_DONOR}_div00.blf", anibnd, native_clips, dst, stage / "chr")
        event_map = read_json(EVENT_MAP)
        if grabs:
            event_map["aliases"] = grab_aliases
            event_map["events"]["304"] = {"to": 304, "meaning": "paired throw damage judge", "copy_ranges": [[4, 4]],
                "native_template": str(ROOT / "extracted/sekiro/c5020/native_grab/c4630.anibnd.dcx")}
        mask_template = str(donor / "c4350.anibnd.dcx.unpacked/c4350.tae")
        for t in ("233", "711", "713"):
            if "to" in event_map["events"].get(t, {}):
                event_map["events"][t]["native_template"] = mask_template
        write_json(work / "eventmap.json", event_map)
        b.nr("nr-tae", files / f"{chr_id}.anibnd.dcx", danim / f"{CHR_DONOR}.tae", work / "eventmap.json", dst, anibnd, work / "tae_report.json")
        report["tae"] = read_json(work / "tae_report.json")
        donor_tae = bdir / f"{bdonor}.tae" if (bdir / f"{bdonor}.tae").exists() else template_tae
        lengths = sekiro.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
        durations = {c["anim_id"]: c["duration"] for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        for s in states:
            donor_len = lengths.get(s["native_animation"], 0)
            s["time_scale"] = round(min(4.0, max(0.05, durations[s["animation"]] / donor_len)), 4) if donor_len > 0 else 1.0
            s["event_types"] = [0, 67]
        tae_ids = {a["id"] for a in tae}  # clips without a source TAE entry (Gael 8500) carry no events to replace
        states = [s for s in states if s["native_animation"] in lengths and s["animation"] in tae_ids]
        if states:
            write_json(work / "native_states.json", {"states": states})
            b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")

        # Params per variant (DS3 rows through the Sekiro builder), projectile releases.
        spec, projectile_events, variant_reports = [], {}, {}
        for index, v in enumerate(variants):
            with ds3_params.source(v.get("attack_index", index)) as sp:
                ai, _ = ai_tables[v["id"]]
                used = {a["animation"] for a in ai["attacks"].values()}
                for _, pai, _ in phase_tables[v["id"]]:
                    used |= {a["animation"] for a in pai["attacks"].values()}
                # style tables' clips too: Soul of Cinder's spells live in his Magician / CurvedBlade tables and had no
                # converted bullets at all ("most magic attacks do no damage", owner 2026-10-26)
                for _, sai, _ in style_tables[v["id"]]:
                    if sai:
                        used |= {a["animation"] for a in sai["attacks"].values()}
                # Private behavior variation per variant (source variations collide with native Nightreign rows: NR
                # has its own c5110 with variation 51100): BehaviorParam 2<variation><judge>.
                variation = v.get("variation", int(dst[1:]) * 10 + index)
                rows, info = sp.variant_rows({**v, "size": size, "index": index, "variation": variation}, dst, tae, used)
                # hp_from_npc: an actor whose damage the source refers to another row's pool (Gael's cloaked phase)
                pool = v.get("hp_from_npc", v["npc"])
                scaling = area_scaling(pool)
                scale_rows(rows, scaling, sp.table("NpcParam")[pool]["hp"], v["kind"], v.get("hp_scale"))
                info["statuses"] = apply_statuses(rows, sp.ATK_BASE)
                info["bullet_statuses"] = apply_bullet_statuses(rows, sp.ATK_BASE)
                info["hp"] = next(r["set"]["hp"] for r in rows if r["param"] == "NpcParam")
                info["area_scaling"] = scaling
                phantom_id = sp.table("NpcParam")[v["npc"]].get("PhantomParamId", -1)
                if phantom_id > 0:
                    phantom_path = ds3_params.PARAMS / "PhantomParam.json"
                    if not phantom_path.exists():
                        ds3_extract.ds3_source.params()
                    phantom = next(r["fields"] for r in read_json(phantom_path)["rows"] if r["id"] == phantom_id)
                    phantom_native = 96900 + phantom_id
                    rows.append({"param": "PhantomParam", "id": phantom_native, "copy_from": 1,
                                 "name": f"DS3 spectral appearance {phantom_id}",
                                 "set": {k: val for k, val in phantom.items() if not k.lower().startswith("pad")}})
                    next(r for r in rows if r["param"] == "NpcParam")["set"]["phantomShaderId"] = phantom_native
                spec.extend(rows)
                variant_reports[v["id"]] = info
                for anim, judges in info["projectile_events"].items():
                    projectile_events.setdefault(anim, set()).update(judges)
        with ds3_params.source() as sp:
            backstab = cfg.get("backstab", size == "human" and all(v["kind"] == "enemy" for v in variants))
            receivers = {"backstab": sekiro.first_clip(clips, variants[0]["group"], (12000,)) or 12000,
                         "riposte": sekiro.first_clip(clips, variants[0]["group"], (12100,)) or 12100}
            spec.extend(sp.receiver_rows(dst, size, receivers, backstab))
        report["backstab"] = backstab
        if grabs:
            spec.extend(sekiro.sekiro_params.grab_pair_rows(dst, grabs))
        if projectile_events:
            template = PROJECTILE_TEMPLATE[size]
            write_json(work / "projectile_events.json", {"template_animation": template[0], "template_judge": template[1],
                       "source_layout": "SDT", "force_enable": True,
                       "animations": {k: sorted(s) for k, s in projectile_events.items()}})
            b.nr("tae-projectiles", files / f"{chr_id}.anibnd.dcx", template_tae, work / "projectile_events.json", anibnd,
                 work / "projectile_events_report.json")

        report["aimed_bullets"] = aim_bullets(spec)
        report["team_type"] = enemy_team(spec, cfg)

        # Original effects (TAE event 96 + bullet visuals) -> per-character native sfx binder.
        if not cfg.get("skip_vfx"):
            try:
                bullet_fx = {v for r in spec if r["param"] == "Bullet" for v in r.get("source_sfx", {}).values() if v and v > 0}
                resident = resident_effects([v["npc"] for v in variants], cfg.get("resident_speffects", []))
                bullet_fx |= {fx for fx, _ in resident}
                report["vfx"] = ds3_vfx.stage(files / f"{chr_id}.anibnd.dcx", dst, ordinal, tae, clips, anibnd,
                                              donor / f"{CHR_DONOR}.anibnd.dcx", work, stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx",
                                              extra=bullet_fx, persistent={fx for fx, _ in resident})
                fx_map = {int(k): val for k, val in report["vfx"].get("mapping", {}).items()}
                points = [{"ffx": fx_map[fx], "dummy": dmy} for fx, dmy in resident if fx in fx_map]
                if points:  # always-on original body / weapon visuals (Vordt's frost mist and mace frost)
                    deaths = {a["death"] for a, _ in ai_tables.values()} | {loco["dead"] for _, loco in ai_tables.values()}
                    write_json(work / "durations.json", {"animations": [{"id": c["anim_id"], "duration": c["duration"]}
                               for c in read_json(manifest)["clips"] if c["status"] == "ok"]})
                    write_json(work / "resident_ffx.json", {"comment": "original DS3 resident SpEffect visuals",
                               "template_animation": 1701, "template_ffx": 1651, "template_dummy": 960, "effects": points,
                               "exclude_animations": sorted(d for d in deaths if d)})
                    b.nr("tae-ffx", anibnd, donor / "c4350.anibnd.dcx.unpacked/c4350.tae", work / "resident_ffx.json",
                         work / "durations.json", work / "resident_ffx_report.json")
                    report["resident_effects"] = points
                for r in spec:  # DS3 visuals only; an unsupported source effect never gets a substitute.
                    s = r.get("source_sfx", {})
                    if r["param"] == "Bullet":
                        with ds3_params.source() as sp:
                            r["copy_from"] = sp.VISUALS["emitter"]
                        r["set"].update({k: fx_map.get(val, -1) for k, val in s.items()})
                report["missing_bullet_effects"] = sorted(bullet_fx - set(fx_map))
                print(f"VFX {chr_id}: {len(report['vfx']['converted'])} effects, {len(report['vfx']['skipped'])} skipped", flush=True)
            except Exception as error:  # effects are additive; never block the character on them
                report["vfx"] = {"status": "failed", "error": str(error)[-1500:]}
                print(f"WARNING VFX {chr_id} failed: {str(error)[-400:]}", flush=True)

        # Graph: native roles + forced request slots for every controller clip.
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        write_json(work / "graph_map.json", {"comment": "Generated by tools/ds3/build_ds3_enemy.py", "event_slot_prefix": "Event2",
                                             "roles": graph_roles,
                                             "request_priority": list(dict.fromkeys(essential + [c for _, c in sorted(ranked, key=lambda r: -r[0])] + sorted(required)))})
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", native_clips, work / "graph_report.json")
        requests = read_json(work / "anim_requests.json")
        requestable = {int(k) for k in requests}
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # Sounds.
        try:
            report["audio"] = {k: val for k, val in ds3_audio.build(chr_id, dst, stage / "audio").items() if k != "clips"}
        except FileNotFoundError as error:
            report["audio"] = {"status": "missing", "error": str(error)}

        # Definitions.
        clip_rows = {c["anim_id"]: c for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        animations = [{"id": i, "name": f"original DS3 {clip_rows[i]['nr_name']}", "duration": clip_rows[i]["duration"],
                       "loop": i % 1000000 in (0, 20, 2000, 2001, 2002, 2003, 2100), "request": requests.get(str(i), -1)}
                      for i in sorted(clip_rows)]
        for role in graph_roles.values():
            sid = role.get("state_id")
            if sid is not None and not any(a["id"] == sid for a in animations):
                animations.append({"id": sid, "name": f"native paired state (original {role['to']})",
                                   "duration": clip_rows[role["to"]]["duration"], "loop": False, "request": -1})
        definitions = {}
        reach = {}
        for v in variants:
            reach[v["id"]] = attack_reach.analyse(chr_id, v["npc"], None, work / f"{dst}.flver")
        for v in variants:
            ai, loco = ai_tables[v["id"]]
            stationary = (v.get("loco") or {}).get("walk") is not None and (v.get("loco") or {}).get("walk") == ai["idle"]
            if not stationary:  # a stationary actor (Sand Worm) cannot close in: it keeps its source ranges
                fit_reach(ai, reach[v["id"]])
            else:
                for a in ai["attacks"].values():
                    a["min"], a["max"] = 0, 99
            for _, pai, _ in phase_tables[v["id"]] + [t for t in style_tables[v["id"]] if t[1]]:
                fit_reach(pai, reach[v["id"]])
            finalize(ai, loco, requestable, clips, size, variant_reports[v["id"]]["hp"], v["kind"], tae, reach[v["id"]])
            ai["critical_reactions"] = sorted(grab_states)
            attach_effects(ai, cfg.get("attack_effects", {}), cfg.get("attack_followups"))
            calm_state_picks(ai, tae, cfg, v)
            phase_files = {}
            if phase_tables[v["id"]]:
                ai["phases"] = []
                for i, (ph, pai, ploco) in enumerate(phase_tables[v["id"]], start=2):
                    finalize(pai, ploco, requestable, clips, size, variant_reports[v["id"]]["hp"], v["kind"], tae, reach[v["id"]])
                    pai["critical_reactions"] = sorted(grab_states)
                    attach_effects(pai, cfg.get("attack_effects", {}), cfg.get("attack_followups"))
                    phase_files[f"ai_phase{i}.json"] = pai
                    ai["phases"].append({"below_hp": ph["below_hp"], "transition": [t for t in ph.get("transition", []) if t in requestable],
                                         "config": f"ai_phase{i}.json", "source_goal": ph["goal"], "source_group": ph["group"],
                                         "source": ph.get("source", ""), **({"summons": ph["summons"]} if ph.get("summons") else {})})
            if style_tables[v["id"]]:
                ai["styles"] = []
                for st, sai, sloco in style_tables[v["id"]]:
                    if st["clip"] not in requestable:
                        continue
                    entry = {"clip": st["clip"], "source": st.get("source", "")}
                    if sai is not None:
                        finalize(sai, sloco, requestable, clips, size, variant_reports[v["id"]]["hp"], v["kind"], tae, reach[v["id"]])
                        sai["critical_reactions"] = sorted(grab_states)
                        attach_effects(sai, cfg.get("attack_effects", {}), cfg.get("attack_followups"))
                        entry["config"] = f"ai_style{st['clip']}.json"
                        entry["source_goal_name"] = st["goal_name"]
                        phase_files[entry["config"]] = sai
                    ai["styles"].append(entry)
            info = variant_reports[v["id"]]
            boss = {"id": v["id"], "display_name": v["name"], "source_game": "Dark Souls III", "kind": v["kind"], "origin": "import",
                    "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": v.get("spawnable", True),
                    "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                    "health_bar_name": v["name"], "test_arena": {"spawn_distance_m": v.get("spawn_distance_m", 6)},
                    "source": {"chr": chr_id, "npc_param": v["npc"], "think_param": v["think"], "battle_goal": v["goal"],
                               "goal_name": ai.get("source_goal_name"), "anim_group": v["group"], "effects": sorted(v.get("effects", [])),
                               "evidence": v.get("source", "")},
                    "controller": {"type": "import-table", "config": "ai.json"},
                    "pipeline": {"tool": "tools/ds3/build_ds3_enemy.py", "size": size, "hp": info["hp"], "source_hp": info["source_hp"],
                                 "area_scaling": info["area_scaling"], "statuses": info["statuses"], "poise": info["poise"], "skipped_judges": info["skipped"],
                                 "projectile_events": info["projectile_events"], "limitations": report["limitations"]},
                    "notes": f"Original model / textures / skeleton / {len(clip_rows)} clips; AI from {ai.get('source_goal_name')} "
                             f"({len([k for k in ai['attacks'] if k.startswith('9')])} heads, {len(phase_files) + 1} phase(s)); source hitboxes / "
                             "damage with DS3 area scaling. Gameplay testing by the owner pending."}
            boss.update(v.get("boss_overrides", {}))
            definitions[v["id"]] = (v, boss, ai, phase_files)
        report["variants"] = {k: {"hp": r["hp"], "attacks": len(definitions[k][2]["attacks"]), "phases": len(definitions[k][3]) + 1}
                              for k, r in variant_reports.items()}
        report["requestable"] = len(requestable)
        for r in spec:
            r.pop("source_sfx", None)
        check_ranges(spec)
        write_json(work / "spec.json", {"rows": spec})
        b.nr("param-check", work / "spec.json")
        report["status"] = "staged"
        # everything install_package needs, so a staged build can be installed later without rebuilding (--install-staged)
        write_json(work / "install_payload.json", {"key": key, "dst": dst, "stage": str(stage),
                   "definitions": {k: list(d) for k, d in definitions.items()}, "animations": animations})
        if install:
            install_package(cfg, dst, stage, work, definitions, animations, report)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error)[-3000:])
        raise
    finally:
        write_json(work / "build_report.json", report)
        print(work, report["status"], flush=True)
    return work


_nr_defs = {}
RANGES = {"s8": (-128, 127), "u8": (0, 255), "dummy8": (0, 255), "s16": (-32768, 32767), "u16": (0, 65535),
          "s32": (-2**31, 2**31 - 1), "u32": (0, 2**32 - 1)}


def nr_field_types(param):
    """{field: type} from Smithbox's Nightreign paramdef (AtkParam_Npc -> AtkParam)."""
    if param not in _nr_defs:
        import xml.etree.ElementTree as ET
        base = ROOT / "tools/smithbox/Assets/PARAM/NR/Defs"
        names = [param, param + "Param", param[:-5] if param.endswith("Param") else param, "AtkParam" if param.startswith("AtkParam_") else param]
        path = next((base / f"{n}.xml" for n in names if (base / f"{n}.xml").exists()), None)
        _nr_defs[param] = {} if path is None else {f.get("Def").split()[1].split(":")[0].split("[")[0]: f.get("Def").split()[0]
                                                    for f in ET.parse(path).getroot().iter("Field")}
    return _nr_defs[param]


def check_ranges(spec):
    """Every set value must fit its Nightreign field type (param-append converts with Convert.ChangeType and fails late)."""
    bad = []
    for r in spec:
        types = nr_field_types(r["param"])
        for k, v in r.get("set", {}).items():
            t = types.get(k)
            if t in RANGES and isinstance(v, (int, float)) and not RANGES[t][0] <= v <= RANGES[t][1]:
                bad.append(f"{r['param']} {r['id']} {k} ({t}) = {v}")
    if bad:
        raise ValueError("values outside their Nightreign field types: " + "; ".join(bad[:10]))


def dummy_check(b, source, converted, work):
    """Hitbox / effect dummies must keep their model-space bind placement through the conversion (a dummy under a node
    whose bind moved went 4 m off on Yhorm's weapon: attacks missed, owner test 2026-10-26)."""
    import numpy as np
    placed = []
    for model, name in ((source, "dump_source.json"), (converted, "dump_converted.json")):
        b.nr("flver-mesh-dump", model, work / name)
        d = read_json(work / name)
        worlds = [np.array(m).reshape(4, 4) for m in d["bind"]]
        seen, out = {}, {}
        for dm in d["dummies"]:
            k = (dm["id"], seen.setdefault(dm["id"], 0))
            seen[dm["id"]] += 1
            p = np.append(np.array(dm["position"]), 1.0)
            out[k] = (p @ worlds[dm["parent"]])[:3] if dm["parent"] >= 0 else p[:3]
        placed.append(out)
        (work / name).unlink()
    moved = sorted(((float(np.linalg.norm(placed[0][k] - placed[1][k])), k[0]) for k in placed[0] if k in placed[1]), reverse=True)
    if len(placed[0]) != len(placed[1]):
        raise RuntimeError(f"dummy count changed {len(placed[0])} -> {len(placed[1])}")
    if moved and moved[0][0] > 0.05:
        raise RuntimeError(f"dummies moved in conversion (m, id): {moved[:6]}")
    return {"dummies": len(moved), "worst_m": moved[0][0] if moved else 0.0}


def fit_reach(ai, reach):
    """Start every melee attack where its hitboxes connect (tools/ds3/attack_reach.py on the converted model): the source
    goal's approach constants assume DS3 engine spacing and missed in Nightreign (Yhorm's slam lands ~3 m ahead but was
    started from 10 m; Vordt's 3008 connects at 7.4-9.8 m but started closer: owner test 2026-10-26)."""
    offset = ai.get("distance_offset_m", 0.0)
    changed = {}
    for key, a in ai["attacks"].items():
        r = reach.get(str(a["animation"]))
        if not r or r.get("max") is None:
            continue
        # connects with the attacker stopped against the target: usable nearer than 'min' (attack_reach.py 'close')
        a["close_ok"] = bool(r.get("close"))
        if a.get("ranged"):
            # attack_reach measures hit*_Radius spheres on the model; a projectile's volume lives on Bullet.hitRadius
            # and its attack row's shapes are deliberately stripped (ds2_params.bullet_collision). Fitting a shot to
            # the melee contact of the same clip shrank the Pursuer's 65201010 from 4-30 m to 0.81-1.11 m and the
            # Looking Glass Knight's phantom summon from 4-8 m to 1.5-1.8 m: the source band is kept.
            continue
        if r["max"] - offset <= 0.05:
            # Every hit sphere of this clip stays inside the attacker's own body radius, so there is no measured band
            # to fit. The old `max(0.5, ...)` floor invented one and shipped [0, 0.3] for 55 attacks (10 of 16 fitted
            # Guardian Dragon attacks, whose offset is 8 m); the source AttackRange is kept instead and the case is
            # recorded so it can be judged rather than hidden.
            ai.setdefault("reach_inside_capsule", {})[key] = {"reach": [round(r["min"], 2), round(r["max"], 2)],
                                                              "body_radius": round(offset, 2),
                                                              "kept_source_range": [a["min"], a["max"]]}
            continue
        lo, hi = max(0.0, r["min"] - offset), r["max"] - offset
        # never from the outer edge: a player who keeps moving during the windup walks out of an edge hit (owner test
        # 2026-10-26: Pontiff's 3011 started at 10.0 of 3.5-10.0 m and only landed on a standing target)
        inner = lo + 0.6 * (hi - lo)
        new_max = min(a["max"], inner) if lo <= a["max"] <= hi else inner
        new_min = min(max(a["min"], lo), max(0.0, new_max - 0.3))
        if (new_min, new_max) != (a["min"], a["max"]):
            changed[key] = {"source": [a["min"], a["max"]], "reach": [round(lo, 2), round(hi, 2)]}
            a["min"], a["max"] = round(new_min, 2), round(new_max, 2)
    ai["reach_fitted"] = changed


def rear_turn_filter(ai, tae, reach):
    """Rear attacks (target behind, > 120 deg) skip the controller's turn clip, so keep only those whose clip really comes
    round before its first hit: a turn-around clip (root yaw > 2 rad by the first hit, tools/ds3/attack_reach.py) or TAE 224
    turn windows worth >= 120 deg before it. DS3 goals list ordinary forward attacks under 'target behind' too (the engine
    turned the NPC first); played as rear attacks they swung into empty air (owner 2026-10-27: Pontiff attacking before
    turning towards the player). Dropped ones fall back to the turn clip + a normal attack."""
    if "rear_attacks" not in ai:
        return
    by_id = {a["id"]: a for a in tae}
    kept, dropped = {}, {}
    for key, w in ai["rear_attacks"]["weights"].items():
        a = ai["attacks"].get(key)
        if not a:
            continue
        anim = a["animation"]
        clip = by_id.get(anim)
        first = min((e["start"] for e in clip["events"] if e["type"] in (1, 2)), default=None) if clip else None
        turn = sum(max(0.0, min(e1, first if first is not None else e1) - s0) * r for s0, e1, r in a.get("turn_schedule", []))
        if (reach or {}).get(str(anim), {}).get("target_behind") or turn >= 120:
            kept[key] = w
        else:
            dropped[key] = round(turn)
    ai["rear_attacks"]["weights"] = kept
    ai["rear_attacks"]["dropped_forward_attacks"] = dropped
    if not kept:
        ai["rear_dropped"] = ai.pop("rear_attacks")


def finalize(ai, loco, requestable, clips, size, hp, kind, tae=(), reach=None):
    """Drop actions without request slots (reported), prune bands / branches, add stagger and reactions."""
    dropped = sorted(k for k, a in ai["attacks"].items() if a["animation"] not in requestable)
    for k in dropped:
        ai["attacks"].pop(k)
    for band in ai["bands"]:
        band["weights"] = {k: w for k, w in band["weights"].items() if k in ai["attacks"]}
    ai["bands"] = [band for band in ai["bands"] if sum(band["weights"].values()) > 0]
    if "rear_attacks" in ai:
        ai["rear_attacks"]["weights"] = {k: w for k, w in ai["rear_attacks"]["weights"].items() if k in ai["attacks"]}
        if not ai["rear_attacks"]["weights"]:
            ai.pop("rear_attacks")
    ai["reposition_odds"] = {k: o for k, o in ai["reposition_odds"].items() if k in ai["attacks"]}
    for a in ai["attacks"].values():
        for br in a.get("combo_branches", []):
            br["clips"] = [c for c in br["clips"] if str(c) in ai["attacks"]]
        a["combo_branches"] = [br for br in a.get("combo_branches", []) if br["clips"]]
        if not a["combo_branches"]:
            a.pop("combo_branches")
            a.pop("combo_require_range", None)
    ai["reactions"] = sorted((set(ai["reactions"]) | {loco["posture_break"]}) & requestable)
    share = {"boss": 0.5, "miniboss": 0.35, "enemy": 0.25}[kind]
    # Bosses: no controller poise break (it opens critical hits; DS3 bosses like Lorian cannot be riposted: owner
    # 2026-10-26 "he gets repos too easy"). Minibosses / enemies keep it.
    if kind != "boss" and loco["posture_break"] in ai["reactions"] and loco["posture_break"] != ai["idle"]:
        ai["stagger"] = {"threshold": max(60, round(hp * (0.30 if size == "large" else share))), "clips": [loco["posture_break"]],
                         "reset_time": 8.0 if size == "large" else 6.0,
                         "comment": "Controller poise-break approximation (DS3 super armor / poise). Critical eligibility comes from the native states."}
    # The clip's own turn-speed windows (TAE 224) up to its last hit: the controller turns on them during the attack
    # (owner 2026-10-26: "getting behind him makes his attacks all miss" - Pontiff tracks at 180-360 deg/s in DS3).
    by_id = {a["id"]: a for a in tae}
    for attack in ai["attacks"].values():
        clip = by_id.get(attack["animation"])
        if not clip:
            continue
        hits = [e["end"] for e in clip["events"] if e["type"] in (1, 2)]
        until = max(hits) if hits else None
        windows = []
        for e in sorted((e for e in clip["events"] if e["type"] == 224), key=lambda e: e["start"]):
            try:
                rate = float(str(list(e["params"].values())[0]).split("(")[0])
            except ValueError:
                continue
            if until is None or e["start"] < until:
                windows.append([round(e["start"], 3), round(min(e["end"], until) if until else e["end"], 3),
                                min(1800.0, max(0.0, rate))])  # 9999 = DS3 "instant" (Aldrich 3012 / 3024)
        if windows:
            attack["turn_schedule"] = windows
    rear_turn_filter(ai, tae, reach)
    # Ranged attacks: keep turning toward the target until the first projectile release (TAE event 2), aim within 10 deg.
    releases = {a["id"]: min(e["start"] for e in a["events"] if e["type"] == 2) for a in tae if any(e["type"] == 2 for e in a["events"])}
    for attack in ai["attacks"].values():
        if attack["animation"] in releases:
            attack["track_until"] = round(min(3.0, releases[attack["animation"]]), 3)
            attack["aim_tolerance_deg"] = 10
    ai["critical_reactions"] = []
    ai["dropped_unrequestable"] = dropped
    if not any(sum(band["weights"].values()) for band in ai["bands"]):
        raise RuntimeError(f"goal {ai['source_goal']}: no requestable attacks left")


def calm_state_picks(ai, tae, cfg, v):
    """Acts whose clip neither hits nor fires (Massive Giant Slave's 3023 only adds the rest state 12340) are state
    changes the source AI gates on conditions the evaluator cannot see; picked like attacks they looped ("stuck in a
    loop of curling up", owner 2026-10-26). Capped at 5 % of their band and 20 s apart. Teleports / follow-ups / style
    clips keep their weights."""
    hitting = {a["id"] for a in tae if any(e["type"] in (1, 2, 304) for e in a["events"])}
    keep = {int(k) for k in cfg.get("attack_effects", {})} | {int(k) for k in cfg.get("attack_followups", {})} |            set(followup_clips(cfg)) | {st["clip"] for st in v.get("styles", [])}
    quiet = {k for k, a in ai["attacks"].items() if a["animation"] not in hitting and a["animation"] not in keep}
    for band in ai["bands"]:
        total = sum(band["weights"].values())
        for k in quiet & set(band["weights"]):
            band["weights"][k] = max(1, min(band["weights"][k], round(0.05 * total)))
    cooldowns = ai.setdefault("source_cooldowns", {})
    for k in quiet:
        anim = str(ai["attacks"][k]["animation"])
        cooldowns[anim] = max(cooldowns.get(anim, 0), 20.0)
    ai["calmed_state_picks"] = sorted(ai["attacks"][k]["animation"] for k in quiet)


def followup_clips(cfg):
    """Every clip the roster forces after another: 'attack_followups' values and teleport option follow-ups."""
    clips = [int(x) for x in cfg.get("attack_followups", {}).values()]
    for effects in cfg.get("attack_effects", {}).values():
        for effect in effects:
            for option in effect.get("options", []):
                clips += [int(c) for c in option.get("follow", [])]
    return list(dict.fromkeys(clips))


def attach_effects(ai, by_clip, followups=None):
    """Roster 'attack_effects' {clip: [controller effects]}: source mechanics the event scripts / map regions perform
    (Crystal Sage's teleport destination, ...) on every attack that plays that clip. 'attack_followups' {clip: clip}:
    the clip the source event forces after it (the Sage reappears with 20003 after every vanish)."""
    for key, attack in list(ai["attacks"].items()):
        fx = by_clip.get(str(attack["animation"]))
        if fx:
            attack["effects"] = copy.deepcopy(fx)
            # teleport options name their follow-up clips (Lorian's WarpAttack1 table): controller attack ids
            for effect in attack["effects"]:
                for option in effect.get("options", []):
                    ids = []
                    for clip in option.get("follow", []):
                        fkey = str(600000 + clip % 1000000)
                        ai["attacks"].setdefault(fkey, {"animation": clip, "min": 0, "max": 99})
                        ids.append(int(fkey))
                    option["follow"] = ids
    # forced follow-ups chain: a follow-up clip can itself be followed (Bonewheel: roll start 3001 -> rolling 1006000 ->
    # stop 1003000), so attacks added here are processed too. Keys use the clip's id within its group plus the group
    # (600000 + 10000 x group + id) so a001_003000 never collides with a000_003000.
    pending = list(ai["attacks"].items())
    while pending:
        key, attack = pending.pop(0)
        follow = (followups or {}).get(str(attack["animation"]))
        if follow:
            fkey = str(600000 + 10000 * (follow // 1000000) + follow % 1000000) if follow >= 1000000 else str(600000 + follow)
            if fkey not in ai["attacks"]:
                ai["attacks"][fkey] = {"animation": follow, "min": 0, "max": 99}
                pending.append((fkey, ai["attacks"][fkey]))
            attack["combo_branches"] = [{"chance": 100, "clips": [int(fkey)]}]
            attack.pop("combo_require_range", None)


def install_package(cfg, dst, stage, work, definitions, animations, report):
    if game_running():
        raise RuntimeError("Close Nightreign before installing assets")
    backup = ROOT / "backups/ds3" / work.name

    def put(path, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / target.name)
        shutil.copy2(path, target)
        if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
            raise RuntimeError(f"install hash mismatch {target}")
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        put(path, ROOT / "mod/chr" / path.name)
    for path in sorted((stage / "sfx").glob(f"sfxbnd_{dst}.ffxbnd.dcx")):
        put(path, ROOT / "mod/sfx" / path.name)
    for path in sorted((stage / "audio").glob("*")):
        put(path, ROOT / "mod/audio" / dst / path.name)
    put(work / "spec.json", ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    music_path = ROOT / "data/poopreign/music_catalog.json"
    music = json.loads(music_path.read_text())
    for vid, (v, boss, ai, phase_files) in definitions.items():
        folder = ROOT / "bosses/DarkSouls3" / v["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / "boss.json", boss, indent=2)
        write_json(folder / "ai.json", ai, indent=2)
        for name, table in phase_files.items():
            write_json(folder / name, table, indent=2)
        write_json(folder / "animations.json", {"animations": animations})
        record = {"id": vid, "display_name": boss["display_name"], "source_game": "Dark Souls III", "model": dst, "kind": boss["kind"],
                  "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
                  "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["chr"],
                  "identity_review": "ds3 map placement + NpcParam", "evidence": [f"Built by tools/ds3/build_ds3_enemy.py ({work.name})"],
                  "notes": boss["notes"]}
        entry = next((e for e in catalog["entries"] if e["id"] == vid), None)
        if entry:
            entry.clear()
            entry.update(record)
        else:
            catalog["entries"].append(record)
        for i, track in enumerate(v.get("music", [])):
            tid = vid if i == 0 else f"{vid}#phase{i + 1}"
            music["tracks"][tid] = {"source": "ds3", "sound": track["sound"], "map": track["map"],
                                    **({"registry": vid, "below_hp": track["below_hp"]} if "below_hp" in track else {})}
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
    music_path.write_text(json.dumps(music, indent=1) + "\n")
    # bullet attacks start inside their shot's reach (needs the installed spec + definitions written above)
    import bullet_chain_audit
    report["bullet_reach_fitted"] = {vid: bullet_chain_audit.fit(ROOT / "bosses/DarkSouls3" / v["folder"])
                                     for vid, (v, *_rest) in definitions.items()}
    report["backup"] = str(backup) if backup.exists() else None
    report["next"] = ["tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install",
                      "tools/.venv/Scripts/python.exe tools/poopreign/build_music.py --install"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--skip-tool-build", action="store_true")
    p.add_argument("--install-staged", action="store_true", help="install the newest staged build of KEY (no rebuild)")
    a = p.parse_args()
    if a.install_staged:
        cfg, _ordinal = model_cfg(a.key)
        dst = cfg["dst"]
        works = sorted(w for w in (OUT / "build").glob(f"{dst}-*") if (w / "install_payload.json").exists()
                       and read_json(w / "build_report.json").get("status") in ("staged", "installed"))
        if not works:
            sys.exit(f"{a.key}: no staged build with an install payload")
        work = works[-1]
        payload = read_json(work / "install_payload.json")
        report = read_json(work / "build_report.json")
        install_package(cfg, dst, Path(payload["stage"]), work, {k: tuple(d) for k, d in payload["definitions"].items()},
                        payload["animations"], report)
        report["status"] = "installed"
        write_json(work / "build_report.json", report)
        print(f"{work} installed (staged build)")
    else:
        build(a.key, a.install, a.skip_tool_build)
