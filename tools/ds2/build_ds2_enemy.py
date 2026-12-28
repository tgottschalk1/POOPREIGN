"""Build (and optionally install) one DARK SOULS II roster model and its variants from data/ds2_roster.json.

    tools/.venv/Scripts/python.exe tools/ds2/build_ds2_enemy.py c3180 [--install] [--skip-tool-build]
    tools/.venv/Scripts/python.exe tools/ds2/build_ds2_enemy.py c3180 --install-staged

Pipeline (IMPORT_PROGRESS.md, DS2 section): tools/ds2/ds2_extract.py (model, textures, morpheme clips -> Havok spline
clips, merged TAE) -> tools/ds2/ds2_params.py (DS2 combat data in Sekiro field names + a DS3-schema TAE) -> NrTool
tae-synth (binary DS3 TAE) -> the DARK SOULS III build stages, shared from tools/ds3/build_ds3_enemy.py: donors,
bb-model (DS2 FLVER 0x20010 is Bloodborne lineage), skin / dummy checks, skin-fitted ragdoll, pack-anims, nr-tae with the
DS3 event map, native states, Sekiro row builder (variant_rows on the translated tables), projectiles, graph remap,
measured reach, finalize, install. Not yet: DS2 sounds (FMOD frpg2 banks), effects (DS2 ffxbnd), EzState AI weights.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ds3"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import build_ds3_enemy as ds3b  # noqa: E402
import build_sekiro_enemy as sekiro  # noqa: E402
import attack_reach  # noqa: E402
import mesh_ragdoll  # noqa: E402
import sekiro_params  # noqa: E402
import ds2_ai  # noqa: E402
import ds2_audio  # noqa: E402
import ds2_extract  # noqa: E402
import ds2_params  # noqa: E402
import ds2_vfx  # noqa: E402
from ds2_model_helpers import include_weighted_helpers, require_weighted_coverage  # noqa: E402
from ds2_common import (DST_BLOCK, GRAB_RECEIVER_ARCHIVES, MIRROR, OUT, PY, ROOT, SRC, read_json, write_json, fetch,
                        listing)  # noqa: E402

TOOL = ds3b.TOOL
ROSTER = ROOT / "data/ds2_roster.json"
CHR_DONOR, BEHAVIOR_DONOR, TEMPLATE_DONOR = sekiro.CHR_DONOR, sekiro.BEHAVIOR_DONOR, sekiro.TEMPLATE_DONOR
PROJECTILE_TEMPLATE = sekiro.PROJECTILE_TEMPLATE
# Attack / bullet rows: DS2_ATK_BASE + source id. DS2 EnemyDamageParam / EnemyBulletParam ids stay below 2e8
# (max 195310040 / 190100210), so 1700000000..1899999999 is DS2's alone (param-check verifies).
DS2_ATK_BASE = 1700000000
# Measured HP / poise targets, regenerate with tools/ds2/ds2_balance.py --export (reads Nightreign's own NpcParam).
BALANCE = ROOT / "data/ds2_balance.json"
# A real DS3 TAE gives the synthesised TAE its format and each event type its parameter bytes (NrTool tae-synth).
DS3_TAE_TEMPLATE = ROOT / "extracted/ds3/src/c5110/files/c5110.anibnd.dcx"
MATERIALS = "/material/allmaterialbnd.bnd"


def roster():
    return read_json(ROSTER)


def model_cfg(key):
    models = [m for m in roster()["models"] if m["key"] == key]
    if not models:
        raise KeyError(f"{key} is not in data/ds2_roster.json")
    return models[0], [m["key"] for m in roster()["models"]].index(key)


def apply_tier(spec, variants, balance, tiers):
    """Put each imported NpcParam row on Nightreign's own difficulty tier instead of the donor's.

    Nightreign scales an enemy from fields on its own row: spEffectID3 (and the same id in
    multiPlayCorrectionParamId) selects a SpEffectParam whose maxHpRate / physicsAttackPowerRate multiply max HP and
    damage, MultiPlayCorrectionParam of that id supplies the co-op multipliers, chaosMatchingCorrectParamId the Deep
    of Night ranks and day2SpEffectID the day-2 boost. Every import is a copy_from clone of NpcParam 46000000 (the
    Troll) and nothing ever wrote those fields, so every DS2 and DS3 boss has been fighting at the Troll's field-trash
    tier 7740: x1.58 HP, x1.5 attack, and +10 % / +20 % HP in co-op where a native boss gets +100 % / +200 %. That is
    the unexplained '~x1.58 Nightreign spawn scaling' in IMPORT_TEST_RESULTS.md (Pursuer 5740 -> 9069 = 5740 x 1.58).

    tools/ds2/ds2_balance.py chooses the tier per encounter and already solved hp_scale against that tier's rate."""
    npc_rows = {r["id"]: r for r in spec if r["param"] == "NpcParam"}
    applied = {}
    for index, v in enumerate(variants):
        tuned = balance.get(v["id"], {})
        tier = v.get("difficulty_tier", tuned.get("tier"))
        row = npc_rows.get(sekiro_params.npc_id(v["_dst"], index))
        if not tier or row is None:
            continue
        fields = (tiers.get(str(tier)) or {}).get("npc_fields")
        if not fields:
            raise RuntimeError(f"{v['id']}: tier {tier} has no measured NpcParam fields in data/ds2_balance.json")
        row["set"].update(fields)
        applied[v["id"]] = {"tier": tier, **fields,
                            "hp_rate": (tiers.get(str(tier)) or {}).get("hp"),
                            "attack_rate": (tiers.get(str(tier)) or {}).get("attack"),
                            "party_hp": (tiers.get(str(tier)) or {}).get("party")}
    return applied


def apply_statuses(spec, src):
    """DS2 on-hit status build-up -> native SpEffects on the converted attack rows.

    DS2 expresses poison / bleed / curse / toxic as a damage slot with a status DAMAGE_ATTRIBUTE; ds2_params keeps the
    build-up on the attack row as `ds2_status` instead of adding it to the physical damage (which is what used to
    happen: the Pursuer's 65 curse and Najka's 250 toxic were extra physical damage and no status at all). The native
    rows are found or cloned by the same helper the DS3 importer uses (build_ds3_enemy.status_effect), so DS3 and DS2
    share one SpEffect block and identical (status, build-up) pairs reuse one row."""
    source = {r["id"]: r["fields"] for r in read_json(src / "params/AtkParam_Npc.json")["rows"]}
    applied, unmapped = {}, {}
    for r in spec:
        if r["param"] != "AtkParam_Npc":
            continue
        statuses = (source.get(r["id"] - DS2_ATK_BASE) or {}).get("ds2_status") or {}
        slot = 0
        for name, value in sorted(statuses.items()):
            field = ds2_params.STATUS_FIELD.get(name)
            if not field:
                unmapped.setdefault(name, []).append(r["id"] - DS2_ATK_BASE)
                continue
            if slot >= 5 or value <= 0:
                continue
            effect = ds3b.status_effect(-1, {field: int(value)}, spec)
            r["set"][f"spEffectId{slot}"] = effect
            applied.setdefault(str(r["id"] - DS2_ATK_BASE), {})[name] = {"build_up": int(value), "speffect": effect}
            slot += 1
    return {"applied": applied, "no_nightreign_equivalent": {k: sorted(set(v)) for k, v in unmapped.items()}}


