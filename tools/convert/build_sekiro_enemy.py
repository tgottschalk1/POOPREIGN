"""Build (and optionally install) one Sekiro roster model and all of its variants from data/sekiro_roster.json.

    tools/.venv/Scripts/python.exe tools/convert/build_sekiro_enemy.py c1010 [--install] [--skip-tool-build]

Pipeline (fresh workspace extracted/sekiro/build/<dst>-<time>/, sources read-only from the user's install):
  sekiro_extract.py      chrbnd/anibnd/behbnd/texbnd/fev/fsb, skeleton + spline clips, native Havok 2018 clips
  sekiro-model           original FLVER/materials/textures (animation bones first)
  nr-skeleton            original skeleton as native hkaSkeleton
  physics                original source capsules via sekiro_ragdoll_export + nr-ragdoll (native preview fallback)
  pack-anims / nr-tae    every converted clip; original attack-behavior + blend events (other source events dropped)
  tae-native-states      native critical/stance-break protocol events on the source receiver poses
  tae-projectiles        original bullet release events (native suffix) for the variants' projectile attacks
  nr-graph-remap         native graph roles -> original locomotion/reaction/critical clips; attack clips in forced slots
  sekiro_ai / params     per-variant controller table from the original battle goal; param rows from source params
Installs mod/chr/<dst>* (previous files backed up), bosses/Sekiro/<Folder>/, data/enemies.json entries, and the
per-model spec used by build_sekiro_regulation.py. Regulation is rebuilt separately (all roster models at once).
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
import sekiro_ai  # noqa: E402
import sekiro_params  # noqa: E402
import sekiro_vfx  # noqa: E402
from sekiro_extract import extract  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
PY = sys.executable
ENV = {**{k.upper(): v for k, v in os.environ.items()}, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"}
CHR_DONOR = "c4600"
# Graphs with native grab-owner states (Throw 4100/4110), every critical receiver and ~224 forced slots
# (NrTool graph-caps): Godrick Knight for humans, Snowfield Troll for large enemies.
BEHAVIOR_DONOR = {"human": "c4351", "large": "c4602"}
# Reviewed native template TAEs (projectile suffix, mask events, resident FFX) stay on the original donors.
TEMPLATE_DONOR = {"human": "c4350", "large": "c4600"}
# Native projectile release templates (docs/DS1_NATIVE_PROJECTILES.md).
PROJECTILE_TEMPLATE = {"human": (3024, 301), "large": (3000, 101)}


def roster():
    return json.loads((ROOT / "data/sekiro_roster.json").read_text())["models"]


class Build:
    def __init__(self, chr_id, work):
        self.chr, self.work, self.steps = chr_id, work, []

    def run(self, *args, allow_fail=False):
        command = [str(a) for a in args]
        result = subprocess.run(command, cwd=ROOT, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
        name = f"{len(self.steps):02}-{Path(command[0]).stem}-{command[1] if len(command) > 1 and len(command[1]) < 30 and '\\' not in command[1] and '/' not in command[1] else 'run'}"
        name = re.sub(r"[^\w.-]", "_", name)
        (self.work / (name + ".log")).write_text(result.stdout + result.stderr, encoding="utf-8")
        self.steps.append({"command": command, "exit": result.returncode, "log": name + ".log"})
        if result.returncode and not allow_fail:
            raise RuntimeError(f"{name} failed:\n{(result.stdout + result.stderr)[-2500:]}")
        print(("OK " if not result.returncode else "FAILED ") + name, flush=True)
        return result

    def nr(self, *args, **kw):
        return self.run(TOOL, *args, **kw)


def first_clip(clips, group, logicals):
    return sekiro_ai.first(clips, group, logicals)


def roles(clips, group, size, loco):
    f = lambda *ids: first_clip(clips, group, ids)
    r = {"0": loco["idle"], "20": loco["idle"], "2000": loco["walk"], "2001": f(405001) or loco["walk"],
         "2002": f(405002) or loco["walk"], "2003": f(405003) or loco["walk"], "2300": loco["walk"], "2100": loco["run"],
         "5000": loco["turn"]["left90"], "5001": loco["turn"]["right90"], "5002": loco["turn"]["left180"], "5003": loco["turn"]["right180"],
         "5010": loco["turn"]["left90"], "5011": loco["turn"]["right90"], "5012": loco["turn"]["left180"], "5013": loco["turn"]["right180"],
         "6001": f(405001) or loco["walk"], "10000": loco["death"], "10001": loco["dead"]}
    hit = f(8000, 8010, 8020)
    if hit:
        for k in ("8030", "8031", "8032", "8033", "8140", "8141", "8142", "8143"):
            r[k] = hit
    states = []
    if size == "human":
        # The engine reports family-specific receiver ids (c4350: backstab 11000/11070, riposte 11010/11060):
        # every variant needs a role or it plays an absent donor clip (frozen receiver).
        back, back_lethal = f(12000, 12001), f(12001, 12000)
        front, front_lethal, corpse = f(12100, 12110), f(12110, 12100), f(12120, 10001)
        crit = {"8500": f(8300, 8400), "8501": f(8301, 8300, 8400), "8700": f(8310, 8301, 8330),
                "11000": back, "11070": back, "11001": back_lethal, "11071": back_lethal,
                "11010": front, "11060": front, "11011": front_lethal, "11061": front_lethal, "11012": corpse, "11062": corpse}
    else:
        crit = {"8700": loco["posture_break"], "11050": f(12100, 12000, 12110), "11060": f(12100, 12000, 12110),
                "11051": f(12110, 12001, 12000), "11061": f(12110, 12001, 12000)}
    for native, clip in crit.items():
        if clip is not None:
            r[native] = clip
    # One native protocol per distinct source clip (TAE events live on the source clip entry).
    used = set()
    for native, clip in crit.items():
        if clip is not None and clip not in used:
            used.add(clip)
            states.append({"animation": clip, "native_animation": int(native)})
    return {k: {"to": v, "role": "original Sekiro clip"} for k, v in r.items() if v is not None}, states


def resident_effects(chr_id, npcs):
    """(source effect id, dummy) of always-on character visuals: NpcParam spEffectIDs -> SpEffectVfxParam midst effects
    that belong to this character (Sekiro naming 6<chr>xx), e.g. Blazing Bull 3137005 -> 613700 @ dummies 30/31."""
    sp = {r["id"]: r["fields"] for r in json.loads((ROOT / "extracted/sekiro/params/all/SpEffectParam.json").read_text())["rows"]}
    vfx = {r["id"]: r["fields"] for r in json.loads((ROOT / "extracted/sekiro/params/all/SpEffectVfxParam.json").read_text())["rows"]}
    found = []
    for npc in npcs:
        fields = sekiro_params.table("NpcParam")[npc]
        for k, effect in fields.items():
            if not k.startswith("spEffectID") or effect <= 0 or effect not in sp:
                continue
            for key, vid in sp[effect].items():
                v = vfx.get(vid) if "vfx" in key.lower() else None
                if v and str(v.get("midstSfxId", -1)).startswith("6" + chr_id[1:4]):
                    found.append((v["midstSfxId"], v.get("midstDmyId", -1)))
    return sorted(set(found))


def apply_boost(ai, tae, spec, any_variant):
    """Phase escalation: multiply the weight of acts whose clips deal the given element (source TAE judges ->
    source behavior -> attack/bullet damage), e.g. Isshin's lightning phase, Demon of Hatred's fire."""
    boost = spec["boost"]
    field = {"thunder": "atkThun", "fire": "atkFire", "magic": "atkMag"}[boost["element"]]
    npc = sekiro_params.table("NpcParam")[spec.get("npc", any_variant["npc"])]
    behaviors = {f["behaviorJudgeId"]: f for f in sekiro_params.table("BehaviorParam").values() if f["variationId"] == npc["behaviorVariationId"]}

    def elemental(ref_type, ref, depth=0):
        if ref_type == 0:
            return sekiro_params.table("AtkParam_Npc").get(ref, {}).get(field, 0) > 0
        bullet = sekiro_params.table("Bullet").get(ref)
        if not bullet or depth > 4:
            return False
        return (sekiro_params.table("AtkParam_Npc").get(bullet.get("atkId_Bullet", -1), {}).get(field, 0) > 0 or
                (bullet.get("HitBulletID", -1) > 0 and elemental(1, bullet["HitBulletID"], depth + 1)))
    hot = set()
    for anim in tae:
        for e in anim["events"]:
            if e["type"] in (1, 2):
                judge = int(str(e["params"].get("Behavior Judge ID", "-1")).split("(")[0])
                b = behaviors.get(judge)
                if b and elemental(b["refType"], b["refId"]):
                    hot.add(anim["id"])
    original = [dict(band["weights"]) for band in ai["bands"]]
    for head, attack in ai["attacks"].items():
        chain = [attack["animation"]] + [ai["attacks"][str(c)]["animation"] for br in attack.get("combo_branches", []) for c in br["clips"]]
        if head.startswith("9") and hot.intersection(chain):
            for band in ai["bands"]:
                if head in band["weights"]:
                    band["weights"][head] = min(5000, round(band["weights"][head] * boost.get("factor", 4)))
    for band, before in zip(ai["bands"], original):  # factor 0 (phase 1 without fire) must not empty a band
        if sum(band["weights"].values()) <= 0:
            band["weights"] = before
    ai["boost"] = {**boost, "clips": sorted(hot)}


def apply_overrides(ai, loco, overrides):
    """Reviewed per-variant clip overrides (e.g. boss death = final deathblow clip)."""
    for key, value in overrides.items():
        if key == "turn":
            ai["turn"].update(value); loco["turn"].update(value)
        elif key in ("idle", "death", "walk", "run"):
            ai[key] = value; loco[key] = value
        elif key in ("dead", "posture_break", "back", "left", "right"):
            loco[key] = value
            if key in ("back", "left", "right"):
                ai["reposition"][{"back": "step_back", "left": "strafe_left", "right": "strafe_right"}[key]] = value
        else:
            raise ValueError(f"unknown locomotion override {key}")


def donor_lengths(tae_text):
    lengths, current = {}, None
    for line in tae_text.splitlines():
        m = re.match(r"anim\s+(\d+) ", line)
        if m:
            current = int(m[1]); lengths[current] = 0.0
            continue
        m = re.match(r"\s+(\d+\.\d+)-\s*(\d+\.\d+)", line)
        if m and current is not None:
            end = float(m[2])
            if end < 99:
                lengths[current] = max(lengths[current], end)
    return lengths


def build(chr_id, install=False, skip_tool_build=False):
    cfg = roster()[chr_id]
    # Roster keys are unique build units; several (e.g. boss phase models c5400/c5401) may share one source character.
    key, chr_id = chr_id, cfg.get("source", chr_id)
    dst, size = cfg["dst"], cfg["size"]
    work = ROOT / "extracted/sekiro/build" / f"{dst}-{datetime.now():%Y%m%d-%H%M%S}"
    work.mkdir(parents=True)
    b = Build(chr_id, work)
    report = {"model": key, "source": chr_id, "dst": dst, "size": size, "status": "building", "steps": b.steps}
    try:
        if not skip_tool_build:
            b.run("dotnet", "build", ROOT / "tools/NrTool/NrTool.csproj", "-c", "Release", "-o", TOOL.parent, "--no-restore")
        if dst != chr_id or True:
            listing = b.nr("list", rf"^/chr/{dst}\.").stdout
            if listing.strip() != "0 file(s)":
                raise ValueError(f"{dst} collides with a native Nightreign character")
        src = extract(chr_id, cfg.get("textures", [chr_id]), dst=dst, bone_budget=cfg.get("bone_budget"))
        reassign = src / "export/bone_reassign.json"
        ENV["SEKIRO_BONE_REASSIGN"] = str(reassign) if reassign.exists() else ""  # reviewed texture binders (own binder by default)
        if not (src / "tae.json").exists():
            b.nr("tae-dump", src / f"animations/{chr_id}.anibnd.dcx", "SDT", "--json", src / "tae.json")
        tae = json.loads((src / "tae.json").read_text())
        manifest = src / "export/clips/manifest.json"
        clips = {c["anim_id"] for c in json.loads(manifest.read_text())["clips"] if c["status"] == "ok"}
        native_clips = src / ("nr_animations" if dst == chr_id else f"nr_animations_{dst}")

        # Per-variant controller tables from the original battle goals.
        variants, required, ai_tables = cfg["variants"], set(), {}
        essential, ranked = [], []  # slot priority: every table's locomotion/stagger first, then attacks by weight

        def table(goal, group, spec):
            ai, loco = sekiro_ai.build(goal, manifest, group, tuple(spec.get("extra_groups", [])), spec.get("distance_offset_m", 0.0),
                                       tae=tae, size=size)
            apply_overrides(ai, loco, spec.get("loco", {}))
            if spec.get("boost"):
                apply_boost(ai, tae, spec, variants[0])
            core = [ai["idle"], ai["death"], ai["walk"], ai["run"], *ai["turn"].values(),
                    *(ai["reposition"][k] for k in ("step_back", "strafe_left", "strafe_right", "leave")),
                    loco["posture_break"], sekiro_ai.first(clips, group, (8300, 8000)) or loco["posture_break"]]
            essential.extend(core)
            weight = {k: max(b["weights"].get(k, 0) for b in ai["bands"]) for k in ai["attacks"]}
            for head in sorted((k for k in ai["attacks"] if k.startswith("9")), key=lambda k: -weight[k]):
                ranked.append((weight[head], ai["attacks"][head]["animation"]))
                for branch in ai["attacks"][head].get("combo_branches", []):
                    ranked.extend((weight[head], ai["attacks"][str(c)]["animation"]) for c in branch["clips"])
            return ai, loco, set(core) | {a["animation"] for a in ai["attacks"].values()}
        phase_tables = {}
        for v in variants:
            ai, loco, needed = table(v["goal"], v["group"], v)
            ai_tables[v["id"]] = (ai, loco)
            required |= needed | set(v.get("intro", []))
            essential.extend(v.get("intro", []))
            phase_tables[v["id"]] = []
            for ph in v.get("phases", []):
                pai, ploco, pneeded = table(ph["goal"], ph["group"], ph)
                required |= pneeded | set(ph.get("transition", []))
                essential.extend(ph.get("transition", []))
                phase_tables[v["id"]].append((ph, pai, ploco))
        primary_ai, primary_loco = ai_tables[variants[0]["id"]]
        graph_roles, states = roles(clips, variants[0]["group"], size, primary_loco)
        # Paired grabs (data/sekiro_grabs.json from build_sekiro_grabs_roster.py): native throw-owner states keep their
        # identity (the engine and ThrowParam select 4100/4110) and play the original owner clips.
        grabs_file = ROOT / "data/sekiro_grabs.json"
        grabs = json.loads(grabs_file.read_text())["models"].get(key, []) if grabs_file.exists() else []
        source_ids = {a["id"] for a in tae}
        grab_aliases, grab_states = {}, set()
        for g in grabs:
            slot = g["slot"]
            # The grabbing variant may not be the first (Taro: the bell variant, group 200, smashes the bell down).
            owner_groups = [g for g in dict.fromkeys(v["group"] for v in variants) if g * 1000000 + slot in clips]
            atk = owner_groups[0] * 1000000 + slot if owner_groups else None
            kill = atk + 1 if atk is not None and atk + 1 in clips else atk
            if atk is None:
                g["skip"] = f"no owner clip {slot}"
                continue
            for sid, clip, extra in ((slot, atk, {}), (slot + 1, kill, {}), (slot + 2, kill, {}), (slot + 3, atk, {"pose_at": 0})):
                graph_roles[str(sid)] = {"to": clip, "state_id": sid, "native_only": True, "role": "original paired owner", **extra}
                grab_states |= {sid, clip}
                if clip != sid and sid not in source_ids:
                    grab_aliases[str(sid)] = clip
        report["grabs"] = grabs

        # Donor assets.
        donor = work / "donor"
        for name in (f"{CHR_DONOR}.chrbnd", f"{CHR_DONOR}.anibnd", f"{CHR_DONOR}_div00.anibnd"):
            b.nr("extract", f"/chr/{name}.dcx", donor)
        bdonor = BEHAVIOR_DONOR[size]
        bdir = donor / f"{bdonor}.anibnd.dcx.unpacked"
        b.nr("extract", "/chr/c4350.anibnd.dcx", donor)  # template TAE (masks, projectile suffix, resident FFX)
        if bdonor not in (CHR_DONOR, "c4350"):
            b.nr("extract", f"/chr/{bdonor}.anibnd.dcx", donor)
        template_tae = donor / f"{TEMPLATE_DONOR[size]}.anibnd.dcx.unpacked/{TEMPLATE_DONOR[size]}.tae"
        dchr = donor / f"{CHR_DONOR}.chrbnd.dcx.unpacked"
        danim = donor / f"{CHR_DONOR}.anibnd.dcx.unpacked"
        stage = work / "package"
        b.nr("clone-chr", CHR_DONOR, dst, stage)
        if bdonor != CHR_DONOR:
            b.nr("clone-beh", bdonor, dst, stage)
        for p in (stage / "chr").glob(f"{dst}_div*.anibnd.dcx"):
            p.unlink()
        chrbnd, anibnd, behbnd = [stage / "chr" / f"{dst}.{k}.dcx" for k in ("chrbnd", "anibnd", "behbnd")]

        # Model, skeleton, physics.
        textures = ";".join(str(p) for p in sorted((src / "textures").glob("*.texbnd.dcx"),
                                                       key=lambda p: (p.name != f"{chr_id}.texbnd.dcx", p.name)))
        if not textures:
            raise FileNotFoundError(f"{chr_id}: no texture binders")
        b.nr("sekiro-model", src / f"model/{chr_id}.chrbnd.dcx", textures, ROOT / "extracted/sekiro/materials/allmaterialbnd.mtdbnd.dcx",
             donor / f"{CHR_DONOR}.chrbnd.dcx", work, dst, src / "export/skeleton.json", ROOT / "extracted/sekiro/common_textures/common_body.tpf.dcx")
        if chr_id == "c7020":
            import sekiro_textures
            ENV["SEKIRO_GHOST_TEXTURES"] = str(sekiro_textures.ghost_arm(work, src / f"textures/{chr_id}.texbnd.dcx", b.nr))
            try:
                b.nr("sekiro-model", src / f"model/{chr_id}.chrbnd.dcx", textures, ROOT / "extracted/sekiro/materials/allmaterialbnd.mtdbnd.dcx",
                     donor / f"{CHR_DONOR}.chrbnd.dcx", work, dst, src / "export/skeleton.json", ROOT / "extracted/sekiro/common_textures/common_body.tpf.dcx")
            finally:
                ENV.pop("SEKIRO_GHOST_TEXTURES", None)
        b.nr("nr-skeleton", danim / "skeleton.hkx", src / "export/skeleton.json", dst, work / "skeleton.hkx")
        physics = "source"
        hkx = next((src / f"model/{chr_id}.chrbnd.dcx.unpacked").glob(f"{chr_id}.[hH][kK][xX]"), None)
        ok = hkx is not None and not cfg.get("bone_budget") and not b.run(PY, ROOT / "tools/convert/sekiro_ragdoll_export.py", hkx, work / "ragdoll_source.json", allow_fail=True).returncode
        ok = ok and not b.nr("nr-ragdoll", dchr / f"{CHR_DONOR}.hkx", work / "ragdoll_source.json", work / "skeleton.hkx", work / "physics.hkx", allow_fail=True).returncode
        if not ok:
            physics = "native-preview"
            b.nr("nr-physics-preview", dchr / f"{CHR_DONOR}.hkx", work / "skeleton.hkx", work / "physics.hkx", work / "physics_preview.json")
        b.run(PY, ROOT / "tools/convert/hk_fix_relarrays.py", work / "physics.hkx", work / "physics_fixed.hkx", dchr / f"{CHR_DONOR}.hkx")
        b.nr("binder-replace", chrbnd, 200, work / f"{dst}.flver")
        b.nr("binder-set", chrbnd, 300, f"{dst}.hkx", work / "physics_fixed.hkx")
        if (work / "physics.hkxpwv").exists():
            b.nr("binder-set", chrbnd, 500, f"{dst}.hkxpwv", work / "physics.hkxpwv")
        b.nr("binder-remove", chrbnd, 700, 1200)
        if size == "large":
            # Native stance-break critical rows judge range from dummies 230/242: place them on the source lock-on point.
            dummies = json.loads(b.nr("flver-info", work / f"{dst}.flver").stdout.split("\n", 1)[1]) if False else None
            (work / "dummy_copies.json").write_text(json.dumps({"copies": {"230": 220, "242": 220}}))
            b.nr("flver-dummies", chrbnd, work / "dummy_copies.json", allow_fail=True)

        # Animations, events, native protocols.
        b.nr("binder-replace", anibnd, 4000000, work / "skeleton.hkx")
        b.nr("binder-remove", anibnd, 6300000, 6300001, 6300002, 6300003)
        b.nr("pack-anims", donor / f"{CHR_DONOR}_div00.anibnd.dcx", danim / f"{CHR_DONOR}_div00.blf", anibnd, native_clips, dst, stage / "chr")
        eventmap = work / "eventmap.json"
        mask_template = str(donor / "c4350.anibnd.dcx.unpacked/c4350.tae") if (donor / "c4350.anibnd.dcx.unpacked/c4350.tae").exists() else str(danim / f"{CHR_DONOR}.tae")
        eventmap.write_text(json.dumps({"events": {"1": {"to": 1, "meaning": "reviewed attack behavior fields"},
                                                   "16": {"to": 16, "meaning": "parameterless blend"},
                                                   # SDT and NR share these layouts byte for byte (weapon draw/sheathe, temporary props).
                                                   "233": {"to": 233, "meaning": "Change Character Draw Mask", "copy_ranges": [[0, 32]], "native_template": mask_template},
                                                   "711": {"to": 711, "meaning": "Hide Model Mask", "copy_ranges": [[0, 32]], "native_template": mask_template},
                                                   "713": {"to": 713, "meaning": "Show Model Mask", "copy_ranges": [[0, 32]], "native_template": mask_template},
                                                   # Original paired throw damage (Throw Attack Behavior judge), as for the Chained Ogre.
                                                   "304": {"to": 304, "meaning": "throw attack behavior", "copy_ranges": [[4, 4]],
                                                           "native_template": str(ROOT / "extracted/sekiro/c5020/native_grab/c4630.anibnd.dcx")}},
                                        "aliases": grab_aliases}))
        b.nr("nr-tae", src / f"animations/{chr_id}.anibnd.dcx", danim / f"{CHR_DONOR}.tae", eventmap, dst, anibnd, work / "tae_report.json")
        donor_tae = bdir / f"{bdonor}.tae"
        if not donor_tae.exists():  # graph variants (c4351, c4602) share their family's animations/TAE
            donor_tae = template_tae
        lengths = donor_lengths(b.nr("tae-dump", donor_tae, "NR").stdout)
        durations = {c["anim_id"]: c["duration"] for c in json.loads(manifest.read_text())["clips"] if c["status"] == "ok"}
        for s in states:
            donor_len = lengths.get(s["native_animation"], 0)
            s["time_scale"] = round(min(4.0, max(0.05, durations[s["animation"]] / donor_len)), 4) if donor_len > 0 else 1.0
            s["event_types"] = [0, 67]
        states = [s for s in states if s["native_animation"] in lengths]
        (work / "native_states.json").write_text(json.dumps({"states": states}, indent=2))
        if states:
            b.nr("tae-native-states", anibnd, donor_tae, work / "native_states.json", work / "native_states_report.json")

        # Params (per variant) and projectile release events (shared anibnd).
        spec, projectile_events, variant_reports = [], {}, {}
        for v in variants:
            ai, _ = ai_tables[v["id"]]
            used = {a["animation"] for a in ai["attacks"].values()}
            for _, pai, _ in phase_tables[v["id"]]:
                used |= {a["animation"] for a in pai["attacks"].values()}
            rows, info = sekiro_params.variant_rows({**v, "size": size, "index": variants.index(v),
                                                     "grab_slots": [g["slot"] for g in grabs if not g.get("skip")]}, dst, tae, used)
            spec.extend(rows)
            variant_reports[v["id"]] = info
            for anim, judges in info["projectile_events"].items():
                projectile_events.setdefault(anim, set()).update(judges)
        receivers = {"backstab": first_clip(clips, variants[0]["group"], (12000,)) or 12000,
                     "riposte": first_clip(clips, variants[0]["group"], (12100,)) or 12100}
        # Backstab only for ordinary human enemies (user rule: bosses and e.g. the Senpou rat cannot be backstabbed).
        backstab = cfg.get("backstab", size == "human" and all(v["kind"] == "enemy" for v in variants))
        spec.extend(sekiro_params.receiver_rows(dst, size, receivers, backstab))
        spec.extend(sekiro_params.grab_pair_rows(dst, [g for g in grabs if not g.get("skip")]))
        report["backstab"] = backstab
        if projectile_events:
            template = PROJECTILE_TEMPLATE[size]
            (work / "projectile_events.json").write_text(json.dumps({"template_animation": template[0], "template_judge": template[1], "source_layout": "SDT",
                "animations": {k: sorted(s) for k, s in projectile_events.items()}}, indent=2))
            b.nr("tae-projectiles", src / f"animations/{chr_id}.anibnd.dcx", template_tae, work / "projectile_events.json", anibnd,
                 work / "projectile_events_report.json")

        # Original visual effects (TAE event 96) -> per-character native sfx binder.
        if not cfg.get("skip_vfx"):
            try:
                bullet_fx = {v for r in spec if r["param"] == "Bullet" for v in r.get("source_sfx", {}).values() if v and v > 0}
                resident = resident_effects(chr_id, [v["npc"] for v in variants])
                bullet_fx |= {fx for fx, _ in resident}
                report["vfx"] = sekiro_vfx.stage(chr_id, dst, list(roster()).index(key), tae, clips, anibnd,
                                                 donor / f"{CHR_DONOR}.anibnd.dcx", work, stage / "sfx" / f"sfxbnd_{dst}.ffxbnd.dcx",
                                                 extra=bullet_fx, persistent={fx for fx, _ in resident})
                fx_map = {int(k): v for k, v in report["vfx"].get("mapping", {}).items()}
                points = [{"ffx": fx_map[fx], "dummy": dmy} for fx, dmy in resident if fx in fx_map]
                if points:  # persistent original body effects (Blazing Bull's burning straw, ...)
                    deaths = {a["death"] for a, _ in ai_tables.values()} | {loco["dead"] for _, loco in ai_tables.values()}
                    durations_file = work / "durations.json"
                    durations_file.write_text(json.dumps({"animations": [{"id": c["anim_id"], "duration": c["duration"]}
                        for c in json.loads(manifest.read_text())["clips"] if c["status"] == "ok"]}))
                    (work / "resident_ffx.json").write_text(json.dumps({"comment": "original Sekiro resident SpEffect visuals",
                        "template_animation": 1701, "template_ffx": 1651, "template_dummy": 960, "effects": points,
                        "exclude_animations": sorted(deaths)}, indent=2))
                    b.nr("tae-ffx", anibnd, donor / "c4350.anibnd.dcx.unpacked/c4350.tae", work / "resident_ffx.json",
                         durations_file, work / "resident_ffx_report.json")
                    report["resident_effects"] = points
                import sekiro_status
                sekiro_status.projectile_visuals(spec, sekiro_params.table, fx_map)
                print(f"VFX {chr_id}: {len(report['vfx']['converted'])} effects, {len(report['vfx']['skipped'])} skipped", flush=True)
            except Exception as error:  # effects are additive; never block the character on them
                report["vfx"] = {"status": "failed", "error": str(error)[-800:]}
                print(f"WARNING VFX {chr_id} failed: {str(error)[-300:]}", flush=True)

        # Graph: native roles + forced request slots for every controller clip.
        # Variant graphs may ship a compendium-dependent skeleton (Snowfield Troll); their family skeleton is identical.
        if b.nr("nr-rig-retarget", behbnd, bdir / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json", allow_fail=True).returncode:
            b.nr("nr-rig-retarget", behbnd, template_tae.parent / "skeleton.hkx", work / "skeleton.hkx", "-", work / "rig.json")
        reactions = sorted({int(r["to"]) for r in graph_roles.values()})
        graph = {"comment": "Generated by build_sekiro_enemy.py: native roles -> original Sekiro clips; controller clips first in forced slots.",
                 "event_slot_prefix": "Event2", "roles": graph_roles,
                 "request_priority": list(dict.fromkeys(essential + [c for _, c in sorted(ranked, key=lambda r: -r[0])] + sorted(required)))}
        (work / "graph_map.json").write_text(json.dumps(graph, indent=2))
        b.nr("nr-graph-remap", behbnd, work / "graph_map.json", native_clips, work / "graph_report.json")
        requests = json.loads((work / "anim_requests.json").read_text())
        requestable = {int(k) for k in requests}  # forced-request slots only (the controller requests by id)
        for p in stage.rglob("*"):
            pass
        for lod in ("h", "l"):
            shutil.copy2(work / f"{dst}_{lod}.texbnd.dcx", stage / "chr")

        # Per-variant definitions.
        durations_all = {c["anim_id"]: (c["duration"], c["source_entry"]) for c in json.loads(manifest.read_text())["clips"] if c["status"] == "ok"}
        animations = [{"id": i, "name": f"original Sekiro {durations_all[i][1][:-4]}", "duration": durations_all[i][0],
                       "loop": i % 1000000 in (0, 400000), "request": requests.get(str(i), -1)} for i in sorted(durations_all)]
        # Native grab-owner states keep their engine identity; the controller and Boss Lab need them listed.
        for k, r in graph_roles.items():
            if "state_id" in r and r["to"] in durations_all and not any(a["id"] == r["state_id"] for a in animations):
                animations.append({"id": r["state_id"], "name": f"native paired state {k} (original {r['to']})",
                                   "duration": durations_all[r["to"]][0], "loop": False, "request": -1})
        definitions = {}
        def finalize(ai, loco, v, group):
            dropped = sorted(k for k, a in ai["attacks"].items() if a["animation"] not in requestable)
            for k in dropped:
                ai["attacks"].pop(k)
            for band in ai["bands"]:
                band["weights"] = {k: w for k, w in band["weights"].items() if k in ai["attacks"]}
            ai["bands"] = [b for b in ai["bands"] if sum(b["weights"].values()) > 0 or b["min_dist"] == 0]
            ai["reposition_odds"] = {k: o for k, o in ai["reposition_odds"].items() if k in ai["attacks"]}
            for a in ai["attacks"].values():
                for br in a.get("combo_branches", []):
                    br["clips"] = [c for c in br["clips"] if str(c) in ai["attacks"]]
                a["combo_branches"] = [br for br in a.get("combo_branches", []) if br["clips"]]
                if not a["combo_branches"]:
                    a.pop("combo_branches"); a.pop("combo_require_range", None)
            # Only paired receivers are engine-owned; stagger/stance clips are ordinary reactions the controller releases.
            ai["critical_reactions"] = sorted(({int(r["to"]) for k, r in graph_roles.items() if k.startswith("11")} -
                                               {loco["posture_break"], first_clip(clips, group, (8300, 8000))}) | grab_states)
            ai["reactions"] = sorted(set(ai["reactions"]) | {int(graph_roles[k]["to"]) for k in ("8500", "8501", "8700") if k in graph_roles})
            ai["turn_speed_deg"] = max(90.0, float(sekiro_params.table("NpcParam")[v["npc"]]["turnVellocity"]))
            ai["reactions"] = sorted(set(ai["reactions"]) | {loco["posture_break"]})
            hp = variant_reports[v["id"]]["hp"]
            if size == "large":
                ai["stagger"] = {"threshold": max(400, round(hp * 0.30)), "clips": [loco["posture_break"]], "reset_time": 8.0,
                                 "comment": "Controller posture break (HP-damage approximation of Sekiro posture). Critical eligibility comes only from the native stance-break state."}
            else:
                clip = first_clip(clips, group, (8300, 8000)) or loco["posture_break"]
                ai["reactions"] = sorted(set(ai["reactions"]) | {clip})
                boss = v["kind"] == "boss"
                share = {"boss": 0.5, "miniboss": 0.35, "enemy": 0.25}[v["kind"]]
                ai["stagger"] = {"threshold": max(60, round(hp * share)), "clips": [clip], "reset_time": 6.0 if boss else 4.0,
                                 "comment": "Controller posture break approximation."}
            # Ranged attacks: aim before the windup and keep tracking until the first projectile release.
            releases = {a["id"]: min(e["start"] for e in a["events"] if e["type"] == 2) for a in tae if any(e["type"] == 2 for e in a["events"])}
            for attack in ai["attacks"].values():
                if attack["animation"] in releases:
                    attack["track_until"] = round(min(3.0, releases[attack["animation"]]), 3)
                    attack["aim_tolerance_deg"] = 10
            ai["dropped_unrequestable"] = dropped
            if dropped:
                print(f"WARNING {v['id']} goal {ai['source_goal']}: {len(dropped)} actions without request slots dropped: {dropped}")
            if not any(sum(b["weights"].values()) for b in ai["bands"]):
                raise RuntimeError(f"{v['id']}: no requestable attacks left for goal {ai['source_goal']}")

        for v in variants:
            ai, loco = ai_tables[v["id"]]
            finalize(ai, loco, v, v["group"])
            phase_files = {}
            if phase_tables[v["id"]]:
                ai["phases"] = []
                for index, (ph, pai, ploco) in enumerate(phase_tables[v["id"]], start=2):
                    finalize(pai, ploco, v, ph["group"])
                    name = f"ai_phase{index}.json"
                    phase_files[name] = pai
                    ai["phases"].append({"below_hp": ph["below_hp"], "transition": [t for t in ph.get("transition", []) if t in requestable],
                                         "config": name, "source_goal": ph["goal"], "source_group": ph["group"]})
            info = variant_reports[v["id"]]
            boss = {"id": v["id"], "display_name": v["name"], "source_game": "Sekiro", "kind": v["kind"], "origin": "import",
                    "status": "IMPLEMENTED_PENDING_USER_TEST", "spawnable": not v.get("companion_only", False),
                    "spawn": {"model": dst, "npc_param": info["npc"], "think_param": info["npc"], "chara_init_param": -1},
                    "health_bar_name": v["name"], "test_arena": {"spawn_distance_m": v.get("spawn_distance_m", 6)},
                    "source": {"chr": chr_id, "npc_param": v["npc"], "think_param": v["think"], "battle_goal": v["goal"],
                               "behavior_variation": info["variation"], "anim_group": v["group"]},
                    "controller": {"type": "import-table", "config": "ai.json"},
                    "pipeline": {"tool": "tools/convert/build_sekiro_enemy.py", "size": size, "physics": physics,
                                 "critical": ("parry+backstab" if backstab else "parry/riposte only, no backstab") if size == "human" else "stance-break only (native throwType 24/25 in SpEffect36 window)",
                                 "hp": info["hp"], "source_hp": info["source_hp"], "poise": info["poise"],
                                 "skipped_judges": info["skipped"], "projectile_events": info["projectile_events"]},
                    "notes": f"Original model/textures/skeleton/{len(durations_all)} clips; AI from source goal {v['goal']} "
                             f"({len([k for k in ai['attacks'] if k.startswith('9')])} acts); source hitboxes/damage; {physics} physics. "
                             "Gameplay testing by user pending."}
            if v.get("companions"):
                boss["companions"] = v["companions"]
            sp_table = {r["id"]: r["fields"] for r in json.loads((ROOT / "extracted/sekiro/params/all/SpEffectParam.json").read_text())["rows"]}
            npc_fields = sekiro_params.table("NpcParam")[v["npc"]]
            boss["audio_states"] = sorted({sp_table[e]["stateInfo"] for k, e in npc_fields.items()
                                           if k.startswith("spEffectID") and e in sp_table and sp_table[e]["stateInfo"] > 0})
            if v.get("mounted"):
                ai["mounted"] = v["mounted"]
                ai["run_distance"] = 0.1
            if v.get("successor"):
                boss["successor"] = v["successor"]
            if v.get("intro"):
                boss["intro"] = [c for c in v["intro"] if c in requestable]
            if "spawnable" in v:
                boss["spawnable"] = v["spawnable"]
            boss.update(v.get("boss_overrides", {}))
            definitions[v["id"]] = (v, boss, ai, phase_files)
        report["variants"] = {k: {"hp": r["hp"], "attacks": len(definitions[k][2]["attacks"]), "phases": len(definitions[k][3]) + 1} for k, r in variant_reports.items()}
        report["physics"] = physics
        report["required"] = len(required)
        report["requestable"] = len(requestable)
        for r in spec:
            r.pop("source_sfx", None)
        (work / "spec.json").write_text(json.dumps({"rows": spec}, indent=1))
        b.nr("param-check", work / "spec.json")
        report["status"] = "staged"
        if install:
            install_package(chr_id, dst, stage, work, definitions, animations, report)
            report["status"] = "installed"
    except Exception as error:
        report.update(status="failed", error=str(error))
        raise
    finally:
        (work / "build_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(work, report["status"], flush=True)
    return work


def install_package(chr_id, dst, stage, work, definitions, animations, report):
    if "nightreign.exe" in subprocess.check_output(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV"], text=True).lower():
        raise RuntimeError("Close Nightreign before installing assets")
    backup = ROOT / "backups/sekiro_roster" / work.name
    for path in sorted((stage / "chr").glob(f"{dst}*")):
        target = ROOT / "mod/chr" / path.name
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
        if hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(path.read_bytes()).digest():
            raise RuntimeError(f"install hash mismatch {target}")
    for path in sorted((stage / "sfx").glob(f"sfxbnd_{dst}.ffxbnd.dcx")):
        target = ROOT / "mod/sfx" / path.name
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            backup.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup / path.name)
        shutil.copy2(path, target)
    specs = ROOT / "extracted/sekiro/roster_specs"
    specs.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / "spec.json", specs / f"{dst}.json")
    catalog_path = ROOT / "data/enemies.json"
    catalog = json.loads(catalog_path.read_text())
    for vid, (v, boss, ai, phase_files) in definitions.items():
        folder = ROOT / "bosses/Sekiro" / v["folder"]
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "boss.json").write_text(json.dumps(boss, indent=2) + "\n")
        (folder / "ai.json").write_text(json.dumps(ai, indent=2) + "\n")
        for name, phase_table in phase_files.items():
            (folder / name).write_text(json.dumps(phase_table, indent=2) + "\n")
        (folder / "animations.json").write_text(json.dumps({"animations": animations}, indent=1) + "\n")
        entry = next((e for e in catalog["entries"] if e["id"] == vid), None)
        record = {"id": vid, "display_name": boss["display_name"], "source_game": "Sekiro", "model": dst, "kind": boss["kind"],
                  "origin": "import", "status": boss["status"], "spawnable": boss["spawnable"],
                  "definition": (folder / "boss.json").relative_to(ROOT).as_posix(), "source_chr": chr_id,
                  "identity_review": "reviewed", "evidence": [f"Built by build_sekiro_enemy.py ({work.name})"], "notes": boss["notes"]}
        if entry:
            entry.update(record)
        else:
            catalog["entries"].append(record)
    catalog_path.write_text(json.dumps(catalog, indent=2) + "\n")
    report["backup"] = str(backup) if backup.exists() else None


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", help="source character id from data/sekiro_roster.json (e.g. c1010)")
    p.add_argument("--install", action="store_true")
    p.add_argument("--skip-tool-build", action="store_true")
    a = p.parse_args()
    build(a.model, a.install, a.skip_tool_build)