@contextmanager
def source_params(src):
    """sekiro_params reading this character's translated DS2 tables in the DS2 attack namespace."""
    saved = (sekiro_params.PARAMS, sekiro_params.ATK_BASE, dict(sekiro_params._cache), sekiro_params.TIMED_CHILDREN,
             sekiro_params.EXTRA_PHYSICS)
    sekiro_params.PARAMS, sekiro_params.ATK_BASE = src / "params", DS2_ATK_BASE
    # DS2 bullets spawn children on a timer (ds2_params.add_bullet writes intervalCreateBulletId); other rosters keep
    # the previous behaviour.
    sekiro_params.TIMED_CHILDREN = True
    # DS2 supplies its own launch scatter (方向精度) and a dark damp field; ds1_projectile_params.PHYSICS predates both.
    sekiro_params.EXTRA_PHYSICS = ("shootAngleYMaxRandom", "shootAngleXMaxRandom", "darkDamageDamp")
    sekiro_params._cache.clear()
    try:
        yield sekiro_params
    finally:
        sekiro_params.PARAMS, sekiro_params.ATK_BASE = saved[0], saved[1]
        sekiro_params.TIMED_CHILDREN, sekiro_params.EXTRA_PHYSICS = saved[3], saved[4]
        sekiro_params._cache.clear()
        sekiro_params._cache.update(saved[2])


def table_reader(src):
    cache = {}

    def table(name):
        if name not in cache:
            cache[name] = {r["id"]: r["fields"] for r in read_json(src / "params" / f"{name}.json")["rows"]}
        return cache[name]
    return table


# DS2 keeps the victim motion of every critical attack in clip group a79 of the character's own morpheme bundle
# (source entry names, verified over the whole roster):
#     a79_02_0010..0050   CatchBackStab{Slash,Thrust,Wide,Strike,Hard}   being backstabbed
#     a79_03_0010         CatchParryBreakSlash                           riposted after a parry
#     a79_04_0010         CatchGuardBreakSlash                           critical after a guard break
# Nightreign's own receiver rows play the native receiver ids (NrTool param-dump: ThrowParam 11435000 defAnimId
# 11000, 13435000 11010, 14460000 11060, 17460000 11050) and the donor TAE carries them, so the converted clip is
# bound to the native id by a graph role plus a native state, while the ThrowParam row names the converted clip -
# the same shape tools/ds3/build_ds3_enemy.py:512 uses (`first_clip(clips, group, (12000,))`).
# Fallback order mirrors the shared non-human logic in build_sekiro_enemy.roles (`f(12100, 12000, 12110)`): a
# critical-receive motion of the same actor, never an ordinary hurt clip.
DS2_CRITICAL_CLIPS = {"backstab": (79020010, 79020020, 79020030, 79020040, 79020050),
                      "riposte": (79030010, 79040010),
                      "critical": (79040010, 79030010, 79020010)}
DS2_CRITICAL_NAMES = {79020010: "CatchBackStabSlash", 79020020: "CatchBackStabThrust", 79020030: "CatchBackStabWide",
                      79020040: "CatchBackStabStrike", 79020050: "CatchBackStabHard",
                      79030010: "CatchParryBreakSlash", 79040010: "CatchGuardBreakSlash"}
# Native receiver states per size (build_sekiro_enemy.roles): the engine reports family-specific ids, and the
# 110xx aliases play the same clip as their base (c4350 TAE has 11060 import-other from 11010).
DS2_RECEIVER_STATES = {"human": {"backstab": (11000, 11070, 11001, 11071), "riposte": (11010, 11060, 11011, 11061)},
                       "large": {"critical": (11050, 11060, 11051, 11061)}}


def critical_receivers(clips, size, loco, tae_ids=None):
    """Resolve this model's critical receivers against its OWN converted clips.

    Returns (receivers for sekiro_params.receiver_rows, extra graph roles, extra native states, report).
    An unresolved receiver is reported as None so the caller omits the ThrowParam row instead of shipping one that
    names an absent animation: build_ds2_enemy used to hardcode 12000 / 12100, which no DS2 model has (the installed
    TAEs carry no 12000/12100 entry and no import-other alias to one), so every DS2 critical receiver was broken.

    A converted clip is not enough: the animation also needs a record in the model's own TAE, or there is no native
    receiver protocol to retime onto it and the engine has no timeact for the id. c3000 (Ogre) and c3250 (Ruin
    Sentinels) convert the a79 clips but their source timeact has no entry for them, which is how their rows first
    shipped naming an animation with a clip and no TAE record."""
    if tae_ids is not None:
        clips = set(clips) & set(tae_ids)
    pick = lambda ids: next((i for i in ids if i in clips), None)
    wanted = DS2_RECEIVER_STATES["human" if size == "human" else "large"]
    receivers = {kind: pick(DS2_CRITICAL_CLIPS[kind]) for kind in wanted}
    mapping, info = {}, {}
    for kind, natives in wanted.items():
        clip = receivers[kind]
        info[kind] = {"clip": clip, "source_motion": DS2_CRITICAL_NAMES.get(clip),
                      "preferred": DS2_CRITICAL_NAMES[DS2_CRITICAL_CLIPS[kind][0]],
                      "exact": clip == DS2_CRITICAL_CLIPS[kind][0], "native_states": list(natives) if clip else []}
        for native in natives:
            if clip:
                mapping[native] = clip
    if size == "human" and any(receivers.values()):
        # the native corpse states, as the shared builder resolves them (f(12120, 10001) -> the death pose)
        mapping[11012] = mapping[11062] = loco["dead"]
    roles = {str(native): {"to": clip, "role": "original DS2 critical victim motion"} for native, clip in mapping.items()}
    states, seen = [], set()
    for native, clip in mapping.items():   # one native protocol per distinct clip (TAE events live on the clip entry)
        if clip not in seen:
            seen.add(clip)
            states.append({"animation": clip, "native_animation": native})
    report = {"resolved": {k: v for k, v in receivers.items() if v}, "unsupported": sorted(k for k, v in receivers.items() if not v),
              "detail": info}
    return receivers, roles, states, report


def vfx_limitation(vfx):
    """The report's effects sentence, derived from what ds2_vfx actually built for THIS model.

    It used to be a constant claiming "DLsE billboards / lights converted"; with the DS2 effect binders never
    extracted, all 20 shipped boss.json files advertised converted effects while 0 of 20 built any."""
    status, wanted, built = vfx.get("status"), vfx.get("wanted") or 0, len(vfx.get("jobs") or {})
    converted = vfx.get("converted_sources", built)
    if status == "no effects":
        return "source effects: this character's clips and bullets name no DS2 effect"
    if status == "skipped":
        return "source effects: not converted (roster skip_vfx)"
    if status == "failed":
        return f"source effects: NOT converted - the effect build failed ({str(vfx.get('error', ''))[-200:]})"
    unsupported = sorted({r for r in (vfx.get("skipped") or {}).values()})
    if not built:
        return (f"source effects: NOT converted - 0 of {wanted} wanted DS2 effect(s) produced an effect"
                + (f" ({'; '.join(unsupported)[:300]})" if unsupported else ""))
    kinds = sorted({k for d in (vfx.get("details") or {}).values() for k in d.get("skipped", [])})
    return (f"source effects: {converted} of {wanted} DS2 effect(s) converted as DLsE billboards / lights"
            + (f" ({built} native effects)" if built != converted else "")
            + (f"; not converted: {', '.join(kinds)[:300]}" if kinds else "")
            + (f"; {len(vfx.get('skipped') or {})} source effect(s) unavailable" if vfx.get("skipped") else ""))


def ezstate_limitation(ai):
    """The report's EzState sentence, derived from what `ds2_ai.source_bands` produced for THIS table.

    `source_bands` appends the exact reason to `ai["limitations"]` every time it falls back to uniform weights, so
    those honest cases (the Ogre) are already carried; this only states the resolved case, and keeps the old blanket
    sentence for the unlikely case of uniform weights with no recorded reason."""
    bands = ai.get("bands") or []
    weights = [w for b in bands for w in (b.get("weights") or {}).values()]
    if len(bands) > 1 or len(set(weights)) > 1:
        return (f"EzState AI weights read from the character's own battle loop: {len(bands)} distance band(s), "
                f"{len(set(weights))} distinct weight(s); any band/attack it could not resolve is listed separately")
    if not any("EzState" in str(x) for x in ai.get("limitations") or []):
        return "EzState AI weights not read: every eligible attack starts with the same weight"
    return None


def build(key, install=False, skip_tool_build=False, reuse_extraction=False):
    from ds2_common import params as ds2_params_table
    cfg, ordinal = model_cfg(key)
    chr_id, dst, size = cfg["chr"], cfg["dst"], cfg["size"]
    if not DST_BLOCK[0] <= int(dst[1:]) <= DST_BLOCK[1]:
        raise ValueError(f"{dst} is outside the reserved DS2 block c{DST_BLOCK[0]}-c{DST_BLOCK[1]}")
    work = OUT / "build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = ds3b.Ds3Build(chr_id, work)  # child Python tools inherit the workspace-local Soulstruct log wrapper
    # The effects line is appended from what ds2_vfx actually built (vfx_limitation), never asserted here: it used to
    # claim "DLsE billboards / lights converted" unconditionally and shipped in all 20 boss.json files while every
    # build converted zero effects (the DS2 effect binders had never been extracted) - 2026-11-02.
    report = {"model": key, "source": chr_id, "dst": dst, "size": size, "status": "building", "steps": b.steps,
              "limitations": []}
    # the EzState line is appended per table from what ds2_ai actually resolved (ezstate_limitation), never asserted
    # here: it used to be hardcoded to "not read" and never updated, so the Pursuer (3 real source bands) and
    # Lud & Zallen (7) shipped a claim their own ai.json contradicts (2026-11-01).
    try:
        if not skip_tool_build:
            b.run("dotnet", "build", ROOT / "tools/NrTool/NrTool.csproj", "-c", "Release", "-o", TOOL.parent, "--no-restore")
        if b.nr("list", rf"^/chr/{dst}\.").stdout.strip() != "0 file(s)":
            raise ValueError(f"{dst} collides with a native Nightreign character")
        variants = cfg["variants"]
        anim_id = ds2_params_table("EnemyParam")[variants[0]["npc"]]["animId"]
        if reuse_extraction:
            src = SRC / chr_id
            cached = read_json(src / "extract_report.json")
            if cached.get("anim_id") != anim_id or cfg.get("bone_hide") or cfg.get("weapon_locomotion_copies"):
                raise ValueError("Extraction cannot be reused after animation/weapon-visibility changes")
            if not (src / "export/clips/manifest.json").exists():
                raise ValueError("No exported clips to reuse")
        else:
            src = ds2_extract.extract(chr_id, anim_id=anim_id, sound_chr=cfg.get("sound_chr"),
                                      bone_hide=cfg.get("bone_hide"), weapon_locomotion_copies=cfg.get("weapon_locomotion_copies"))
        # Also migrate reused pre-owner-test exports. NSA track indices stay
        # unchanged; Havok supplies the appended helpers' reference-local pose.
        skeleton_path = src / "export/skeleton.json"
        helper_skeleton, helper_names = include_weighted_helpers(
            read_json(skeleton_path), read_json(src / "flver_bind.json"), read_json(src / "mesh_dump.json"))
        if helper_names:
            write_json(skeleton_path, helper_skeleton)
        report["weighted_helpers_added"] = helper_names
        report["translation"] = ds2_params.translate(chr_id, [v["npc"] for v in variants],
                                                     imported=[v["npc"] for v in variants])
        tae = read_json(src / "tae_ds3.json")
        b.nr("tae-synth", DS3_TAE_TEMPLATE, src / "tae_ds3.json", work / f"{chr_id}_ds3.tae")
        manifest = src / "export/clips/manifest.json"
        clip_rows = {c["anim_id"]: c for c in read_json(manifest)["clips"] if c["status"] == "ok"}
        clips = set(clip_rows)
        native_clips = src / f"nr_animations_{dst}"
        # converted clips are cached per model: rebuilt whenever the extracted clips are newer (a cache from an earlier,
        # failed build kept the Looking Glass phantom's pre-trajectory walk: it "walked" on the spot, 2026-10-27)
        stale = native_clips.exists() and any(native_clips.glob("a*.hkx")) and manifest.stat().st_mtime > min(
            p.stat().st_mtime for p in native_clips.glob("a*.hkx"))
        if stale:
            shutil.rmtree(native_clips)
        if not native_clips.exists() or not any(native_clips.glob("a*.hkx")):
            b.nr("nr-anims", src / "export/clips", dst, native_clips)

        ai_tables, weapon_tables, essential, required = {}, {}, [], set()
        for v in variants:
            # the variant's own weapon set: EnemyParam.defaultEquipWeapon (the halberd mirror phantom fights with slot 1)
            main = ds2_params_table("EnemyParam")[v["npc"]].get("defaultEquipWeapon", 0) + 1
            sets = ds2_ai.weapon_sets(chr_id, v["npc"])
            main = main if main in sets else min(sets, default=1)
            ai, loco = ds2_ai.build(chr_id, v["npc"], size, main)
            ai_tables[v["id"]] = (ai, loco)
            # further weapon sets (a65_GG_2xx0 ...: the Last Giant's torn-off arm) -> later phase tables
            # further weapon sets become later phases only where the source switches mid-fight (roster 'weapon_phases':
            # the Last Giant tears off his arm); other slots are alternatives a variant never draws
            weapon_tables[v["id"]] = [(w, *ds2_ai.build(chr_id, v["npc"], size, w)) for w in sorted(sets) if w != main] if v.get("weapon_phases") else []
            for t, lo in [(ai, loco)] + [(t, lo) for _, t, lo in weapon_tables[v["id"]]]:
                essential += [c for w in v.get("weapon_phase_transition", {}).values() for c in w]
                essential += [t["idle"], t["death"], t["walk"], t["run"], lo["posture_break"],
                              *(t["reposition"][k] for k in ("step_back", "strafe_left", "strafe_right", "leave"))]
                required.update(a["animation"] for a in t["attacks"].values())
        # Recorded separately, NOT appended to report["limitations"]: each boss.json already derives its own line
        # from its own table below, and the two lists are concatenated there.
        ez = {}
        for vid, (t, _) in ai_tables.items():
            note = ezstate_limitation(t)
            if note:
                ez.setdefault(note, []).append(vid)
        report["ezstate"] = {note: sorted(vids) for note, vids in ez.items()}
        primary_ai, primary_loco = ai_tables[variants[0]["id"]]
        graph_roles, states = sekiro.roles(clips, 0, size, primary_loco)
        # Critical receivers: resolved against this model's own a79 victim clips (see critical_receivers). The shared
        # roles() helper searches clip groups (group, 0) only, so for DS2 it never finds them and every native
        # receiver state was left unmapped ("play nothing" in graph_report.json) on all 20 models.
        receivers, crit_roles, crit_states, report["critical_receivers"] = critical_receivers(
            clips, size, primary_loco, {a["id"] for a in tae})
        graph_roles.update(crit_roles)
        states.extend(crit_states)
        detail = report["critical_receivers"]["detail"]
        for kind in report["critical_receivers"]["unsupported"]:
            report["limitations"].append(
                f"critical receivers: the source character has no usable {kind} victim motion (DS2 group a79 "
                f"{'/'.join(DS2_CRITICAL_NAMES[c] for c in DS2_CRITICAL_CLIPS[kind])}: no converted clip, or a clip "
                f"with no record in its own timeact), so the native {kind} critical does not apply to this actor - "
                "it is not advertised with a receiver it cannot play")
        inexact = [k for k, d in detail.items() if d["clip"] and not d["exact"]]
        if inexact:
            report["limitations"].append(
                "critical receivers: " + ", ".join(f"{k} plays the character's own DS2 {detail[k]['source_motion']} "
                                                   f"({detail[k]['clip']}); it has no {detail[k]['preferred']}" for k in inexact))
        grabs_path = ROOT / "data/ds2_grabs.json"
        grabs = read_json(grabs_path)["models"].get(chr_id, []) if grabs_path.exists() else []
        grab_aliases, grab_states = {}, set()
        for g in grabs:
            owner = g["owner"]
            if owner not in clips:
                raise ValueError(f"{chr_id}: paired owner motion {owner} missing")
            for offset in range(4):
                sid = g["slot"] + offset
                graph_roles[str(sid)] = {"to": owner, "state_id": sid, "native_only": True, "role": "original DS2 paired owner",
                                         **({"pose_at": 0} if offset == 3 else {})}
                grab_aliases[str(sid)] = owner
                grab_states.add(sid)
            grab_states.add(owner)
        for v in variants:
            if grabs:
                v["grab_slots"] = sorted({g["slot"] for g in grabs})
                v["grab_owner_clips"] = sorted({g["owner"] % 1000000 for g in grabs})
        report["grabs"] = grabs

        # Donors (the reviewed native donors of the Sekiro / DS3 rosters).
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
        materials = fetch(MATERIALS)
        # roster 'emissive_gain' {texture stem: linear gain}: DS2 weapon glow is game-state driven (EnemyEquipWeaponParam
        # emissiveType); always on at full Glow strength the Pursuer's blade read as a white light bar
        sekiro.ENV["NR_EMISSIVE_GAIN"] = ";".join(f"{k}={v}" for k, v in cfg.get("emissive_gain", {}).items())
        # roster 'texture_sources' (archive paths of DS2 part binders whose textures the model's materials use) and
        # 'texture_aliases' (run-time generated textures -> a real texture of the same game)
        sources = [files / f"{chr_id}.texbnd", files / f"{chr_id}.bnd", *(fetch(x) for x in cfg.get("texture_sources", []))]
        # player-style NPCs (mirror phantoms) name their DS2 armour / weapon parts as materials (AM_1060_M, WP_3310_M ...):
        # each part's binder carries its textures
        folders = {"AM": "arm", "BD": "body", "HD": "head", "LG": "leg", "SD": "shield", "WP": "weapon", "FC": "face"}
        import re as _re
        for name in read_json(src / "mesh_dump.json")["materials"]:
            m = _re.match(r"^(AM|BD|HD|LG|SD|WP|FC)_(\d{4})_([MF])", name.strip())
            if m:
                part = f"/model/parts/{folders[m[1]]}/{m[1].lower()}_{m[2]}_{m[3].lower()}.bnd"
                if listing(rf"^{_re.escape(part)}$"):
                    path = fetch(part)
                    if path not in sources:
                        sources.append(path)
        sekiro.ENV["NR_TEXTURE_ALIASES"] = ";".join(f"{k}={v}" for k, v in cfg.get("texture_aliases", {}).items())
        # roster 'material_masks' {material: draw mask}: DS2 swaps weapon parts at run time; named '#NN#material' they
        # follow NpcParam.modelDispMask<NN> like DS3 / Sekiro mask meshes
        sekiro.ENV["NR_MATERIAL_MASKS"] = ";".join(f"{k}={v}" for k, v in cfg.get("material_masks", {}).items())
        result = b.nr("bb-model", files / f"{chr_id}.flver", ";".join(str(p) for p in sources),
                      materials, donor / f"{CHR_DONOR}.chrbnd.dcx", work, dst, src / "export/skeleton.json", allow_fail=True)
        if result.returncode:
            raise RuntimeError(f"bb-model failed: {(result.stdout + result.stderr)[-1500:]}")
        model_report = read_json(work / "model_report.json")
        untextured = [m["name"] for m in model_report["materials"] if not any(x.startswith("g_Diffuse=") for x in m["slots"])]
        report["untextured_materials"] = untextured
        if untextured:
            raise RuntimeError(f"materials without an albedo texture: {untextured}")
        # Nightreign ignores the 16-bit (UShort4) bone index stream, which ModelRig switches to as soon as a mesh is
        # skinned to a bone index above 255: those meshes draw as huge spikes (the Iudex Gundyr case, CLAUDE_HANDOFF).
        # DS3 reorders the rig to stay under the limit; DS2 never checked, and the part-assembled mirror phantoms are
        # the models most likely to cross it.
        report["wide_bone_indices"] = model_report.get("wide_bone_indices")
        report["bone_budget_folded_influences"] = model_report.get("bone_budget_folded_influences")
        if model_report.get("wide_bone_indices"):
            raise RuntimeError(f"{chr_id}: {model_report['wide_bone_indices']} mesh(es) use bone indices above 255; "
                               "Nightreign ignores that stream (see ds3_extract.bone_budget)")
        b.nr("flver-skin-check", files / f"{chr_id}.flver", src / "export/skeleton.json", work / "skin_check_source.json", 999, allow_fail=True)
        b.nr("flver-skin-check", work / f"{dst}.flver", src / "export/skeleton.json", work / "skin_check.json", 999)
        converted_check, source_check = read_json(work / "skin_check.json"), read_json(work / "skin_check_source.json")
        worse = [(m["material"], round(m["max_m"], 3), round(o["max_m"], 3)) for m, o in zip(converted_check["meshes"], source_check["meshes"])
                 if m["max_m"] > 0.35 and m["max_m"] > o["max_m"] + 0.05]
        report["skin_check"] = {"worst_m": converted_check["worst_m"], "source_worst_m": source_check["worst_m"], "worse_meshes": worse}
        if worse or len(converted_check["meshes"]) != len(source_check["meshes"]):
            raise RuntimeError(f"converted model poses worse than the original (mesh, converted m, source m): {worse}")
        report["dummy_check"] = ds3b.dummy_check(b, files / f"{chr_id}.flver", work / f"{dst}.flver", work)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "export/skeleton.json", dst, work / "skeleton.hkx")
        b.nr("flver-mesh-dump", work / f"{dst}.flver", work / "mesh_dump_physics.json")
        require_weighted_coverage(read_json(src / "export/skeleton.json"), read_json(work / "mesh_dump_physics.json"))
        report["weighted_animation_coverage"] = "all weighted nodes are in the animation rig"
        try:  # hurtboxes fitted to the skin (tools/ds3/mesh_ragdoll.py reads the skeleton of the source folder)
            saved, mesh_ragdoll.SRC = mesh_ragdoll.SRC, SRC
            write_json(work / "ragdoll_skin.json", mesh_ragdoll.build(chr_id, work / "mesh_dump_physics.json"))
            ok = not b.nr("nr-ragdoll", dchr / f"{CHR_DONOR}.hkx", work / "ragdoll_skin.json", work / "skeleton.hkx",
                          work / "physics.hkx", allow_fail=True).returncode
        except Exception as error:  # reported; the capsule preview below still gives hurtboxes
            ok, report["ragdoll_error"] = False, str(error)[-500:]
        finally:
            mesh_ragdoll.SRC = saved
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
        # DS2 capsule far ends (ds2_params) + the large-model native dummy copies
        dummies = read_json(src / "params/dummies.json")
        if size == "large":
            dummies["copies"] = {"230": 220, "242": 220}
        write_json(work / "dummy_copies.json", dummies)
        if dummies.get("along") or dummies.get("copies"):
            b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=size == "large" and not dummies.get("along"))

        # Animations and events (the synthesised DS3 TAE through the DS3 event map).
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{CHR_DONOR}_div00.anibnd.dcx", danim / f"{CHR_DONOR}_div00.blf", anibnd, native_clips, dst, stage / "chr")
        event_map = read_json(ds3b.EVENT_MAP)
        if grabs:
            event_map["aliases"] = grab_aliases
            event_map["events"]["304"] = {"to": 304, "copy_ranges": [[4, 4]], "native_template": str(ROOT / "extracted/sekiro/c5020/native_grab/c4630.anibnd.dcx")}
        write_json(work / "eventmap.json", event_map)
        b.nr("nr-tae", work / f"{chr_id}_ds3.tae", danim / f"{CHR_DONOR}.tae", work / "eventmap.json", dst, anibnd, work / "tae_report.json")
        report["tae"] = read_json(work / "tae_report.json")
        donor_tae = bdir / f"{bdonor}.tae" if (bdir / f"{bdonor}.tae").exists() else template_tae
        lengths = sekiro.donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
        durations = {i: c["duration"] for i, c in clip_rows.items()}
        for s in states:
            donor_len = lengths.get(s["native_animation"], 0)
            s["time_scale"] = round(min(4.0, max(0.05, durations[s["animation"]] / donor_len)), 4) if donor_len > 0 else 1.0
            s["event_types"] = [0, 67]
        tae_ids = {a["id"] for a in tae}
        states = [s for s in states if s["native_animation"] in lengths and s["animation"] in tae_ids]
        if states:
            write_json(work / "native_states.json", {"states": states})
            b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")

        if cfg.get("clip_draw_masks"):
            import re
            masks = {}
            for i, row in clip_rows.items():
                if i not in tae_ids:
                    continue
                for rule in cfg["clip_draw_masks"]:
                    if re.search(rule["clips"], row["source_entry"]):
                        masks.setdefault(str(i), []).append({"start": rule.get("start", 0), "end": row["duration"], "masks": rule["masks"]})
            write_json(work / "draw_masks.json", {"animations": masks})
            b.nr("tae-draw-masks", anibnd, donor / "c4350.anibnd.dcx.unpacked/c4350.tae", work / "draw_masks.json", work / "draw_masks_report.json")

        # Params per variant (the translated DS2 tables through the Sekiro row builder), projectile releases.
        spec, projectile_events, variant_reports = [], {}, {}
        tuned_file = read_json(BALANCE) if BALANCE.exists() else {}
        balance, balance_tiers = tuned_file.get("overrides", {}), tuned_file.get("tiers", {})
        report["balance"] = {"source": str(BALANCE.relative_to(ROOT)) if balance else None,
                             "applied": {v["id"]: balance[v["id"]] for v in variants if v["id"] in balance}}
        for index, v in enumerate(variants):  # apply_tier needs the destination model to find the row it wrote
            v["_dst"] = dst
        with source_params(src) as sp:
            for index, v in enumerate(variants):
                ai, _ = ai_tables[v["id"]]
                used = {a["animation"] for a in ai["attacks"].values()}
                variation = v.get("variation", int(dst[1:]) * 10 + index)
                sys.path.insert(0, str(ROOT / "tools"))
                from scaling.profile import pipeline_profile
                # Measured balance (tools/ds2/ds2_balance.py -> data/ds2_balance.json): encounter HP placed on
                # Nightreign's own native boss band and poise taken off DS2's stun sentinels. The roster may still
                # override either per variant.
                tuned = balance.get(v["id"], {})
                rows, info = sp.variant_rows({**v, "size": size, "index": index, "variation": variation,
                                              "hp_scale": v.get("hp_scale", tuned.get("hp_scale", pipeline_profile("ds2")["hp"])),
                                              **({"poise": v.get("poise", tuned["poise"])} if "poise" in tuned else {})},
                                             dst, tae, used)
                info["hp"] = next(r["set"]["hp"] for r in rows if r["param"] == "NpcParam")
                for r in rows:  # roster draw masks: the variant's own weapon part only (material_masks below)
                    if r["param"] == "NpcParam":
                        r["set"].update({f"modelDispMask{int(k)}": int(val) for k, val in v.get("draw_masks", {}).items()})
                spec.extend(rows)
                variant_reports[v["id"]] = info
                for anim, judges in info["projectile_events"].items():
                    projectile_events.setdefault(anim, set()).update(judges)
            backstab = cfg.get("backstab", size == "human" and all(v["kind"] == "enemy" for v in variants))
            spec.extend(sp.receiver_rows(dst, size, receivers, backstab))
        report["backstab"] = backstab and bool(receivers.get("backstab"))
        if grabs:
            spec.extend(sekiro_params.grab_pair_rows(dst, grabs))
        if projectile_events:
            template = PROJECTILE_TEMPLATE[size]
            write_json(work / "projectile_events.json", {"template_animation": template[0], "template_judge": template[1],
                       "source_layout": "SDT", "animations": {k: sorted(s) for k, s in projectile_events.items()}})
            b.nr("tae-projectiles", work / f"{chr_id}_ds3.tae", template_tae, work / "projectile_events.json", anibnd,
                 work / "projectile_events_report.json")
        report["aimed_bullets"] = ds3b.aim_bullets(spec)
        report["team_type"] = ds3b.enemy_team(spec, cfg)
        report["statuses"] = apply_statuses(spec, src)
        report["difficulty_tier"] = apply_tier(spec, variants, balance, balance_tiers)

        # Original DS2 effects (tools/ds2/ds2_vfx.py): TAE _sfx 2104 events (f1 effect, f2 dummy) for their event span,
        # and the bullets' flight / impact effects.
        if not cfg.get("skip_vfx"):
            try:
                report["vfx"] = stage_vfx(b, src, dst, clips, spec, anibnd, donor, work, stage)
            except Exception as error:  # effects are additive; never block the character on them
                report["vfx"] = {"status": "failed", "error": str(error)[-1500:]}
                print(f"WARNING VFX {chr_id} failed: {str(error)[-400:]}", flush=True)
        else:
            report["vfx"] = {"status": "skipped", "reason": "roster skip_vfx"}
        report["limitations"].append(vfx_limitation(report["vfx"]))

        # Graph: native roles + forced request slots for every controller clip.
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        write_json(work / "graph_map.json", {"comment": "Generated by tools/ds2/build_ds2_enemy.py", "event_slot_prefix": "Event2",
                                             "roles": graph_roles, "request_priority": list(dict.fromkeys(essential + sorted(required)))})
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", native_clips, work / "graph_report.json")
        requests = read_json(work / "anim_requests.json")
        requestable = {int(k) for k in requests}
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # Sounds (TAE _snd cues -> the character's FSB5 bank, tools/ds2/ds2_audio.py).
        try:
            report["audio"] = {k: val for k, val in ds2_audio.build(chr_id, dst, stage / "audio").items() if k != "clips"}
        except (FileNotFoundError, IndexError) as error:
            report["audio"] = {"status": "missing", "error": str(error)}

        # Measured reach on the converted model with its DS2 capsule dummies, then the shared finalize.
        # Every table's own locomotion must loop, not just the first variant's: the Last Giant's arm phase walks on
        # 7002 / 37002 / 47002 and a non-looping forced request slot plays once and holds its last frame, so he
        # "walked" on the spot after the arm came off (BossController::Play keep rule, src/lab/boss_ai.cpp).
        loop_ids = {0, 7001, 30010, 37001, 40010, 47001}
        for t, _ in list(ai_tables.values()) + [(t, lo) for rows in weapon_tables.values() for _, t, lo in rows]:
            loop_ids.update(t[k] for k in ("idle", "walk", "run"))
        tables = table_reader(src)
        definitions = {}
        animations = [{"id": i, "name": f"original DS2 {clip_rows[i]['source_entry'].split('_untitled')[0]}", "duration": clip_rows[i]["duration"],
                       # the 60011-77014 band is the DS1 / DS3 side-walk and turn loops; a DS2 attack clip a65_GG_WVS0
                       # reduces into it whenever its motion group ends in 6 or 7 (44 attack clips over the roster,
                       # plus death and hit reactions), and a looping attack is a clip the controller keeps restarting
                       "loop": i in loop_ids or (60011 <= i % 100000 <= 77014 and i // 1000000 not in (65, 16, 17)),
                       "request": requests.get(str(i), -1)} for i in sorted(clip_rows)]
        for role in graph_roles.values():
            sid = role.get("state_id")
            if sid is not None and not any(a["id"] == sid for a in animations):
                animations.append({"id": sid, "name": f"native paired state (original {role['to']})",
                                   "duration": clip_rows[role["to"]]["duration"], "loop": False, "request": -1})
        for v in variants:
            ai, loco = ai_tables[v["id"]]
            reach = attack_reach.analyse(chr_id, v["npc"], None, chrbnd, src=src, tae_path=src / "tae_ds3.json", table=tables)
            def fit(t, lo):
                ds3b.fit_reach(t, reach)
                # DS2 attack dashes: lunge from the stage-1 AttackRange, stop where the opener connects, then its combo
                for a in t["attacks"].values():
                    opener = t["attacks"].get(a.pop("dash_for", ""), None)
                    if opener:
                        a["dash_to"] = opener["max"]
                        a["min"] = round(opener["max"] + 0.5, 2)
                        a["max"] = round(max(a["max"], a["min"] + 1.0), 2)
                ds3b.finalize(t, lo, requestable, clips, size, variant_reports[v["id"]]["hp"], v["kind"], tae, reach)
                # Paired receivers are engine-owned: the controller must yield while a native 11xxx receiver state
                # plays, or it keeps driving and the critical never lands (build_sekiro_enemy.py:458 does the same).
                # Locomotion poses are stripped from the list by the DLL (boss_ai.cpp:155).
                t["critical_reactions"] = sorted(grab_states | {int(r["to"]) for k, r in graph_roles.items() if k.startswith("11")})
                ds3b.attach_effects(t, cfg.get("attack_effects", {}), cfg.get("attack_followups"))
            fit(ai, loco)
            for _, t, lo in weapon_tables[v["id"]]:
                fit(t, lo)
            info = variant_reports[v["id"]]
            boss = {"id": v["id"], "display_name": v["name"], "source_game": "Dark Souls II", "kind": v["kind"], "origin": "import",
                    "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": v.get("spawnable", True),
                    "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                    "health_bar_name": v["name"], "test_arena": {"spawn_distance_m": v.get("spawn_distance_m", 6)},
                    "source": {"chr": chr_id, "enemy_param": v["npc"], "behaviour": ai["ds2"]["behaviour"], "evidence": v.get("source", "")},
                    "controller": {"type": "import-table", "config": "ai.json"},
                    "pipeline": {"tool": "tools/ds2/build_ds2_enemy.py", "size": size, "hp": info["hp"], "source_hp": info["source_hp"],
                                 "poise": info["poise"], "skipped_judges": info["skipped"], "projectile_events": info["projectile_events"],
                                 "limitations": report["limitations"] + [x for x in [ezstate_limitation(ai)] if x]
                                                + (ai.get("limitations") or [])},
                    "notes": f"Original DS2 model / textures / morpheme skeleton / {len(clip_rows)} clips (clean-room NSA decoder); "
                             f"{len([k for k in ai['attacks'] if k.startswith('9')])} attack heads from TAE hits / combos; DS2 damage "
                             "rows / hit capsules. Gameplay testing by the owner pending."}
            boss.update(v.get("boss_overrides", {}))
            phase_files = {}
            # DS2 switches weapon sets from its EzState AI (state not read yet): HP threshold per extra set, roster
            # 'weapon_phase_hp' {"2": 0.6} or 50 % / 30 % ...
            if weapon_tables[v["id"]] and not v.get("phases"):
                ai["phases"] = []
                for i, (w, t, _) in enumerate(weapon_tables[v["id"]]):
                    below = float(v.get("weapon_phase_hp", {}).get(str(w), 0.5 - 0.2 * i))
                    phase_files[f"ai_phase{i + 2}.json"] = t
                    # roster 'weapon_phase_transition' {"2": [clip]}: the source switch clip (Last Giant 75017101 tears the arm off)
                    transition = [c for c in v.get("weapon_phase_transition", {}).get(str(w), []) if c in durations]
                    ai["phases"].append({"below_hp": below, "transition": transition, "config": f"ai_phase{i + 2}.json",
                                         "source": f"DS2 weapon set {w} (behaviour {t['ds2']['behaviour']}); the switch is EzState-driven in DS2, "
                                                   f"here at {below:.0%} HP"})
            if v.get("phases"):  # HP-phase summons (Darklurker split, mirror phantoms): same table, plus the summons
                import copy
                ai["phases"] = []
                for i, ph in enumerate(v["phases"], start=2):
                    phase_files[f"ai_phase{i}.json"] = copy.deepcopy({k: val for k, val in ai.items() if k != "phases"})
                    ai["phases"].append({"below_hp": ph["below_hp"], "transition": ph.get("transition", []), "config": f"ai_phase{i}.json",
                                         "summons": ph.get("summons", []), "source": ph.get("source", "")})
            definitions[v["id"]] = (v, boss, ai, phase_files)
        report["variants"] = {k: {"hp": r["hp"], "attacks": len(definitions[k][2]["attacks"])} for k, r in variant_reports.items()}
        report["requestable"] = len(requestable)
        for r in spec:
            r.pop("source_sfx", None)
        ds3b.check_ranges(spec)
        write_json(work / "spec.json", {"rows": spec})
        b.nr("param-check", work / "spec.json")
        report["status"] = "staged"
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


def stage_vfx(b, src, dst, clips, spec, anibnd, donor, work, stage):
    """Converted DS2 effects -> package/sfx/sfxbnd_<dst>.ffxbnd.dcx, TAE 96 events on the staged anibnd, bullet visuals."""
    events = []
    for anim in read_json(src / "tae.json"):
        if anim["id"] not in clips:
            continue
        for e in anim["events"]:
            # 2104: effect for the event's span; 2100: one-shot spawn (its own length; Looking Glass Knight's shield)
            if e.get("part") == "sfx" and e["type"] in (2100, 2104) and int(e["params"].get("f1", 0)) > 0:
                events.append({"clip": anim["id"], "start": float(e["start"]), "end": float(e["end"]), "one_shot": e["type"] == 2100,
                               "fx": int(e["params"]["f1"]), "dummy": int(e["params"].get("f2", -1))})
    span = lambda e: None if e["one_shot"] else round(max(0.1, e["end"] - e["start"]), 2)
    uses = [{"source": e["fx"], "duration": span(e)} for e in events]
    bullets = [r for r in spec if r["param"] == "Bullet" and r.get("source_sfx")]
    for r in bullets:
        s = r["source_sfx"]
        if s.get("sfxId_Bullet", -1) > 0:
            uses.append({"source": s["sfxId_Bullet"], "persistent": True})
        if s.get("sfxId_Hit", -1) > 0:
            uses.append({"source": s["sfxId_Hit"]})
    if not uses:
        return {"status": "no effects"}
    sfx_out = stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx"
    report = ds2_vfx.stage(dst, uses, work, sfx_out, b)
    jobs = report["jobs"]
    key = lambda fx, dur=None, p=False: f"{fx}:{dur}:{int(p)}"
    out = {}
    for e in events:
        nid = jobs.get(key(e["fx"], span(e)))
        if nid:
            out.setdefault(e["clip"], []).append({"type": 96, "start": e["start"], "end": min(e["end"], e["start"] + 0.1),
                                                  "params": {"FFX ID": str(nid), "Dummy Poly ID": str(e["dummy"]), "Slot ID": "-1",
                                                             "Ignore Dummy Poly Angle": "0", "Follow Dummy Poly": "1",
                                                             "Restrict to Dummy Poly": "0", "Additional Spawn Condition": "0"}})
    if out:
        write_json(work / "vfx_events.json", [{"id": c, "events": evs} for c, evs in sorted(out.items())])
        b.nr("tae-synth", DS3_TAE_TEMPLATE, work / "vfx_events.json", work / "vfx_events_ds3.tae")
        ids = sorted({int(ev["params"]["FFX ID"]) for evs in out.values() for ev in evs})
        write_json(work / "vfx_mapping.json", {"effects": {str(i): i for i in ids}, "textures": {}, "models": {}})
        b.nr("fx-events", work / "vfx_events_ds3.tae", donor / f"{CHR_DONOR}.anibnd.dcx", work / "vfx_mapping.json", anibnd,
             work / "vfx_events_report.json")
    hits = 0
    for r in bullets:
        s = r["source_sfx"]
        ghost, impact = jobs.get(key(s.get("sfxId_Bullet", -1), None, True)), jobs.get(key(s.get("sfxId_Hit", -1)))
        if ghost or impact:
            r["copy_from"] = sekiro_params.VISUALS["emitter"]
            r["set"].update({"sfxId_Bullet": ghost or -1, "sfxId_Hit": impact or -1, "sfxId_Flick": impact or -1})
            hits += 1
    # "ok" only when the binder actually exists and carries effects. ds2_vfx.stage returns early with jobs {} when it
    # converted nothing, and this used to overwrite that with status "ok" (16 of 20 models reported ok / 0 jobs).
    staged = sfx_out.exists()
    report.update(tae_events=sum(len(v) for v in out.values()), bullets=hits, built=len(jobs),
                  binder=str(sfx_out.relative_to(ROOT)) if staged else None,
                  status="ok" if jobs and staged else "none built")
    return report


def install_package(cfg, dst, stage, work, definitions, animations, report):
    """The DS3 installer with DARK SOULS II folders / catalog fields."""
    if ds3b.game_running():
        raise RuntimeError("Close Nightreign before installing assets")
    import hashlib
    backup = ROOT / "backups/ds2" / work.name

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
    for path in sorted((stage / "audio").glob("*")):
        put(path, ROOT / "mod/audio" / dst / path.name)
    for path in sorted((stage / "sfx").glob("*.ffxbnd.dcx")):
        put(path, ROOT / "mod/sfx" / path.name)
    report["sfx_installed"] = [p.name for p in sorted((ROOT / "mod/sfx").glob(f"sfxbnd_{dst}.ffxbnd.dcx"))]
    # A wired grab needs the SHARED player receivers, not only this model's own archives: the installed ThrowParam
    # row's defAnimId is a c0000 clip family that tools/ds2/build_ds2_grabs.py installs. This used to echo
    # data/ds2_grabs.json, so four models reported "grabs: 1" with no victim side installed anywhere.
    report["grabs_receiver_installed"] = ({name: (ROOT / "mod/chr" / name).exists() for name in GRAB_RECEIVER_ARCHIVES}
                                          if report.get("grabs") else {})
    put(work / "spec.json", ROOT / "extracted/sekiro/roster_specs" / f"{dst}.json")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    music_path = ROOT / "data/poopreign/music_catalog.json"
    music = json.loads(music_path.read_text())
    for vid, (v, boss, ai, phase_files) in definitions.items():
        folder = ROOT / "bosses/DarkSouls2" / v["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        write_json(folder / "boss.json", boss, indent=2)
        write_json(folder / "ai.json", ai, indent=2)
        # Phase tables from an earlier roster are not loaded by anything (ai.json has no "phases" key pointing at
        # them) and contradict the current build; one of the five shipped today would fail LoadAi's clip validation
        # if it ever were loaded. Remove the ones this build does not produce.
        for stale in sorted(folder.glob("ai_phase*.json")):
            if stale.name not in phase_files:
                stale.unlink()
        for name, table in phase_files.items():
            write_json(folder / name, table, indent=2)
        write_json(folder / "animations.json", {"animations": animations})
        record = {"id": vid, "display_name": boss["display_name"], "source_game": "Dark Souls II", "model": dst, "kind": boss["kind"],
                  "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
                  "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": cfg["chr"],
                  "identity_review": "ds2 map generator + EnemyParam", "evidence": [f"Built by tools/ds2/build_ds2_enemy.py ({work.name})"],
                  "notes": boss["notes"]}
        entry = next((e for e in catalog["entries"] if e["id"] == vid), None)
        if entry:
            entry.clear()
            entry.update(record)
        else:
            catalog["entries"].append(record)
        # boss-arena BGM (MSB2 sound region -> FMOD event m<id> -> stream of frpg2_sm<area>.fsb; build_music.py 'ds2')
        for i, track in enumerate(v.get("music", [])):
            tid = vid if i == 0 else f"{vid}#phase{i + 1}"
            music["tracks"][tid] = {"source": "ds2", "sound": track["sound"], "map": track["map"], "region": track.get("region"),
                                    **({"registry": vid, "below_hp": track["below_hp"]} if "below_hp" in track else {})}
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
    music_path.write_text(json.dumps(music, indent=1) + "\n")
    report["backup"] = str(backup) if backup.exists() else None
    report["next"] = ["tools/.venv/Scripts/python.exe tools/convert/build_sekiro_regulation.py --install",
                      "tools/.venv/Scripts/python.exe tools/poopreign/build_music.py --install"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("key")
    p.add_argument("--install", action="store_true")
    p.add_argument("--skip-tool-build", action="store_true")
    p.add_argument("--reuse-extraction", action="store_true", help="reuse exported morpheme clips for combat/audio-only rebuilds")
    p.add_argument("--install-staged", action="store_true", help="install the newest staged build of KEY (no rebuild)")
    a = p.parse_args()
    if a.install_staged:
        cfg, _ = model_cfg(a.key)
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
        build(a.key, a.install, a.skip_tool_build, a.reuse_extraction)
