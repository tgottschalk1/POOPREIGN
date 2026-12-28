"""Compile workbook encounters into native MSB parts and EMEVD ownership.

Offline asset generation only. Never launches a game or runs a test. Source
assets stay in ignored extracted/. --install refuses a running Nightreign or
changes to unowned mod files. --uninstall restores the previous combined
regulation, overrides and runtime metadata. Uninstall before reshuffling with
a different seed; selection is baked before native map creation.
"""
import argparse
import base64
import collections
import copy
import hashlib
import json
import re
import math
import os
from pathlib import Path
import random
import shutil
import struct
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from eldenring.archive import Archive
import build_encounters
from placement_roles import hostile_placement,event_entity_ids,TEAM_NAMES,COMBAT_TEAMS,TEAM_SOURCE
import universal_pools
import difficulty
import nightlord_designs
import nightlord_graph
import nightlord_native
import authored_encounters
import rune_rewards
from combat_policy import ENEMY_TEAM

SOURCE = ROOT / "extracted/nightreign/native_encounters"
INVENTORY = SOURCE / "inventory"
RESEARCH = ROOT / "extracted/research/encounters"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
MANIFEST = ROOT / "data/poopreign/native_manifest.json"
OWNED = ROOT / "extracted/poopreign/native_owned.json"
GAME = Path(os.environ.get("NR_GAME_DIR", "C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game"))
TYPES = {0: "B", 1: "H", 2: "I", 3: "b", 4: "h", 5: "i", 6: "f", 8: "I"}
READY_EFFECT = 99991000
SPAWN_EFFECT = 99991001
TUNG_HIT_EFFECT = 99991002
WORLD_ENGAGED_EFFECT = 99991003
HIDE_EFFECT = 99991004   # the codex menu switched this enemy's game off: the DLL applies it, the placement's own event hides the enemy
# These common functions own the original boss's HUD/music. Their other
# operands can be flags, names or regions, even when a number is also an actor ID.
DAY_BOSS_COMBAT_TARGETS = {90015000: 1, 90015007: 1, 90015008: 3, 90015030: 1, 90015031: 1}


def replaces_day_boss_call(function, args, contract, targets):
    if function == 90015002:
        return args == contract
    index = DAY_BOSS_COMBAT_TARGETS.get(function)
    return index is not None and len(args) > index and args[index] in targets


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n", encoding="utf8")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def closed():
    p = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=True)
    if '"nightreign.exe"' in p.stdout.lower():
        raise RuntimeError("Nightreign is running. Native package generation/install deferred; no process was touched.")


class Bytecode:
    def __init__(self):
        path = RESEARCH / "nr-common.emedf.json"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(urllib.request.urlopen("https://raw.githubusercontent.com/AinTunez/DarkScript3/master/DarkScript3/Resources/nr-common.emedf.json").read())
        self.defs = {(c["index"], i["index"]): i for c in read(path)["main_classes"] for i in c["instrs"]}

    def ins(self, bank, id_, *values):
        fields = self.defs[bank, id_]["args"]
        if len(values) != len(fields):
            raise ValueError((bank, id_, len(values), len(fields)))
        data = bytearray()
        for arg, v in zip(fields, values):
            f = TYPES[arg["type"]]
            size = struct.calcsize(f)
            data += bytes((-len(data)) % size)
            data += struct.pack("<" + f, v)
        data += bytes((-len(data)) % 4)
        return {"bank": bank, "id": id_, "args": base64.b64encode(data).decode()}

    def call(self, event):
        return {"bank": 2000, "id": 0, "args": base64.b64encode(struct.pack("<III", 0, event, 0)).decode()}


def calls(script):
    constructor = next((e for e in script.get("Events", []) if e["ID"] == 0), {})
    for index, i in enumerate(constructor.get("Instructions", [])):
        if i["Bank"] == 2000 and i["ID"] in (0, 6):
            data = base64.b64decode(i["ArgData"])
            if len(data) >= 12 and len(data) % 4 == 0:
                words = struct.unpack("<" + "I" * (len(data) // 4), data)
                yield index, words[1], list(words[2:])


def member_ids(part):
    return {x for x in [part["EntityData"]["EntityID"], *part["EntityData"]["EntityGroupIDs"]] if x}


def dist(a, b):
    return math.hypot(a["Position"]["X"] - b["Position"]["X"], a["Position"]["Z"] - b["Position"]["Z"])


def map_prefix(name, data):
    ids = list(map(int,name[1:].split("_")))
    if ids[0] == 60:
        if ids[1] >= 40:
            return 1000000000 + ids[1]*1000000 + ids[2]*10000
        # Shifting-Earth pieces can have logical filenames whose actors retain
        # another tile's native namespace. Derive it from the source identities.
        prefixes = {p["EntityData"]["EntityID"]//10000*10000 for p in data["Enemies"]
                    if 1000000000 <= p["EntityData"]["EntityID"] < 2000000000}
        return next(iter(prefixes)) if len(prefixes) == 1 else None
    return ids[0]*1000000 + ids[1]*10000 if 30 <= ids[0] <= 59 else None


# Native Nightlord models as single native-AI actors: manual Boss Lab tests and the owner's AUTHORED custom designs
# (owner 2026-11-06: arena scripting not carried, attacks happen in the open; never random / universal placement).
LAB_NIGHTLORDS = {f"native.{m}.boss" for m in ("c7500","c7510","c7511","c7520","c7521","c7530","c7540",
                                               "c7560","c7561","c7600","c4900","c4901","c7580",
                                               "c7610","c7620")}  # c7610 Straghess, c7620 Harmonia (DLC)

class Compiler:
    def __init__(self, seed, forced=None, mode="workbook", availability=None, forced_nightlord=None,
                 world_only=False, preserved_plan=None, daytime_lots=None):
        self.seed = seed
        if mode not in ("workbook", "universal"):
            raise ValueError("Unknown randomizer mode: " + mode)
        self.mode = mode
        self.preserved_plan = preserved_plan or {}
        self.world_spawns = None
        self.daytime_lots = daytime_lots
        self.spawn_testing = None
        self.retained_native = {}
        self.preserved_maps = {}
        if world_only:
            if mode != "universal" or forced_nightlord or any((forced or {}).values()):
                raise ValueError("Daytime themes require universal mode and cannot change deferred Night fights")
            import world_spawns
            self.world_spawns = world_spawns.WorldSpawns.load()
            deferred = {e["map"] for e in self.preserved_plan.get("encounters", [])
                        if e["category"] in ("night_boss", "night_wave")}
            if self.preserved_plan.get("custom_nightlord"):
                deferred.add(self.preserved_plan["custom_nightlord"]["map"])
            self.preserved_maps = {m["map"]: m for m in self.preserved_plan.get("maps", []) if m["map"] in deferred}
        import rare_enemies
        self.rare_enemy_policy = rare_enemies.RareEnemyPolicy.load() if mode == "universal" else None
        self.config = read(ROOT / "data/poopreign/config.json")
        self.custom_final = not world_only and bool(forced_nightlord or self.config.get("nightlord", {}).get("custom_pool", {}).get("enabled"))
        self.forced_nightlord = forced_nightlord
        if reason := nightlord_designs.activation_error(self.config, compiling=True):
            raise ValueError(reason)
        self.spawn_policy = difficulty.SpawnPolicy() if mode == "universal" else None
        self.bc = Bytecode()
        self.cfg = self.config.get("native_replacement", {})
        self.npcs = {r["id"]: r["fields"] for r in read(ROOT / "extracted/nightreign/params/NpcParam.json")["rows"]}
        self.native_thinks = {r["id"]: r["fields"] for r in read(ROOT/"extracted/nightreign/installed_params/NpcThinkParam.json")["rows"]}
        self.installed = availability if availability is not None else read(ROOT / "data/poopreign/installed_rows.json")
        self.npc_rows = set(self.installed["npc"])
        self.think_rows = set(self.installed["think"])
        self.defs = universal_pools.definitions()
        roles = read(ROOT / "data/poopreign/npc_roles.json")
        self.boss_npcs = {int(n) for role in ("field_boss", "night_boss", "nightlord") for n in roles.get(role, {})}
        audit = ROOT / "extracted/poopreign/controller_eligibility.json"
        audit.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run([str(ROOT/"build/RelWithDebInfo/BossControllerTests.exe"), "--export-eligibility", str(ROOT/"bosses"), str(audit)], check=True)
        self.controllers = read(audit)
        self.rune_rewards = rune_rewards.RuneRewards.calibrate(
            self.defs, self.controllers, self.npcs, read(difficulty.RATINGS)["entries"],
            self.parts_for, read(rune_rewards.POLICY))
        if mode == "universal":
            missing_native = [id_ for id_, d in self.defs.items() if d.get("native_assets") and id_ not in self.controllers]
            if missing_native:
                raise RuntimeError("Runtime registry did not load generated native roster; rebuild the DLL/registry validator: " + missing_native[0])
        self.excluded = []
        self.entries = []
        candidates = read(ROOT / "data/poopreign/pools/encounters.json")["entries"]
        if mode == "universal":
            candidates, self.excluded = universal_pools.build_pools(self.defs, self.controllers)
            self.excluded.extend(nightlord_designs.pending_vanilla_bosses(canonical_ids={e.get("canonical_registry") for e in candidates}))
            # Owner-designed Night bosses (workbook "Night Bosses" sheet): off and
            # empty by default; see docs/UNIVERSAL_RANDOMIZER.md before enabling.
            custom, skipped = universal_pools.custom_night_bosses(self.config,
                read(ROOT / "data/poopreign/pools/encounters.json")["entries"])
            candidates += custom
            self.excluded += skipped
            candidates, unrated = difficulty.annotate(candidates, self.defs, self.spawn_policy.ratings)
            self.excluded += unrated
            available=[]
            for e in candidates:
                why=self.eligibility(e)
                if why:
                    self.excluded.append(dict(encounter=e["id"],reason=why))
                else:
                    available.append(e)
            candidates=available
            # Tung's hit replacement is a reserved native phase, so rewards and
            # multiplayer-visible actor identity remain owned by native events.
            bosses = [e for e in candidates if "boss" in e["pools"] and "canonical_registry" in e and not self.defs[e["canonical_registry"]].get("controller",{}).get("type") == "tung"]
            for id_, d in self.defs.items():
                if d.get("controller",{}).get("type") == "tung" and d.get("tung_replace_on_hit", True) and bosses:
                    # A globally rare enemy must not secretly turn into a
                    # rating-10 finale boss. Reserve a complete compatible fight
                    # within TUNG's rating, including its phases and companions.
                    tung_entry = next((e for e in candidates if e.get("canonical_registry") == id_), None)
                    if not tung_entry:
                        continue
                    replacements = [e for e in bosses if 6 <= e["difficulty"] <= tung_entry["difficulty"]]
                    if not replacements:
                        raise ValueError("TUNG needs a rated 6..7 successor; no unrestricted fallback")
                    chosen = self.rng("tung-hit-successor").choice(replacements)["canonical_registry"]
                    d["successor"] = dict(id=chosen, at_hp_ratio=.999999, on_damage=True, skip_death=True, delay_s=0)
                    chosen_entry = next(e for e in bosses if e["canonical_registry"] == chosen)
                    for e in candidates:
                        if e.get("canonical_registry") == id_:
                            e["members"] = sorted({id_, *chosen_entry["members"]})
            candidates, unrated = difficulty.annotate(candidates, self.defs, self.spawn_policy.ratings)
            self.excluded += unrated
            # Keep the owner's placement/rating intact after generic rating
            # annotation. Historical transferred rows remain reserved.
            candidates += authored_encounters.entries(self.defs)
            if self.world_spawns:
                candidates = self.world_spawns.apply_roles(candidates, self.defs)
        for e in candidates:
            why = self.eligibility(e)
            if why:
                self.excluded.append({"encounter": e["id"], "reason": why})
            else:
                self.entries.append(e)
        self.rows, self.names, self.maps, self.encounters, self.fallbacks = [], {}, [], [], []
        if self.world_spawns:
            self.names = copy.deepcopy(self.preserved_plan.get("names", {}))
        self._name_offset = max((int(k)-990000000+1 for k in self.names), default=0)
        effects = {r["id"] for r in read(ROOT/"extracted/nightreign/params/SpEffectParam.json")["rows"]}
        if READY_EFFECT in effects:
            raise ValueError("Native activation marker conflicts with an installed effect")
        # Row zero disables every vow/target filter and is not a usable applied
        # effect. 5255 is the native neutral, persistent self-target template
        # observed on live actors; preserve its neutral multipliers/filters.
        self.rows.append(dict(param="SpEffectParam", id=READY_EFFECT, copy_from=5255,
                              name="POOPREIGN actor activation receipt", set={"effectEndurance": -1.0,"soulRate":1.,
                              "effectTargetSelf":1,"effectTargetAI":1,"effectTargetLive":1,"effectTargetGhost":1,"dontDeleteOnDead":1}))
        if SPAWN_EFFECT in effects:raise ValueError("Native spawn receipt conflicts with an installed effect")
        self.rows.append(dict(param="SpEffectParam",id=SPAWN_EFFECT,copy_from=5255,name="POOPREIGN native generator creation receipt",
                              set={"effectEndurance":-1.,"soulRate":1.,"effectTargetSelf":1,"effectTargetAI":1,
                                   "effectTargetLive":1,"effectTargetGhost":1,"dontDeleteOnDead":1}))
        if TUNG_HIT_EFFECT in effects:
            raise ValueError("Tung hit receipt conflicts with an installed effect")
        self.rows.append(dict(param="SpEffectParam",id=TUNG_HIT_EFFECT,copy_from=5255,name="POOPREIGN Tung hit receipt",
            set={"effectEndurance":-1.,"soulRate":1.,"effectTargetSelf":1,"effectTargetAI":1,
                 "effectTargetLive":1,"effectTargetGhost":1,"dontDeleteOnDead":1}))
        if WORLD_ENGAGED_EFFECT in effects:
            raise ValueError("World engagement receipt conflicts with an installed effect")
        self.rows.append(dict(param="SpEffectParam",id=WORLD_ENGAGED_EFFECT,copy_from=5255,
                              name="POOPREIGN local world engagement receipt",
                              set={"effectEndurance":-1.,"soulRate":1.,"effectTargetSelf":1,"effectTargetAI":1,
                                   "effectTargetLive":1,"effectTargetGhost":1}))
        if HIDE_EFFECT in effects:
            raise ValueError("Hide receipt conflicts with an installed effect")
        self.rows.append(dict(param="SpEffectParam",id=HIDE_EFFECT,copy_from=5255,name="POOPREIGN switched off in the codex",
                              set={"effectEndurance":-1.,"soulRate":1.,"effectTargetSelf":1,"effectTargetAI":1,
                                   "effectTargetLive":1,"effectTargetGhost":1}))
        self.serial = max((r["id"]-960000000+1 for r in self.preserved_plan.get("rows", [])
                           if r["param"] == "NpcParam" and 960000000 <= r["id"] < 980000000), default=0)
        self.name_ids = {}
        self.recent = collections.deque(maxlen=24)
        self.actor_entries = self.entries if mode == "universal" else self.make_actor_entries()
        if self.world_spawns and self.world_spawns.policy.get("spawn_testing", {}).get("enabled"):
            from spawn_testing import SpawnTesting
            self.spawn_testing = SpawnTesting(self, self.world_spawns.policy["spawn_testing"])
        self.rare_enemy_entries = [e for e in self.actor_entries if self.rare_enemy_policy and self.rare_enemy_policy.is_rare(e)]
        if mode == "universal":
            self.actor_exclusions = list(self.excluded)
        self.helper_npcs = {}
        for id_,d in sorted(self.defs.items()):
            source=d.get("spawn",{}).get("npc_param")
            if source not in self.npc_rows or not self.controllers.get(id_,{}).get("controller_loaded"):
                continue
            previous_helpers = self.preserved_plan.get("helper_npcs", {})
            npc=previous_helpers.get(id_, max(previous_helpers.values(), default=979999999)+1+len(self.helper_npcs))
            if npc in self.npc_rows:raise ValueError("Controller summon NPC collision")
            self.helper_npcs[id_]=npc
            self.rows.append(dict(param="NpcParam",id=npc,copy_from=source,name="POOPREIGN no-reward controller helper "+id_,
                                  set={"getSoul":0,"isSoulGetByBoss":0,**{k:-1 for k in ("itemLotId_enemy","itemLotId_map","rewardItemLot_1","rewardItemLot_2","sleepCollectorItemLotId_enemy","sleepCollectorItemLotId_map","chaosMatchingItemLotId")}}))
        self.night = {}
        for day in (1, 2):
            if self.world_spawns:
                continue
            force = (forced or {}).get(day) or self.config.get("selection", {}).get(f"forced_night{day}", "")
            pool = [e for e in self.entries if f"night{day}" in e["pools"]]
            if self.spawn_policy:
                band = self.spawn_policy.band(f"night{day}")
                pool = [e for e in pool if band["min"] <= e["difficulty"] <= band["max"]]
            if force:
                e = next((e for e in pool if e["id"] == force), None)
                if e is None and mode == "universal":
                    legacy = next((old for old in read(ROOT/"data/poopreign/pools/encounters.json")["entries"] if old["id"] == force), None)
                    if legacy:
                        actors = [a["id"] for s in legacy["spawn"]["stages"] for a in s["actors"]]
                        e = next((x for x in pool if x.get("canonical_registry") in actors), None)
                if not e:
                    raise ValueError(f"Forced Night {day} {force} is unavailable or outside its rating band; no substitution permitted")
                self.night[day] = e
            else:
                self.night[day] = self.select(pool, 5 + 2 * (day - 1), f"night{day}", location=f"night{day}")[0]
                if not self.night[day]:
                    raise ValueError(f"No eligible Night {day} encounters")
        self.final_design = None
        self.final_pending = []
        self.final_adapter = None
        if self.custom_final:
            self.choose_final_design()

    def choose_final_design(self):
        designs = read(nightlord_designs.DESIGNS).get("entries", [])
        ready = []
        ratings = read(difficulty.RATINGS)["entries"]
        for design in designs:
            if design.get("placement", "custom_nightlord") != "custom_nightlord":
                self.final_pending.append(dict(encounter=design["id"], reason="owner assigned to " + design["placement"]))
                continue
            try:
                weight = design.get("weight", 1)
                if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight <= 0:
                    raise ValueError("invalid final-fight weight")
                if not design["id"].startswith(nightlord_designs.PREFIX) or not 1 <= design["difficulty"] <= 10:
                    raise ValueError("invalid custom Nightlord identity/rating")
                choreography = nightlord_graph.prepare(design, self.actor_entries, lambda pool, key: self.rng(key).choice(pool),
                    self.config.get("nightlord", {}).get("custom_pool", {}).get("max_active_actors", 128))
                for segment in choreography["segments"]:
                    e = dict(id=design["id"], enabled=True, status="IMPLEMENTED", difficulty=design["difficulty"],
                             spawn=dict(stages=[dict(actors=segment["actors"])]))
                    if why := self.eligibility(e, final=True):
                        raise ValueError(why)
                    for m in self.parts_for(e):
                        difficulty.profile(self.defs[m["registry"]], ratings)
                ready.append(design)
            except (ValueError, KeyError) as error:
                self.final_pending.append(dict(encounter=design.get("id"), reason=str(error)))
        if self.forced_nightlord:
            self.final_design = next((d for d in ready if d["id"] == self.forced_nightlord), None)
            if not self.final_design:
                reason = next((p["reason"] for p in self.final_pending if p["encounter"] == self.forced_nightlord), "unknown approved design")
                raise ValueError("Forced custom Nightlord unavailable: " + self.forced_nightlord + ": " + reason + "; no substitution")
        elif ready:
            self.final_design = self.rng("custom_nightlord").choices(sorted(ready, key=lambda d: d["id"]),
                weights=[d.get("weight", 1) for d in sorted(ready, key=lambda d: d["id"])], k=1)[0]
        else:
            raise ValueError("No complete eligible approved custom Nightlords; missing actors/counts must be resolved. No vanilla fallback.")

    @staticmethod
    def stage_sequence_error(stages):
        prior=set()
        main_seen=False
        for index,stage in enumerate(stages):
            actors=stage.get("actors",[])
            if not actors:return "empty encounter stage"
            trigger=stage.get("trigger","start")
            if trigger not in ("start","previous_cleared","health_below","delay"):
                return "unsupported stage trigger"
            if trigger=="previous_cleared" and index==0:
                return "first stage cannot wait for a previous stage"
            if trigger=="health_below":
                parent=stage.get("of") or (stages[index-1]["actors"][0]["id"] if index else None)
                fraction=stage.get("fraction",.5)
                if parent not in prior or not isinstance(fraction,(int,float)) or not math.isfinite(fraction) or not 0<fraction<=1:
                    return "health trigger requires an earlier actor and a valid fraction"
            if trigger=="delay":
                delay=stage.get("delay_s",stage.get("delay",0))
                if not isinstance(delay,(int,float)) or not math.isfinite(delay) or delay<0:
                    return "invalid stage delay"
            if stage.get("phase","main")=="pre_boss":
                if main_seen:return "pre-boss stage follows the main boss"
                if any(not a.get("required",True) for a in actors):
                    return "pre-boss members must be required for progression"
            else:main_seen=True
            for actor in actors:
                offset=actor.get("offset",[0,0])
                if not isinstance(offset,(list,tuple)) or len(offset)!=2 or any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in offset):
                    return "invalid encounter member offset"
            prior.update(a.get("id") for a in actors)
        if not main_seen:return "encounter has no main stage"
        return ""

    def common_events(self):
        if not hasattr(self,"_common_events"):
            self._common_events = {e["ID"]:e for e in read(INVENTORY/"common_func.emevd.json")["Events"]}
        return self._common_events

    def eligibility(self, e, final=False, lab_only=False, experimental=False):
        if lab_only and not final:
            raise ValueError("Experimental eligibility is restricted to manual Nightlord lab tests")
        if not e.get("enabled") or e.get("status") != "IMPLEMENTED":
            return e.get("status", "disabled")
        if not math.isfinite(e.get("difficulty", float("nan"))) or e["difficulty"] < 0:
            return "invalid workbook difficulty"
        if "requires_2d_arena" in e.get("flags", []) or e.get("meta"):
            return "special arena/meta encounter has no native map adapter"
        ss = e["spawn"].get("stages", [])
        if not ss or any(s.get("branches") or s.get("repeat", 1) != 1 or s.get("roster") or s.get("intermission") for s in ss):
            return "branch/repeat/roster event adapter unavailable"
        why=self.stage_sequence_error(ss)
        if why:return why
        chain = set()
        verified = set()
        def check(id_, dependency=False):
            if id_ in chain:
                return "cyclic source phase/companion chain"
            d = self.defs.get(id_)
            statuses = build_encounters.USABLE | ({"PARTIAL"} if lab_only else set()) | (
                {"PARTIAL", "SHELVED"} if experimental and d and d.get("origin") == "import" else set())
            if not d or (not dependency and not d.get("spawnable")) or str(d.get("status", "")).upper() not in statuses:
                return f"{id_}: unavailable registry/controller status"
            nightlord_ok = (lab_only or e.get("authored_custom")) and (id_ in LAB_NIGHTLORDS or d.get("nightlord_encounter"))
            if not dependency and d.get("universal_exclude_reason") and not nightlord_ok:
                return f"{id_}: " + d["universal_exclude_reason"]
            if e.get("authored_custom"):
                try:
                    difficulty.profile(d, self.spawn_policy.ratings)
                except ValueError as error:
                    return str(error)
            if not self.controllers.get(id_, {}).get("controller_loaded"):
                return f"{id_}: runtime registry rejected combat controller"
            if not dependency and not self.controllers.get(id_,{}).get("independent_combat") and not nightlord_ok:
                return f"{id_}: support/summon object is not an independent combat encounter"
            s = d.get("spawn", {})
            if s.get("npc_param") not in self.npc_rows or s.get("think_param") not in self.think_rows:
                return f"{id_}: missing installed NPC/think rows"
            if d.get("native_ai"):
                pass  # original engine AI (ER Lua/HKS/TAE): no DLL controller or animation table by design
            elif not d.get("controller") or not (d["folder"] / d["controller"]["config"]).exists() or not (d["folder"] / "animations.json").exists():
                return f"{id_}: source controller/animations missing"
            model = s.get("model", "")
            if d.get("native_assets"):
                # A private import can shadow a native model through me3. Its
                # existence is not proof the native character is available.
                if not hasattr(self, "_import_model_owners"):
                    self._import_model_owners = universal_pools.native_override_owners(self.defs, ROOT)
                if model in self._import_model_owners:
                    return f"{id_}: native model {model} is shadowed by import " + ", ".join(self._import_model_owners[model])
            if not d.get("native_assets") and any(not (d.get("chr_folder", ROOT / "mod/chr") / (model + suffix)).is_file() for suffix in (".chrbnd.dcx", ".anibnd.dcx", ".behbnd.dcx", "_h.texbnd.dcx")):
                return f"{id_}: installed character bundles missing"
            if id_ in verified:
                return ""
            # Flight/orbital arenas require clearance metadata that ordinary
            # native ground slots do not supply; never force them into interiors.
            chain.add(id_)
            for child in {d.get("successor", {}).get("id"), *[a["id"] for a in d.get("companions", [])]}:
                if child:
                    why = check(child, True)
                    if why:
                        return why
            # Runtime summons may summon their own type (Crystal Sage's clone)
            # or an ancestor. Validate their assets/controllers once, while
            # keeping declared phase/companion cycles an error.
            runtime_children = set(self.controllers.get(id_, {}).get("dependencies", [])) | set(
                self.controllers.get(id_, {}).get("reinforcements", []))
            for child in runtime_children - chain:
                if why := check(child, True):
                    return why
            chain.remove(id_)
            verified.add(id_)
            return ""
        for st in ss:
            if st.get("trigger", "start") not in ("start", "previous_cleared", "health_below", "delay"):
                return "unsupported stage trigger"
            for a in st.get("actors", []):
                if not isinstance(a.get("count"), int) or a["count"] <= 0:
                    return "invalid member quantity"
                why = check(a.get("id", ""))
                if why:
                    return why
        budget = self.config.get("nightlord", {}).get("custom_pool", {}).get("max_active_actors", 256) if final else self.config.get("performance", {}).get("max_dll_actors", 24)
        if e.get("authored_custom"):
            budget = e.get("active_actor_budget", budget)
        if sum(a["count"] for s in ss for a in s["actors"]) > budget:
            return "complete authored group exceeds configured active-actor budget"
        return ""

    def make_actor_entries(self):
        """Full implemented registry pool. Workbook ratings win; inferred
        ratings are labelled, never represented as authored compositions."""
        ratings = collections.defaultdict(list)
        for e in self.entries:
            actors = [a for s in e["spawn"]["stages"] for a in s["actors"]]
            total = sum(a["count"] for a in actors)
            for a in actors:
                ratings[a["id"]].append((total == 1, max(1., e["difficulty"] - .7*math.log2(total))))
        result = []
        self.actor_exclusions = []
        for id_, d in sorted(self.defs.items()):
            if d.get("origin") != "import" or not d.get("spawnable"):
                continue
            rr = ratings.get(id_, [])
            exact = [v for single, v in rr if single]
            # An unrated actor gets a transparent estimate from its imported
            # HP, NOT an invented workbook row. Calibration is separately auditable.
            source = read(ROOT/"extracted/nightreign/installed_params/NpcParam.json")["rows"] if not hasattr(self,"source_npcs") else None
            if source is not None:
                self.source_npcs = {r["id"]:r["fields"] for r in source}
            hp = self.source_npcs.get(d.get("spawn",{}).get("npc_param"),{}).get("hp",500)
            rating = min(exact) if exact else min(v for _,v in rr) if rr else max(1., min(10., 1+math.log2(max(1,hp)/350+1)))
            e = dict(id="actor."+id_, name=d.get("display_name",id_), difficulty=rating,
                     rating_basis="workbook singleton" if exact else "inferred from workbook group" if rr else "inferred from installed HP",
                     pools=["poi","roaming","field_boss"], enabled=True, status="IMPLEMENTED", weight=100,
                     spawn=dict(stages=[dict(phase="main",trigger="start",actors=[dict(id=id_,count=1,required=True)])]))
            if d.get("kind") in ("boss","miniboss"):
                e["health_bar"]=d.get("health_bar_name") or e["name"]
            why = self.eligibility(e)
            if why:
                self.actor_exclusions.append(dict(registry=id_,reason=why))
            else:
                result.append(e)
        return result

    def rng(self, key):
        return random.Random(int.from_bytes(hashlib.sha256(f"{self.seed}:{key}".encode()).digest()[:8], "little"))

    def select(self, entries, target, key, location=None):
        rare_policy = getattr(self, "rare_enemy_policy", None)
        if rare_policy:
            entries = rare_policy.ordinary(entries)
        if getattr(self, "mode", "workbook") == "universal":
            if not entries:
                return None, 0
            if getattr(self, "spawn_policy", None):
                if location is None:
                    raise ValueError("Rated universal selection needs a location: " + key)
                return self.spawn_policy.draw(entries, location, self.rng(key))
            # Legacy callers without a policy retain the old uniform contract.
            return self.rng(key).choice(sorted(entries, key=lambda e: e["id"])), 1
        spread = max(.1, self.cfg.get("difficulty_spread", 1.8))
        strength = max(0, self.cfg.get("difficulty_strength", 1.0))
        floor = max(.000001, self.cfg.get("minimum_weight", .002))
        ceiling = max(floor, self.cfg.get("maximum_weight", 1.0))
        recent = getattr(self,"recent", ())
        def weight(e):
            ids = {a["id"] for s in e["spawn"]["stages"] for a in s["actors"]}
            repeats = sum(bool(ids & previous) for previous in recent)
            diversity = 1/(1+repeats)**1.5
            return max(0,e.get("weight",100))*min(ceiling,max(floor,math.exp(-strength*abs(e["difficulty"]-target)/spread)))*diversity
        weights = [weight(e) for e in entries]
        total = sum(weights)
        if not total:
            return None, 0
        roll = self.rng(key).random() * total
        for e, w in zip(entries, weights):
            roll -= w
            if roll < 0:
                if hasattr(self,"recent"):
                    self.recent.append({a["id"] for s in e["spawn"]["stages"] for a in s["actors"]})
                return e, w
        return entries[-1], weights[-1]

    def select_at(self, entries, parts, target, key, map_name, boss=False, wave=0, inplace=False):
        policy = getattr(self, "spawn_policy", None)
        location = policy.location(map_name, parts, boss=boss, wave=wave) if policy else None
        rare_policy = getattr(self, "rare_enemy_policy", None)
        if rare_policy and not boss:
            # All game/area themes and difficulty bands share this separate
            # roll. Keep collision/arena/source-contract checks and boss slots.
            candidates = [e for e in getattr(self, "rare_enemy_entries", [])
                          if self.compatible(e, parts, False, "night_boss" if wave else "camp", int(map_name[1:3]))
                          and (not inplace or self.single_script_safe(e, int(map_name[1:3])))]
            rare, chance = rare_policy.draw(candidates, self.rng("rare-enemy:" + key))
            if rare:
                return rare, chance
        if getattr(self, "world_spawns", None) and not wave:
            return self.world_spawns.draw(self, entries, parts, key, map_name, boss=boss, inplace=inplace)
        return self.select(entries, target, key, location=location)

    def rating(self, parts, boss=False):
        # Calibrate source health/reward statistics to the workbook's actual
        # rating interval. Keep the formula configurable; this is an estimate,
        # not a claim that vanilla enemies possess workbook difficulty rows.
        hp = [max(1, self.npcs.get(p["NpcParamId"], {}).get("hp", 1)) for p in parts]
        soul = sum(max(0, self.npcs.get(p["NpcParamId"], {}).get("getSoul", 0)) for p in parts)
        raw = 1 + math.log2(max(hp, default=1) / self.cfg.get("baseline_hp", 150) + 1)
        raw += self.cfg.get("count_influence", .35) * math.log2(max(1, len(parts)))
        raw += self.cfg.get("reward_influence", .15) * math.log2(soul / 100 + 1)
        if boss:
            raw += self.cfg.get("boss_importance", 1.0)
        return max(1.0, min(max(e["difficulty"] for e in self.entries), raw))

    def text(self, name, identity=None):
        key=("hud",identity) if identity is not None else name
        if key not in self.name_ids:
            id_ = 990000000 + getattr(self, "_name_offset", 0) + len(self.name_ids)
            self.name_ids[key] = id_
            self.names[str(id_)] = name
        return self.name_ids[key]

    def parts_for(self, e):
        result = []
        def add(id_, required, stage, root, after=None, delay=0, offset=(0, 0)):
            d = self.defs[id_]
            i = len(result)
            result.append(dict(registry=id_, required=required, stage=stage, root=root, after=after, delay=delay, offset=offset))
            for c in d.get("companions", []):
                companion_offset = c.get("offset_m", c.get("offset", [c.get("dx", 0), c.get("dz", 0)]))
                add(c["id"], required and bool(self.defs[c["id"]].get("health_bar_name", "")), stage, root, after, delay,
                    [offset[0] + companion_offset[0], offset[1] + companion_offset[1]])
            if d.get("successor", {}).get("id"):
                suc = d["successor"]
                death = 0 if suc.get("skip_death") or suc.get("at_hp_ratio") else 4
                if not suc.get("skip_death") and not suc.get("at_hp_ratio") and not d.get("native_ai"):
                    ctrl = read(d["folder"] / d["controller"]["config"])
                    death_id = ctrl.get("death", ctrl.get("animations", {}).get("death", -1))
                    for a in read(d["folder"] / "animations.json")["animations"]:
                        if a["id"] == death_id:
                            death = a.get("duration", death)
                j = len(result)
                add(suc["id"], required, stage, root, i, death + suc.get("delay_s", 1))
                # Original ER phase events: HealthRatio trigger, ReferDamageToEntity pool, ForceAnimation.
                result[j].update(at_hp_ratio=suc.get("at_hp_ratio", 0), carry_hp=bool(suc.get("carry_hp")),
                                  phase_animation=suc.get("animation", -1), on_damage=bool(suc.get("on_damage")))
        for n, st in enumerate(e["spawn"]["stages"]):
            for a in st["actors"]:
                for _ in range(a["count"]):
                    start = len(result)
                    add(a["id"], a.get("required", True), n, len(result), offset=a.get("offset", (0, 0)))
                    if "hp_multiplier" in a:
                        multiplier = a["hp_multiplier"]
                        if isinstance(multiplier, bool) or not isinstance(multiplier, (int, float)) or not math.isfinite(multiplier) or not 1 <= multiplier <= 3:
                            raise ValueError("Invalid authored actor HP multiplier")
                        for member in result[start:]:
                            member["hp_multiplier"] = multiplier
        return result

    def compatible(self, e, parts, boss, category, area=None):
        universal = getattr(self, "mode", "workbook") == "universal"
        if universal and ("boss" if boss else "enemy") not in e["pools"]:
            return False
        count = sum(a["count"] for s in e["spawn"]["stages"] for a in s["actors"])
        if (count > len(parts) and not e.get("authored_custom")) or e.get("locations") and category not in e["locations"]:
            return False
        # Unknown clearance is not permission to place a dragon/giant indoors.
        excluded = self.cfg.get("open_arena_only", ["night.moder", "night.ender_dragon", "night.voidling", "field.magma_worm", "field.grandparent", "field.wandering_vagrant"])
        open_actors={"valheim.moder","minecraft.ender_dragon","ror2.voidraidcrab","ror2.magmaworm","ror2.vagrant","ror2.grandparent"}
        open_actors |= {id_ for id_,d in self.defs.items() if d.get("open_arena")}
        if getattr(self, "world_spawns", None):
            open_actors |= set(self.world_spawns.policy.get("open_arena_registry_ids", []))
        actors=set(e.get("members", [])) | {a["id"] for stage in e["spawn"]["stages"] for a in stage["actors"]}
        if (e["id"] in excluded or actors & open_actors) and category != "night_boss" and area!=60:
            return False
        if e["id"].startswith("night.") or e.get("night_only"):
            return False
        return any(p in e["pools"] for p in (["poi", "poi_boss", "field_boss"] if boss else ["poi", "roaming"]))

    def is_boss_part(self, part):
        # Destination role comes from the authored encounter/placement contract.
        # An ordinary roaming elite (e.g. a Troll with 7740) is still a mob slot;
        # its strength must not promote that spawn to a random major boss.
        # Complete POI/Night contracts are handled explicitly before this path.
        if id(part) in getattr(self, "_world_guard_parts", set()):
            return False
        return part["NpcParamId"] in self.boss_npcs or 7500 <= int(part["ModelName"][1:]) <= 7999

    def event(self, out, instructions):
        id_ = out.get("event_next", out["prefix"] + 7000 + len(out["events"]))
        while id_ in out["used"]:
            id_ += 1
        if id_ >= out.get("event_limit", out["prefix"] + 10000):
            raise ValueError("Native map event budget exhausted")
        out["used"].add(id_)
        if "event_next" in out:
            out["event_next"] = id_ + 1
        out["events"].append({"id": id_, "instructions": instructions})
        return id_

    def flag(self, out):
        while out["flag_next"] in out["used"]:
            out["flag_next"] += 1
        f = out["flag_next"]
        out["used"].add(f)
        out["flag_next"] += 1
        if f >= out["prefix"] + 10000:
            raise ValueError("Native map flag/entity budget exhausted")
        return f

    def group(self, out):
        # Native entity-group lookup uses the map's 5xxx namespace. An 8xxx
        # flag/entity number is not a valid aggregate character handle.
        for entity in range(out["prefix"]+5000,out["prefix"]+6000):
            if entity not in out["used"]:
                out["used"].add(entity)
                return entity
        raise ValueError("Native entity-group budget exhausted")

    def lifecycle_flag(self,out):
        # The engine has no map-local 6xxx flag bank. A write there silently
        # fails; use the same registered 8xxx/9xxx banks as other state.
        return self.flag(out)

    def bind_common_tail(self, event, start, values):
        """Bind source event parameters without replacing the source reward logic."""
        source = self.common_events()[event]
        raw = struct.pack("<" + "I" * len(values), *values)
        result = []
        for index, ins in enumerate(source["Instructions"]):
            if index < start:
                continue
            data = bytearray(base64.b64decode(ins["ArgData"]))
            for p in source.get("Parameters", []):
                if p["InstructionIndex"] == index:
                    a, c, n = p["TargetStartByte"], p["SourceStartByte"], p["ByteCount"]
                    if c + n > len(raw):
                        raise ValueError("Source final reward parameter exceeds the adapter contract")
                    data[a:a+n] = raw[c:c+n]
            result.append(dict(bank=ins["Bank"], id=ins["ID"], args=base64.b64encode(data).decode()))
        return result

    def final_boss_bar(self, out, anchors, group, done, name, owned):
        """One local native HUD slot with serialized anchor handoff; never slot 1."""
        b = self.bc.ins
        for index, main in enumerate(anchors):
            entity = main["entity"]
            bar = [b(2000,2,0), b(1003,2,0,1,0,done), b(1003,2,0,1,0,main["dead_flag"]),
                   b(3,0,3,0,0,owned), b(3,0,3,1,0,main["active_flag"]),
                   b(4,7,3,entity,1,0,1.), b(4,14,3,entity,2,0,0,1.), b(4,5,3,entity,READY_EFFECT,1,0,1.),
                   b(4,14,3,20000,2,0,0,1.)]
            bar += [b(3,0,3,0,0,prior["active_flag"]) for prior in anchors[:index]]
            bar += [b(0,0,0,1,3), b(2003,66,0,owned,1), b(2003,11,1,entity,0,name),
                    b(2003,102,1,name,group), b(3,0,-1,1,0,done),
                    b(3,0,-1,0,0,main["active_flag"]), b(4,14,-1,20000,5,0,0,1.),
                    b(0,0,0,1,-1), b(2003,102,0,name,group), b(2003,11,0,entity,0,name),
                    b(2003,66,0,owned,0), b(1003,2,0,1,0,done), b(1001,0,.25), b(1000,4,1)]
            self.event(out, bar)

    def boss_bar(self,out,anchors,group,done,name):
        """One native HUD registration anchored to the first live main member.

        Native HUD can retire a dead anchor even while its group has a live
        successor. Each successor/companion can take ownership after earlier
        members release it; the existing native 5000/5001 allocator is shared.
        """
        b=self.bc.ins
        for index,main in enumerate(anchors):
            entity=main["entity"];owns_zero=self.flag(out)
            world = not main.get("arena_fight")
            show_range = self.cfg.get("daytime_boss_bar_range_m", 16.) if world else 25.
            hurt_range = self.cfg.get("boss_bar_damaged_range_m", 20.)
            hide_range = self.cfg.get("boss_bar_hide_range_m", 24.) if world else 60.
            proximity_target = group if world and len(anchors)>1 else entity
            bar = self.variation_gate(main.get("variation", -1)) if world else []
            bar += [b(2000,2,0),b(1003,2,0,1,0,done),b(1003,2,0,1,0,main["dead_flag"])]
            if not world:
                bar += [b(3,0,3,1,0,main["active_flag"])]
            bar += [b(4,7,3,entity,1,0,1.),
                 b(4,14,3,entity,2,0,0,1.),b(4,5,3,entity,READY_EFFECT,1,0,1.)]
            bar += [b(3,0,3,0,0,prior["active_flag"]) for prior in anchors[:index]]
            bar += [b(0,0,0,1,3),b(3,3,-1,1,20000,proximity_target,float(show_range),1),
                    b(4,2,1,entity,3,1.,0,1.),b(3,3,1,1,20000,proximity_target,float(hurt_range),1),b(0,0,-1,1,1),
                    b(0,0,2,1,-1),b(4,14,2,20000,2,0,0,1.),b(0,0,0,1,2),
                    b(3,0,-2,0,0,5000),b(3,0,-2,0,0,5001),b(0,0,0,1,-2),
                    b(1003,1,4,1,0,5000),b(2003,66,0,5000,1),b(2003,66,0,owns_zero,1),
                    b(2003,11,1,entity,0,name),b(1000,103,0),
                    b(2003,66,0,5001,1),b(2003,66,0,owns_zero,0),b(2003,11,1,entity,1,name),b(1014,0),
                    b(2003,102,1,name,group),
                    b(3,0,-3,1,0,done),b(3,3,4,1,20000,proximity_target,float(hide_range),1),
                    b(0,0,-3,0,4),
                    b(4,20,-3,entity,0,0,1.),b(4,14,-3,entity,5,0,0,1.),b(4,14,-3,20000,5,0,0,1.)]
            bar += [b(3,0,-3,1,0,prior["active_flag"]) for prior in anchors[:index]]
            bar += [b(0,0,0,1,-3),b(2003,102,0,name,group),
                    b(1003,1,3,0,0,owns_zero),b(2003,11,0,entity,0,name),b(2003,66,0,5000,0),b(1000,103,1),
                    b(2003,11,0,entity,1,name),b(2003,66,0,5001,0),b(1014,1),
                    b(1003,2,0,1,0,done),b(1001,0,.25),b(1000,4,1)]
            self.event(out,bar)

    def variation_gate(self, variation):
        return [self.bc.ins(1012, 3, 0, 0, variation)] if variation >= 0 else []

    def compile_encounter(self, out, parts, e, key, day, target, weight, completion=0, native_args=None, night=False, inplace=False, start_gate=0, shared_done=0, native_hud=False,
                          wave=False, boss_gate=0, arrival_sfx=0, final=False):
        """wave: one member of a Night's pre-boss wave (an ordinary-enemy slot even where the
        native wave used boss-range models such as Gladius's hounds; no map-variation gate).
        boss_gate: a Night boss waits for this flag (the wave's clear/120 s + 23:59 contract)
        instead of the 23:00 circle clock. arrival_sfx: the native 90065910 arrival effects
        (690050, then this per-arena effect) play on each root member before it appears."""
        if getattr(self,"mode","workbook") == "universal" and not final:
            role = "enemy" if wave else "boss" if night or native_args or any(self.is_boss_part(p) for p in parts) else "enemy"
            if role not in e["pools"]:
                raise ValueError(f"Universal role mismatch at {key}: {role} slot selected {e['id']}")
            if getattr(self, "spawn_policy", None):
                location = self.spawn_policy.location(out["map"], parts, boss=role == "boss", night=day if night else 0, wave=day if wave else 0)
                band = self.spawn_policy.band(location)
                if getattr(self, "world_spawns", None):
                    # Guard themes and accepted POI roles do not use ratings.
                    # Independent field/castle leaders use the reviewed field
                    # pool split by rating, never a separate castle-only roster.
                    site = self.world_spawns.sites.get(self.world_spawns.site_key(self, out["map"], parts))
                    if e.get("spawn_test"):
                        band = dict(min=1, max=10, target=e["difficulty"])
                    elif role == "boss" and (not site or site["castle"] or site["field"]):
                        location, limits = self.world_spawns.field_band(self, out["map"], parts)
                        band = dict(min=limits[0], max=limits[1], target=sum(limits)/2)
                        if e not in self.world_spawns.field_candidates(self, [e], out["map"], parts) and not e.get("authored_custom"):
                            raise ValueError("Unreviewed/out-of-tier field boss: " + e["id"])
                    else:
                        if role == "boss":
                            location = "poi_boss"
                        band = dict(min=1, max=10, target=e["difficulty"])
                if not band["min"] <= e["difficulty"] <= band["max"] and not (e.get("authored_custom") and e.get("owner_any_poi") and location not in ("night1","night2","night1_wave","night2_wave")):
                    raise ValueError(f"Rating outside {location} at {key}: {e['id']} ({e['difficulty']})")
                target = band["target"]
        b = self.bc.ins
        if not (night or wave) and len({p["EntityData"]["Variation"] for p in parts})!=1:
            raise ValueError("An encounter may not mix mutually exclusive native placement variants: "+key)
        eid = self.group(out)
        active = self.flag(out)
        host = active  # the native receipt grants per-actor ownership
        done = shared_done or completion or self.flag(out)
        members = self.parts_for(e)
        # Place root members at distinct authored native positions. Phase actors
        # use their predecessor's position through a native one-shot warp.
        anchors = sorted(parts, key=lambda p: (p["EntityData"]["EntityID"] == 0, p["Name"]))
        root_parts = {}
        cursor = 0
        preserve_daytime = bool(native_args and getattr(self, "world_spawns", None))
        linked_templates = set()
        for n, m in enumerate(members):
            d = self.defs[m["registry"]]
            if m["root"] == n:
                root_parts[n] = anchors[min(cursor, len(anchors) - 1)]
                cursor += 1
            template = root_parts[m["root"]]
            pos = template["Position"]
            entity=self.flag(out)
            native_team=self.npcs.get(template["NpcParamId"],{}).get("teamType",6)
            # Owner policy: all hostile bodies share one faction. Different
            # original enemy factions must not turn a mashup into friendly fire.
            combat_team=ENEMY_TEAM
            m.update(entity=entity, dead_flag=self.flag(out), active_flag=entity, controller_flag=host,
                     team=combat_team,original_team=native_team,
                     model=d["spawn"]["model"], think=d["spawn"]["think_param"], chara_init=d["spawn"].get("chara_init_param", -1),
                     npc=960000000 + self.serial, part=f"poop_{self.serial:06d}", instance=20000 + self.serial % 100000,
                     template=template["Name"], groups=[eid if m["required"] else 0, 0, 0, 0, 0, 0, 0, 0],
                     variation=-1 if night or wave or final else template["EntityData"]["Variation"], ready_effect=READY_EFFECT,
                     position=[pos["X"] + m["offset"][0], pos["Y"], pos["Z"] + m["offset"][1]])
            source_eye = getattr(self,"native_thinks",{}).get(template.get("NpcThinkParamId",-1),{}).get("eye_dist",12.)
            m.update(acquisition_range_m=min(12.,max(3.,source_eye if source_eye>0 else 12.)), arena_fight=bool(night or final))
            if inplace:
                # Preserve native scripted identities, rather than suppressing
                # POI activation/variation/death contracts or leaving vanilla.
                if m["root"] == n:
                    m["entity"] = template["EntityData"]["EntityID"] or m["entity"]
                original_groups = [v for v in template["EntityData"]["EntityGroupIDs"] if v]
                m["groups"] = original_groups if len(original_groups)==8 else [eid]+original_groups
                m["groups"] += [0] * (8-len(m["groups"]))
                m["preserve_native_links"] = True
            elif preserve_daytime:
                original = template["EntityData"]
                # Keep one representative at each original actor identity.
                # A native completion flag can equal that entity ID, so the
                # controller receipt stays on a separately allocated flag.
                if m["root"] == n and template["Name"] not in linked_templates:
                    linked_templates.add(template["Name"])
                    m["entity"] = original["EntityID"] or entity
                original_groups = list(dict.fromkeys(original["EntityGroupIDs"]))
                if native_args[3] in original_groups:
                    original_groups.remove(native_args[3])
                    original_groups.insert(0, native_args[3])
                m["groups"][2:] = ([g for g in original_groups if g and g != eid] + [0] * 6)[:6]
            self.serial += 1
            if m["npc"] in self.npc_rows:
                raise ValueError(f"Native NPC identity row collides with installed content: {m['npc']}")
            self.rows.append({"param": "NpcParam", "id": m["npc"], "copy_from": d["spawn"]["npc_param"],
                              "name": "POOPREIGN native " + m["registry"], "set": {"nameId": self.text(d.get("display_name", m["registry"])), "getSoul": 0,
                              "teamType":combat_team,
                              **{k:-1 for k in ("itemLotId_enemy","itemLotId_map","rewardItemLot_1","rewardItemLot_2","sleepCollectorItemLotId_enemy","sleepCollectorItemLotId_map","chaosMatchingItemLotId")}}})
            if m.get("hp_multiplier", 1) != 1:
                if not e.get("poi_leader_recipe"):
                    raise ValueError("Actor HP overrides are restricted to authored POI leader variants")
                if not hasattr(self, "_poi_source_hp"):
                    self._poi_source_hp = {r["id"]: r["fields"]["hp"] for r in read(
                        ROOT/"extracted/nightreign/installed_params/NpcParam.json")["rows"]}
                source_hp = self._poi_source_hp[d["spawn"]["npc_param"]]
                hp = max(1, math.floor(source_hp*m["hp_multiplier"]+.5))
                self.rows[-1]["set"]["hp"] = hp
                m.update(source_base_hp=source_hp, authored_base_hp=hp)
            if not inplace:
                m["spawn_effect"]=SPAWN_EFFECT
                m["spawned_flag"]=self.lifecycle_flag(out)
            out["actors"].append(m)
        # Runes belong to the defeated combatant, independent of the replaced
        # slot. Loot remains placement-owned. Phases share one payment; each
        # independent required companion earns its own rating-based payment.
        allocations, reward_details = self.rune_rewards.allocate(members, self.defs)
        reward_budget = sum(allocations)
        for n,m in enumerate(members):
            row = next(r for r in reversed(self.rows) if r["id"]==m["npc"])
            row["set"].update(getSoul=allocations[n], isSoulGetByBoss=0)
        leaves = [m for n,m in enumerate(members) if not any(c["after"]==n for c in members)]
        for n,m in enumerate(leaves):
            row = next(r for r in reversed(self.rows) if r["id"]==m["npc"])
            native = self.npcs.get(anchors[min(n,len(anchors)-1)]["NpcParamId"],{})
            # Never duplicate a placement's loot across imported phases/adds.
            if n < len(anchors) and not final:
                row["set"].update({k:native.get(k,-1) for k in ("itemLotId_enemy","itemLotId_map","rewardItemLot_1","rewardItemLot_2","chaosMatchingItemLotId")})
        required = [m for m in members if m["required"]]
        if not required:
            raise ValueError(f"Encounter {e['id']} has no required completion members")
        if inplace:
            if len(members) != 1:
                raise ValueError("Script-preserving placement requires one complete single-actor controller")
            m = members[0]
            inst = [b(1003,6,0,1)]
            if m["variation"] >= 0:
                inst += [b(1012,3,0,0,m["variation"])]
            inst += [b(4,7,1,m["entity"],1,0,1.), b(4,14,1,m["entity"],2,0,0,1.), b(0,0,0,1,1),
                     b(2004,8,m["entity"],READY_EFFECT),b(2003,69,0,m["active_flag"],1),
                     b(4,7,-1,m["entity"],0,0,1.),b(4,14,-1,m["entity"],5,0,0,1.),b(0,0,0,1,-1),
                     b(2003,69,0,m["active_flag"],0),b(1000,4,1)]
            self.event(out,inst)
            if out["map"].startswith("m60"):   # every player's game hides it for itself, so no host gate
                self.event(out,[b(4,5,0,m["entity"],HIDE_EFFECT,1,0,1.),b(2004,1,m["entity"],0),b(2004,5,m["entity"],0),
                                b(4,7,0,m["entity"],0,0,1.),b(1000,4,1)])
            boss=bool(e.get("health_bar"))
            if boss and not native_hud:self.boss_bar(out,[m],m["entity"],done,self.text(e["health_bar"],key))
            record=dict(slot=key,map=out["map"],day=day,encounter=e["id"],name=e["name"],difficulty=e["difficulty"],target=target,weight=weight,
                        original_composition={str(parts[0]["NpcParamId"]):1},original_difficulty=target,category="native_placement",
                        active_flag=active,controller_flag=host,completion_flag=done,native_completion_flag=0,health_bar_mode="native_boss" if boss else "native_enemy",members=members,
                        reward_budget=reward_budget,reward_allocated=reward_budget,reward_basis="actor_difficulty",
                        rune_rewards=reward_details,preserves_native_contract=True,rating_basis=e.get("rating_basis"))
            if getattr(self, "spawn_policy", None):
                record.update(spawn_location=location, rating_band=[band["min"], band["max"]],
                              rating_confidence=e.get("rating_confidence", []), selection_weight=e.get("weight", 1))
            self.encounters.append(record)
            return record
        # Every event begins by excluding clients; all actual enemies are native
        # MSB actors. Source combat helpers still restrict multiplayer support.
        # Ordinary native placement activation preserves the animation graph.
        # Generator templates exposed valid NPC/effect/backread data without a
        # functioning graph in live tests; never use those as creation proof.
        variation = parts[0]["EntityData"]["Variation"]
        gate = self.variation_gate(variation) if not (night or wave or final) else []
        start = [*gate, b(1003, 6, 0, 1)]
        for m in members:
            start += [b(2004,1,m["entity"],0),
                      b(2004,5,m["entity"],0),b(2004,29,m["entity"],1)]
        start += [b(1003, 2, 0, 1, 0, done)]
        if native_args:
            if native_args[0]:
                start += [b(1003,2,0,0,0,native_args[0])]
            if native_args[1]:
                start += [b(3,0,0,1,0,native_args[1])]
        if night and boss_gate:
            # The pre-boss wave already claimed the Night (7501/7506) at 23:00.
            start += [b(3, 0, 0, 1, 0, boss_gate)]
        elif night:
            # Original map-specific flags identify the chosen Night arena.
            start += [b(3, 0, 1, 1, 0, out["prefix"] + (0 if day == 1 else 1)),
                      # Both arena assignments are known from landing. The
                      # native 90055000 contract additionally gates on Day 1's
                      # completion; a Night 2 map must not wake at Day 1 23:00.
                      b(3, 0, 1, 0 if day == 1 else 1, 0, 7505),
                      b(1, 7, 1, 23, 0, 0, 23, 59, 59), b(3, 2, -1, 1, 20000, out["night_region"], 1),
                      b(1, 7, -1, 23, 59, 0, 23, 59, 59), b(0, 0, 1, 1, -1), b(0, 0, 0, 1, 1),
                      b(2003, 69, 0, 7501 if day == 1 else 7506, 1)]
        elif start_gate:
            start += [b(3,0,0,1,0,start_gate)]
        elif not inplace:
            # Retain existing spawn positions; activation waits for proximity.
            start += [b(3, 3, 0, 1, 20000, members[0]["entity"], self.cfg.get("activation_range_m", 25.0), 1)]
        start += [b(1003, 6, 0, 1), b(2003, 69, 0, active, 1)]
        self.event(out, start)
        # host == active: a second event waiting for this flag and setting it
        # again adds no ownership semantics and wastes native event/flag space.
        stage_done = []
        for s, stage in enumerate(e["spawn"]["stages"]):
            sf = self.flag(out) if s+1<len(e["spawn"]["stages"]) else None
            stage_done.append(sf)
            for n, m in enumerate(members):
                if m["stage"] != s:
                    continue
                inst = [b(1003, 6, 0, 1), b(1003, 2, 0, 1, 0, m["dead_flag"]), b(3, 0, 0, 1, 0, active)]
                if m["after"] is not None:
                    parent = members[m["after"]]
                    if m.get("at_hp_ratio"):
                        # Source HealthRatio(parent) <= value while the parent still lives (same encoding as health_below).
                        # Tung's triggering hit may be lethal. Its creation
                        # receipt survives death; a positive-HP active flag does not.
                        parent_gate = parent["spawned_flag"] if m.get("on_damage") else parent["active_flag"]
                        inst += [b(3, 0, 0, 1, 0, parent_gate)]
                        if m.get("carry_hp"):
                            inst += [b(2004, 33, parent["entity"], m["entity"])]  # source ReferDamageToEntity: one HP pool
                        if m.get("on_damage"):
                            # An actual HP drop observed by Tung's controller,
                            # or a lethal hit after observed creation. Initial
                            # wounded HP/party corrections are not a player hit.
                            inst += [b(4,5,-12,parent["entity"],TUNG_HIT_EFFECT,1,0,1.),
                                     b(4,14,-12,parent["entity"],5,0,0,1.),b(0,0,0,1,-12)]
                        else:
                            inst += [b(4, 2, 0, parent["entity"], 5, float(m["at_hp_ratio"]), 0, 1.0)]
                    else:
                        inst += [b(3, 0, 0, 1, 0, parent["dead_flag"])]
                    if m["delay"] > 0:
                        inst += [b(1001, 0, float(m["delay"]))]
                elif s and stage.get("trigger", "start") == "previous_cleared":
                    inst += [b(3, 0, 0, 1, 0, stage_done[s - 1])]
                elif s and stage.get("phase") == "main" and e["spawn"]["stages"][s - 1].get("phase") == "pre_boss":
                    inst += [b(3, 0, 0, 1, 0, stage_done[s - 1])]
                elif stage.get("trigger") == "delay":
                    inst += [b(1001, 0, float(stage.get("delay_s", stage.get("delay", 0))))]
                elif stage.get("trigger") == "health_below":
                    of = stage.get("of") or e["spawn"]["stages"][s - 1]["actors"][0]["id"]
                    parent = next(p for p in members if p["registry"] == of)
                    inst += [b(4, 2, 0, parent["entity"], 5, float(stage.get("fraction", .5)), 0, 1.0)]
                first_main = stage.get("phase","main") == "main" and not any(
                    s0.get("phase","main") == "main" for s0 in e["spawn"]["stages"][:s])
                if night and arrival_sfx and m["after"] is None and first_main:
                    # Native 90065910 arrival: 690050 at the boss, 2.5 s, the arena's own
                    # arrival effect, 4 s, then the boss appears. Dummy 900 is the native
                    # anchor; a model without it uses its root. Not replayed on a reload
                    # of an already spawned member.
                    root = m["root"] == n
                    fx = ([b(2006,3,2,m["entity"],900,690050)] if root else []) + [b(1001,0,2.5)]
                    fx += ([b(2006,3,2,m["entity"],900,int(arrival_sfx))] if root else []) + [b(1001,0,4.0)]
                    inst += [b(1003,1,len(fx),1,0,m["spawned_flag"])] + fx
                # Match native activation order: enable AI before waiting for
                # its backread status, rather than gating initialization on it.
                inst += [b(2004,35,m["entity"],1),b(2004,29,m["entity"],0),b(2004,5,m["entity"],1),b(2004,1,m["entity"],1),
                         b(4,7,3,m["entity"],1,0,1.),b(4,14,3,m["entity"],2,0,0,1.),b(0,0,0,1,3),
                         b(2004,8,m["entity"],SPAWN_EFFECT)]
                if m["after"] is not None:
                    inst += [b(2004,42,m["entity"],2,parent["entity"],900,parent["entity"]),b(2004,5,parent["entity"],0)]
                    if m.get("at_hp_ratio"):
                        # The living parent is retired like the source DisableCharacter; a runeless forced death lets
                        # its own watcher release the required-death receipt so completion still counts it.
                        inst += [b(2004,1,parent["entity"],0),b(2004,4,parent["entity"],0)]
                inst += [b(2004,35,m["entity"],1),b(2004,29,m["entity"],0),
                         b(2004,5,m["entity"],1),b(2004,1,m["entity"],1),
                         b(2004, 8, m["entity"], READY_EFFECT)]
                if final:
                    inst += [b(2004,30,m["entity"],0), b(2009,4,m["entity"])]
                if m.get("phase_animation", -1) >= 0:
                    inst += [b(2003, 18, m["entity"], int(m["phase_animation"]), 0, 0, 0, 0, 1)]  # source ForceAnimation
                inst += [b(2003,69,0,m["spawned_flag"],1),
                         b(2003, 69, 0, m["active_flag"], 1),
                         # Native blocking conditions are re-evaluated by the
                         # engine. A looping uncompiled predicate can retain a
                         # false condition and miss the member's actual death.
                         b(4,7,2,m["entity"],1,0,1.),
                         b(4,5,2,m["entity"],SPAWN_EFFECT,1,0,1.),b(4,14,2,m["entity"],5,0,0,1.),
                         b(0,0,0,1,2),
                         b(2003,69,0,m["active_flag"],0),
                         b(2003, 69, 0, m["dead_flag"], 1)]
                self.event(out, [*gate, *inst])
                # An open-field ChrIns can disappear AFTER a restore event
                # issued enable commands to the old instance. Keep native
                # activation retrying for released, unfinished members; never
                # require a disabled replacement to report loaded first.
                self.event(out,[*gate,b(1003,6,0,1),b(1003,2,0,1,0,done),
                    b(1003,2,0,1,0,m["dead_flag"]),b(3,0,0,1,0,m["spawned_flag"]),
                    b(2004,35,m["entity"],1),b(2004,29,m["entity"],0),
                    b(2004,5,m["entity"],1),b(2004,1,m["entity"],1),
                    b(1001,0,.5),b(1000,4,1)])
                # Separate streaming watcher: a fresh native instance gets its
                # own effects after backread; it does not replay phase delays
                # or release a required-death receipt on unload.
                self.event(out,[*gate,b(1003,6,0,1),b(1003,2,0,1,0,m["dead_flag"]),
                    b(3,0,0,1,0,m["spawned_flag"]),
                    # Map setup disables reserved parts on every load. A
                    # previously spawned actor must be re-enabled BEFORE its
                    # backread/animation readiness can become true again.
                    b(2004,35,m["entity"],1),b(2004,29,m["entity"],0),
                    b(2004,5,m["entity"],1),b(2004,1,m["entity"],1),
                    b(4,7,1,m["entity"],1,0,1.),
                    b(4,14,1,m["entity"],2,0,0,1.),b(0,0,0,1,1),
                    b(2004,8,m["entity"],SPAWN_EFFECT),b(2004,8,m["entity"],READY_EFFECT),b(2003,69,0,m["active_flag"],1),
                    b(4,7,-1,m["entity"],0,0,1.),b(4,14,-1,m["entity"],5,0,0,1.),b(0,0,0,1,-1),
                    b(2003,69,0,m["active_flag"],0),b(1003,2,0,1,0,m["dead_flag"]),
                    # HP may transiently read zero during streaming teardown.
                    # Only the death controller's receipt can permanently end
                    # this watcher. Preserve death-animation effects while
                    # waiting for that receipt or a real backread unload.
                    b(4,7,-2,m["entity"],0,0,1.),b(3,0,-2,1,0,m["dead_flag"]),b(0,0,0,1,-2),
                    b(1003,2,0,1,0,m["dead_flag"]),
                    b(2004,21,m["entity"],READY_EFFECT),b(1000,4,1)])
            if night and stage.get("phase","main") == "main" and not any(s0.get("phase","main")=="main" for s0 in e["spawn"]["stages"][:s]):
                self.event(out,[b(1003,6,0,1),b(3,0,0,1,0,next(m["active_flag"] for m in members if m["stage"]==s)),
                                b(2003,69,0,7504 if day==1 else 7509,1)])
            if sf is not None:
                finish = [*gate, b(1003, 6, 0, 1), b(3, 0, 0, 1, 0, active)]
                finish += [b(3, 0, 0, 1, 0, m["dead_flag"]) for m in required if m["stage"] == s]
                finish += [b(2003, 69, 0, sf, 1)]
                self.event(out, finish)
        complete = [*gate, b(1003, 6, 0, 1), b(1003, 2, 0, 1, 0, done), b(3, 0, 0, 1, 0, active)]
        complete += [b(3, 0, 0, 1, 0, f) for f in stage_done if f is not None]
        # The final stage has no successor to unlock. Wait for its actual
        # required deaths directly instead of allocating a redundant event.
        complete += [b(3,0,0,1,0,m["dead_flag"]) for m in required if m["stage"]==len(stage_done)-1]
        if native_args:
            # Exact native reward tail, with original event parameter values.
            fn = self.common_events()[90015002]
            reward_args = list(native_args)
            reward_args[3] = members[0]["entity"]  # sound origin must be a retained actor
            raw_args = struct.pack("<" + "I" * len(reward_args), *reward_args)
            for i, native in enumerate(fn["Instructions"]):
                if i < 33:
                    continue
                data = bytearray(base64.b64decode(native["ArgData"]))
                for p in fn["Parameters"]:
                    if p["InstructionIndex"] == i:
                        a, c, n = p["TargetStartByte"], p["SourceStartByte"], p["ByteCount"]
                        data[a:a+n] = raw_args[c:c+n]
                complete.append({"bank": native["Bank"], "id": native["ID"], "args": base64.b64encode(data).decode()})
        else:
            complete += [b(2003, 69, 0, done, 1)]
        if night:
            complete += [b(2003, 69, 0, 7502 if day == 1 else 7507, 1)]
        self.event(out, complete)
        name = self.text(e.get("health_bar") or e["name"],key)
        boss = bool(completion or night or e.get("health_bar"))
        if boss and not native_hud:
            anchors=[m for m in required if e["spawn"]["stages"][m["stage"]].get("phase","main")=="main"]
            tung = self.defs[members[0]["registry"]].get("controller",{}).get("type") == "tung"
            if tung and len(members)>1:
                parent_group, replacement_group = self.group(out), self.group(out)
                for index,m in enumerate(members):m["groups"][1] = parent_group if index==0 else replacement_group
                self.boss_bar(out,[members[0]],parent_group,done,name)
                replacement = self.defs[members[1]["registry"]]
                replacement_name = replacement.get("health_bar_name") or replacement.get("display_name",members[1]["registry"])
                self.boss_bar(out,members[1:],replacement_group,done,self.text(replacement_name,key+"/replacement"))
            else:
                health_group = eid
                if e.get("authored_custom"):
                    # Demoted owner fights retain their encounter gauge. The
                    # cleared approach group must not make the main boss start
                    # with an already depleted bar.
                    health_group = self.group(out)
                    for member in anchors:
                        member["groups"][1] = health_group
                self.boss_bar(out,anchors,health_group,done,name)
        record = {"slot": key, "map": out["map"], "day": day, "encounter": e["id"], "name": e["name"],
                  "difficulty": e["difficulty"], "target": target, "weight": weight,
                  "original_composition": dict(collections.Counter(str(p["NpcParamId"]) for p in parts)),
                  "original_difficulty": self.rating(parts, bool(completion)),
                  "category": "night_boss" if night else "night_wave" if wave else "poi_boss" if completion else "patrol" if any(p.get("PatrolRouteName") for p in parts) else "camp",
                  "active_flag": active, "controller_flag": host, "completion_flag": done, "native_completion_flag": completion,
                  "health_bar_mode": self.cfg.get("health_bar_mode", "shared") if boss else "native_enemy",
                  "members": members}
        record.update(reward_budget=reward_budget, reward_allocated=sum(allocations),
                      reward_basis="actor_difficulty", rune_rewards=reward_details,
                      preserves_native_contract=inplace, rating_basis=e.get("rating_basis","workbook encounter"))
        if getattr(self, "spawn_policy", None) and not final:
            record.update(spawn_location=location, rating_band=[band["min"], band["max"]],
                          rating_confidence=e.get("rating_confidence", []), selection_weight=e.get("weight", 1))
        self.encounters.append(record)
        return record

    def budgeted(self, out, slot, compile_slot):
        """Compile one slot as a transaction: a slot whose encounters overflow the map's native event / flag id window
        keeps its native content (an explicit fallback) instead of failing the whole package. Shelving ER Morgott
        (2026-10-22) let multi-actor phase encounters into his slots and every seed overflowed a map. Per-slot choices
        are keyed by the slot, so rolling one back leaves every other pick unchanged."""
        snapshot = copy.deepcopy(out)
        lengths = (len(self.rows), len(self.encounters))
        serial, recent = self.serial, collections.deque(self.recent, maxlen=self.recent.maxlen)
        try:
            compile_slot()
            return True
        except ValueError as e:
            if "budget exhausted" not in str(e):
                raise
            out.clear(); out.update(snapshot)
            del self.rows[lengths[0]:]; del self.encounters[lengths[1]:]
            self.serial, self.recent = serial, recent
            self.fallbacks.append({"slot": slot, "policy": "retain_native", "reason": str(e)})
            return False

    def compile_night_wave(self, out, parts, key, day, night_done, area):
        """The native Night opening (common 90055000 / 90055001), with random enemies.

        23:00 inside the circle (or 23:59 anywhere): the Night is claimed (7501 / 7506), the
        native wave sound plays and every wave placement spawns one ordinary-enemy encounter.
        The boss gate opens at 23:59 once the wave is cleared or 120 s have passed, exactly
        as the native contract does. Returns the gate flag, or 0 when the map's event budget
        cannot hold the wave (the boss then keeps the direct 23:00 start, as a fallback).
        """
        b = self.bc.ins
        region = out["night_region"]
        pool = [e for e in self.actor_entries if not e.get("health_bar") and self.compatible(e, [parts[0]], False, "night_boss", area)]
        waves = self.__dict__.setdefault("wave_fallbacks", [])
        if not pool:
            waves.append({"slot": key+"/wave", "policy": "boss_at_23_00", "reason": "no eligible ordinary-enemy encounter"})
            return 0
        result = {}
        def build():
            started, timer, gate = self.flag(out), self.flag(out), self.flag(out)
            self.event(out, [b(1003,6,0,1), b(1003,2,0,1,0,night_done), b(1003,2,0,1,0,started),
                # Same claim conditions as the native 90055000 and the direct Night start.
                b(3,0,1,1,0,out["prefix"] + (0 if day == 1 else 1)),
                b(3,0,1,0 if day == 1 else 1,0,7505),
                b(1,7,1,23,0,0,23,59,59), b(3,2,-1,1,20000,region,1),
                b(1,7,-1,23,59,0,23,59,59), b(0,0,1,1,-1), b(0,0,0,1,1),
                b(2003,69,0,7501 if day == 1 else 7506,1),
                b(2010,2,region,1,999997310),
                b(2003,69,0,started,1)])
            done = []
            for index, p in enumerate(parts):
                e, w = self.select_at(pool, [p], self.rating([p]), f"{key}/wave/{p['Name']}", out["map"], wave=day)
                r = self.compile_encounter(out, [p], e, f"{key}/wave/{p['Name']}", day, self.rating([p]), w,
                                           start_gate=started, wave=True)
                done.append(r["completion_flag"])
            self.event(out, [b(1003,6,0,1), b(1003,2,0,1,0,gate), b(3,0,0,1,0,started),
                             b(1,0,0,120.), b(2003,69,0,timer,1)])
            boss = [b(1003,6,0,1), b(1003,2,0,1,0,gate), b(3,0,0,1,0,started)]
            boss += [b(3,0,2,1,0,f) for f in done]
            boss += [b(0,0,-1,1,2), b(3,0,-1,1,0,timer),
                     b(1,7,1,23,59,0,23,59,59), b(0,0,1,1,-1), b(0,0,0,1,1),
                     b(2003,69,0,gate,1)]
            self.event(out, boss)
            result["gate"] = gate
        if not self.budgeted(out, key+"/wave", build):
            waves.append({"slot": key+"/wave", "policy": "boss_at_23_00", "reason": self.fallbacks[-1]["reason"]})
            return 0
        return result["gate"]

    def compile_choices(self,out,parts,pool,key,target,completion=0,native_args=None):
        """Latch the expedition day when an unclaimed native slot is reached.

        All alternatives are native MSB actors. A single native selector releases
        one gate; other actors stay disabled and removed from backread. Shared
        completion prevents rerolls, duplicate rewards or respawns on later days.
        Script-owned one-actor contracts continue to retain their exact identity.
        """
        if getattr(self, "mode", "workbook") == "universal":
            e, w = self.select_at(pool, parts, target, key, out["map"], boss=bool(completion or any(self.is_boss_part(p) for p in parts)))
            if not e:
                raise ValueError("No eligible universal encounter: " + key)
            # Native context scaling owns progression. Three separate day actors
            # would waste flags and triple encounter weight without adding scaling.
            return [self.compile_encounter(out,parts,e,key,0,target,w,completion,native_args)]
        b=self.bc.ins
        done=completion or self.flag(out)
        gates=[self.flag(out) for _ in range(3)]
        region=self.flag(out)
        anchor=parts[0]["Position"]
        out.setdefault("selection_regions",[]).append(dict(entity=region,position=[anchor[k] for k in ("X","Y","Z")],radius=self.cfg.get("activation_range_m",65.)))
        records=[]
        for day,gate in enumerate(gates,1):
            goal=target+self.cfg.get("day_difficulty_shift",1.5)*(day-1)
            e,w=self.select(pool,goal,key+f"/day{day}")
            if not e:raise ValueError("No complete day-aware replacement: "+key)
            r=self.compile_encounter(out,parts,e,key+f"/day{day}",day,goal,w,completion,native_args,start_gate=gate,shared_done=done)
            r.update(alternative_group=key,selection_day=day,selection_gate=gate)
            records.append(r)
        selector=[b(1003,6,0,1),b(1003,2,0,1,0,done)]
        # A map reload can reinitialize its constructor. Native event completion
        # alone is not a claim receipt: retain the chosen day even if uncleared.
        selector += [b(1003,2,0,1,0,gate) for gate in gates]
        variation=parts[0]["EntityData"]["Variation"]
        if variation>=0:selector += [b(1012,3,0,0,variation)]
        selector += [b(3,0,1,1,0,7500),b(3,2,1,1,20000,region,1),b(0,0,0,1,1),
                     b(1003,101,2,1,0,7510),b(1003,101,1,1,0,7505),
                     b(2003,69,0,gates[0],1),b(1000,4,0),
                     b(1014,1),b(2003,69,0,gates[1],1),b(1000,4,0),
                     b(1014,2),b(2003,69,0,gates[2],1)]
        self.event(out,selector)
        return records

    def preserve_script_actors(self, out, script, replacements):
        """Specialize only actor-referencing native contracts. Keep instruction
        positions/jumps, flags, variation logic and rewards; translate scripted
        life-state tests to HP and stop original model-specific animation/AI IDs.
        Native shared common_func is never edited globally."""
        common = self.common_events()
        local = {e["ID"]:e for e in script["Events"]}
        groups = set(replacements)
        patches = []
        def adapt(i):
            bank,id_ = i["Bank"],i["ID"]
            raw = base64.b64decode(i["ArgData"])
            target = struct.unpack_from("<I",raw,4 if bank==4 else 0)[0] if len(raw)>=8 else -1
            if target not in groups:
                return dict(bank=bank,id=id_,args=i["ArgData"])
            if (bank,id_) in ((4,0),(4,15)):
                cond=struct.unpack_from("<b",raw)[0]
                dead,comparison=struct.unpack_from("<Bb",raw,8)
                count=struct.unpack_from("<f",raw,12)[0]
                return self.bc.ins(4,14 if id_==0 else 23,cond,target,5 if dead else 2,0,comparison,count)
            if (bank,id_) in ((2003,18),(2004,19),(2004,17),(2004,20)):
                return self.bc.ins(1000,3,0)
            return dict(bank=bank,id=id_,args=i["ArgData"])
        for index,fn,args in calls(script):
            if index in out["suppress_calls"] or not groups.intersection(args):
                continue
            event = common.get(fn) or local.get(fn)
            if not event:
                raise ValueError(f"Unresolved native actor contract {fn} in {out['map']}")
            raw_args=struct.pack("<"+"I"*len(args),*args)
            inst=[]
            changed = False
            for n,i in enumerate(event["Instructions"]):
                data=bytearray(base64.b64decode(i["ArgData"]))
                for p in event["Parameters"]:
                    if p["InstructionIndex"]==n:
                        a,c,l=p["TargetStartByte"],p["SourceStartByte"],p["ByteCount"]
                        if c+l>len(raw_args): raise ValueError("Native call parameter bounds")
                        data[a:a+l]=raw_args[c:c+l]
                original = dict(bank=i["Bank"], id=i["ID"], args=base64.b64encode(data).decode())
                adapted = adapt(dict(Bank=original["bank"], ID=original["id"], ArgData=original["args"]))
                inst.append(adapted)
                changed |= adapted != original
            if not changed:
                continue
            specialized=self.event(out,inst)
            patches.append(dict(index=index,event=specialized))
            # Added event is initialized in this exact constructor position,
            # not a second time at the end of the constructor.
            out["events"][-1]["inline_call"]=True
            out["events"][-1]["rest_behavior"]=event.get("RestBehavior",0)
        out["replace_calls"] = patches
        out["patch_instructions"] = []
        # Local map events may hardcode their actor instead of accepting it as
        # a constructor argument. Preserve their flags, branches and indices too.
        for event in script["Events"]:
            for index,i in enumerate(event["Instructions"]):
                changed=adapt(i)
                if (changed["bank"],changed["id"],changed["args"])!=(i["Bank"],i["ID"],i["ArgData"]):
                    if any(p["InstructionIndex"]==index for p in event["Parameters"]):
                        raise ValueError("Cannot patch parameterized local actor instruction without an instantiated contract")
                    out["patch_instructions"].append(dict(event=event["ID"],index=index,instruction=changed))

    def compile_map(self, path):
        name = path.name.split(".")[0]
        if getattr(self, "world_spawns", None) and name in self.preserved_maps:
            self.maps.append(copy.deepcopy(self.preserved_maps[name]))
            self.encounters.extend(copy.deepcopy([e for e in self.preserved_plan["encounters"] if e["map"] == name]))
            return
        ids = list(map(int, name[1:].split("_")))
        data = read(path)
        final = getattr(self, "custom_final", False) and name == nightlord_native.MAP
        prefix = 19000000 if final else map_prefix(name,data)
        if prefix is None:
            return
        ev = INVENTORY / f"{name}.emevd.json"
        script = read(ev) if ev.exists() else {"Events": [{"ID": 0, "Instructions": []}]}
        call_list = list(calls(script))
        used = {int(e["ID"]) for e in script["Events"]}
        # Local events also hardcode flags/groups outside constructor args.
        # Reserve map-local operands before allocating replacement identities.
        for event in script["Events"]:
            for instruction in event["Instructions"]:
                raw=base64.b64decode(instruction["ArgData"])
                used.update(v[0] for v in struct.iter_unpack("<I",raw[:len(raw)//4*4])
                            if prefix <= v[0] < prefix+10000)
        for p in data["Enemies"]:
            used |= member_ids(p)
        used |= {r.get("Common_EntityID",r.get("EntityID",0)) for r in data.get("Regions",[])}
        for values in data.get("Events",{}).values():
            if isinstance(values,list):
                used |= {e.get("EntityID",0) for e in values}
        for _, _, args in call_list:
            used |= set(args)
        out = dict(map=name, prefix=prefix, used=used, flag_next=prefix+8000, actors=[], events=[], remove=[], suppress_calls=[], replace_constructor=False,
                   source_sha256=digest(SOURCE / "map/mapstudio" / (name + ".msb.dcx")))
        enemies = data["Enemies"]
        claimed = set()
        if getattr(self, "world_spawns", None):
            self.compile_world_map(out, data, script, call_list)
            return
        if final:
            if not any(r.get("Common_EntityID", r.get("EntityID")) == 19002801 for r in data.get("Regions", [])):
                raise ValueError("Final arena entrance region changed; adapter requires source review")
            anchor = next((p for p in enemies if p["EntityData"]["EntityID"] == 19000800 and p["ModelName"] == "c7500"), None)
            if not anchor:
                raise ValueError("Final arena source anchor changed; adapter requires source review")
            out["replace_constructor"] = True
            out["remove"] = [p["Name"] for p in enemies]
            self.final_adapter = nightlord_native.compile_fight(self, out, anchor, self.final_design, self.actor_entries)
            self.maps.append(out)
            return
        # Native Night pieces have a consistent constructor contract. Replace
        # the entire constructor and every original enemy/generator, not just
        # a boss detected near the player at 23:00.
        night_calls = [a for _, fn, a in call_list if fn == 90055000]
        if night_calls:
            out["replace_constructor"] = True
            out["remove"] = [p["Name"] for p in enemies]
            out["night_region"] = night_calls[0][2]
            main = next((a[0] for _,fn,a in call_list if fn==90065900), prefix+800)
            boss_parts = [p for p in enemies if main in member_ids(p) and p["ModelName"] not in ("c0100", "c1000")]
            if not boss_parts:
                boss_parts = [p for p in enemies if p["EntityData"]["EntityID"]==prefix+800]
            if not boss_parts:
                raise ValueError("Night piece has no boss anchor: " + name)
            # Native pre-boss wave (90055000 group X0, e.g. 48005200) and arrival effect
            # (90065910 X16: 690046-690048 by arena; DLC arenas without it use 690047).
            wave_group = night_calls[0][0]
            wave_parts = [p for p in enemies if wave_group in member_ids(p) and hostile_placement(p, self.npcs)
                          and p["Name"] not in {q["Name"] for q in boss_parts}]
            arrival = next((a for _, fn, a in call_list if fn == 90065910 and len(a) > 4), None)
            arrival_sfx = arrival[4] if arrival else self.cfg.get("night_arrival_sfx", 690047)
            for day in (1, 2):
                gate = 0
                if wave_parts and self.cfg.get("night_pre_boss_wave", True):
                    gate = self.compile_night_wave(out, wave_parts, name+f"/night{day}", day, prefix+(800 if day==1 else 850), ids[0])
                # Native required final flags are consumed by common 1190/1191.
                self.compile_encounter(out, boss_parts, self.night[day], name+f"/night{day}", day, 5+2*(day-1), 1, prefix+(800 if day==1 else 850),
                                       night=True, boss_gate=gate, arrival_sfx=arrival_sfx)
            self.maps.append(out)
            return
        # POI bosses are explicitly declared by native completion events; each
        # entity/group is one real slot, even when it contains several bosses.
        for _, fn, args in call_list:
            if fn != 90015002 or len(args) < 9:
                continue
            entity = args[3]
            parts = [p for p in enemies if entity in member_ids(p) and p["Name"] not in claimed]
            if not parts:
                continue
            target = self.rating(parts, True)
            # Complete native boss contracts support reserved phase/companion
            # actors. Include implemented registry encounters even when they
            # have no separate workbook singleton row; scripted one-actor
            # placements still use the stricter single_script_safe predicate.
            pool = [e for e in self.entries if self.compatible(e, parts, True, "poi_boss",ids[0])]
            covered={s["actors"][0]["id"] for e in pool if len(e["spawn"]["stages"])==1
                     for s in e["spawn"]["stages"] if len(s["actors"])==1 and s["actors"][0]["count"]==1}
            pool += [e for e in self.actor_entries if e["spawn"]["stages"][0]["actors"][0]["id"] not in covered
                     and self.compatible(e,parts,True,"poi_boss",ids[0])]
            if not pool:
                self.fallbacks.append({"slot": f"{name}/{entity}", "policy": "retain_native", "reason": "no complete compatible workbook boss group"})
                continue
            if not self.budgeted(out, f"{name}/{entity}", lambda: self.compile_choices(out,parts,pool,f"{name}/{entity}",target,args[2],args)):
                continue
            touched = set().union(*(member_ids(p) for p in parts))
            # Preserve grace/reward activation, whose flag may numerically equal
            # the old boss entity. Suppress actor-specific combat instructions.
            for i, f, a in call_list:
                if f in (90015004, 90015005, 90015006, 90015050):
                    continue
                if f == 90015002 and a == args or any(x in touched for x in a):
                    out["suppress_calls"].append(i)
            claimed |= {p["Name"] for p in parts}
        # Native groups/variation/patrol/platoon identities constrain spatial
        # clustering. Script-controlled actors outside supported boss contracts
        # remain explicit fallbacks instead of having their events guessed.
        referenced = set(x for _, _, a in call_list for x in a if x) | event_entity_ids(data.get("Events",{}))
        ordinary = [p for p in enemies if p["Name"] not in claimed and hostile_placement(p,self.npcs)]
        groups = collections.defaultdict(list)
        preserved = set()
        for p in ordinary:
            if member_ids(p) & referenced:
                # A one-for-one import retains the original entity, groups,
                # native variant and event contracts. No vanilla duplicate.
                target = self.rating([p])
                boss = self.is_boss_part(p)
                pool = [e for e in self.actor_entries if self.single_script_safe(e, ids[0]) and
                        (getattr(self,"mode","workbook") != "universal" or ("boss" if boss else "enemy") in e["pools"])]
                e,w = self.select_at(pool,[p],target,name+"/"+p["Name"],name,boss=boss,inplace=True)
                if not e: raise ValueError("No complete actor can replace native placement "+name+"/"+p["Name"])
                # Preserve an existing native HUD contract instead of adding a
                # second bar for the same retained scripted actor identity.
                native_hud=any(fn in (90015000,90015001) and member_ids(p).intersection(a) for _,fn,a in call_list)
                if not self.budgeted(out, name+"/"+p["Name"], lambda: self.compile_encounter(out,[p],e,name+"/"+p["Name"],1,target,w,inplace=True,native_hud=native_hud)):
                    continue
                preserved |= member_ids(p)
                claimed.add(p["Name"])
                continue
            sig = (p["EntityData"]["Variation"], tuple(p["EntityData"]["EntityGroupIDs"]), p.get("PlatoonId", 0),
                   self.npcs[p["NpcParamId"]].get("teamType"),p.get("PatrolRouteName"))
            groups[sig].append(p)
        for sig, group in groups.items():
            while group:
                seed = group.pop(0)
                cluster = [seed]
                near = [p for p in group if dist(seed, p) <= self.cfg.get("cluster_radius_m", 30)
                        and abs(seed["Position"]["Y"]-p["Position"]["Y"]) <= 6]
                for p in near:
                    cluster.append(p)
                    group.remove(p)
                target = self.rating(cluster)
                category = "patrol" if sig[-1] else "camp"
                authored = [e for e in self.entries if e["id"].startswith("group.") and self.compatible(e, cluster, False, category,ids[0])]
                if authored and self.rng(name+"/"+seed["Name"]+"/group").random()<.3:
                    if self.budgeted(out, name+"/"+seed["Name"], lambda: self.compile_choices(out,cluster,authored,name+"/"+seed["Name"],target)):
                        claimed |= {p["Name"] for p in cluster}
                else:
                    for p in cluster:
                        # No script identity or MSB generator/platoon reference:
                        # a complete native slot can safely own day alternatives.
                        linked_by_name='"'+p["Name"]+'"' in json.dumps(data.get("Events",{}))
                        if not member_ids(p) and not linked_by_name:
                            pool=[e for e in self.actor_entries if self.compatible(e,[p],self.is_boss_part(p),category,ids[0])]
                            if self.budgeted(out, name+"/"+p["Name"], lambda: self.compile_choices(out,[p],pool,name+"/"+p["Name"],self.rating([p]))):
                                claimed.add(p["Name"])
                            continue
                        boss = self.is_boss_part(p)
                        pool=[e for e in self.actor_entries if self.single_script_safe(e,ids[0]) and
                              (getattr(self,"mode","workbook") != "universal" or ("boss" if boss else "enemy") in e["pools"])]
                        e,w=self.select_at(pool,[p],self.rating([p]),name+"/"+p["Name"],name,boss=boss,inplace=True)
                        if not e:raise ValueError("No complete registry replacement for "+name+"/"+p["Name"])
                        if self.budgeted(out, name+"/"+p["Name"], lambda: self.compile_encounter(out,[p],e,name+"/"+p["Name"],1,self.rating([p]),w,inplace=True)):
                            claimed.add(p["Name"])
        self.preserve_script_actors(out,script,preserved)
        out["remove"] = sorted(claimed)
        if claimed:
            self.maps.append(out)

    def compile_world_map(self, out, data, script, call_list):
        """Replace coherent daytime sites; retain native links and deferred scope."""
        policy, name = self.world_spawns, out["map"]
        area = int(name[1:3])
        hostile = [p for p in data["Enemies"] if hostile_placement(p, self.npcs)]
        completion_members = {id(p) for p in hostile for _, fn, args in call_list
                              if fn == 90015002 and len(args) >= 9 and args[3] in member_ids(p)}
        self._world_guard_parts = {id(p) for p in hostile if id(p) not in completion_members
                                   and policy.is_castle(self, name, [p])}
        if any(fn == 90055000 for _, fn, _ in call_list):
            for p in hostile:
                self.retained_native[name+"/"+p["Name"]] = "Night encounter deferred; original native map"
            return
        sites = collections.defaultdict(list)
        daytime_lots = getattr(self, "daytime_lots", None)
        eligible, imported_variation = daytime_lots.scope(name, hostile) if daytime_lots else (hostile, None)
        eligible_parts = {id(p) for p in eligible}
        for p in hostile:
            if reason := policy.deferred(self, name, p):
                self.retained_native[name+"/"+p["Name"]] = reason
                continue
            if id(p) not in eligible_parts:
                self.retained_native[name+"/"+p["Name"]] = "native setup for extra copies of this POI"
                continue
            sites[policy.site_key(self, name, [p])].append(p)
        referenced = set(x for _, _, a in call_list for x in a if x) | event_entity_ids(data.get("Events", {}))
        claimed, preserved = set(), set()
        for site_key, site_parts in sites.items():
            boss_calls, boss_names = [], set()
            for index, fn, args in call_list:
                if fn != 90015002 or len(args) < 9:
                    continue
                slot = [p for p in site_parts if args[3] in member_ids(p) and p["Name"] not in boss_names]
                if slot:
                    boss_calls.append((index, args, slot))
                    boss_names.update(p["Name"] for p in slot)
            site = policy.choose_site(self, name, site_parts, [slot for _, _, slot in boss_calls])
            local_claimed, local_preserved, local_retained = set(), set(), {}

            def emit():
                spawn_test = getattr(self, "spawn_testing", None)
                for _, args, slot in boss_calls:
                    key = f"{name}/{args[3]}"
                    test = spawn_test.choose(self, site, name, slot, True) if spawn_test else None
                    if site["vanilla"] and not site["castle"] and not test:
                        for p in slot:
                            local_retained[name+"/"+p["Name"]] = "selected complete vanilla site composition"
                        continue
                    pool = [e for e in self.actor_entries if self.compatible(e, slot, True, "poi_boss", area)]
                    # Preserve the authored rare-POI roll and exact formations.
                    elsewhere = {e["encounter"] for e in self.encounters if e.get("site_key") != site_key}
                    rare_authored = [e for e in pool if e.get("owner_any_poi") and e["id"] not in elsewhere]
                    chosen = None
                    if rare_authored and not site["castle"]:
                        roll = self.rng("authored-poi:" + key).random()
                        for e in sorted(rare_authored, key=lambda e: e["id"]):
                            if roll < e["rare_probability"]:
                                chosen = e
                                break
                            roll -= e["rare_probability"]
                    if test:
                        e, weight = test, 1
                    else:
                        e, weight = (chosen, chosen["rare_probability"]) if chosen else self.select_at(
                            pool, slot, self.rating(slot, True), key, name, boss=True)
                    if not e:
                        for p in slot:
                            local_retained[name+"/"+p["Name"]] = "no compatible reviewed field boss in destination rating tier"
                        continue
                    record = self.compile_encounter(out, slot, e, key, 0, self.rating(slot, True), weight, args[2], args)
                    record.update(site_theme=site["id"], site_key=site_key,
                                  selection_system="spawn_test" if test else "world_themes")
                    if test:
                        record["spawn_test_role"] = "boss"
                    targets = {args[3], *(p["EntityData"]["EntityID"] for p in slot)} - {0}
                    for i, fn, a in call_list:
                        if replaces_day_boss_call(fn, a, args, targets):
                            out["suppress_calls"].append(i)
                    local_preserved.update(targets)
                    local_claimed.update(p["Name"] for p in slot)
                for p in site_parts:
                    if p["Name"] in boss_names:
                        continue
                    key = name+"/"+p["Name"]
                    boss = self.is_boss_part(p)
                    scripted = bool(member_ids(p) & referenced or '"'+p["Name"]+'"' in json.dumps(data.get("Events", {})))
                    retain_base=not boss and policy.retain_native_castle_guard(site,[p])
                    test = spawn_test.choose(self, site, name, [p], boss, scripted=scripted) if spawn_test else None
                    if test:
                        e, weight = test, 1
                    elif retain_base or site["vanilla"] and not (site["castle"] and boss):
                        # Retaining vanilla is a real pool choice, not an
                        # unreported compatibility failure. The global rare
                        # roll remains independent on ordinary safe slots.
                        candidates = [e for e in self.rare_enemy_entries if not boss and not scripted
                                      and self.compatible(e, [p], False, "camp", area)]
                        e, weight = self.rare_enemy_policy.draw(candidates, self.rng("rare-enemy:"+key))
                        if not e:
                            local_retained[key] = ("original castle guard retained; themed heavy enemies restricted to original strong positions"
                                                   if retain_base else "selected complete vanilla site composition")
                            continue
                    else:
                        pool = [e for e in self.actor_entries if self.compatible(e, [p], boss, "camp", area)]
                        e, weight = self.select_at(pool, [p], self.rating([p], boss), key, name,
                                                   boss=boss, inplace=scripted)
                        if not e:
                            # An imported POI cannot quietly acquire an
                            # unrelated vanilla guard. Roll back the whole site.
                            if not boss:
                                raise ValueError("budget exhausted: theme has no script-compatible guard at " + key)
                            local_retained[key] = "no compatible reviewed field boss in destination rating tier"
                            continue
                    inplace = self.single_script_safe(e, area)
                    if boss and e.get("health_bar"):
                        targets = member_ids(p)
                        out["suppress_calls"].extend(i for i, fn, args in call_list if fn in (90015000, 90015007)
                                                     and len(args)>1 and args[1] in targets)
                    record = self.compile_encounter(out, [p], e, key, 0, self.rating([p], boss), weight,
                                                    inplace=inplace)
                    record.update(site_theme=site["id"], site_key=site_key, selection_system="spawn_test" if test else "world_themes",
                                  rare_enemy=bool(self.rare_enemy_policy.is_rare(e)))
                    if test:
                        record["spawn_test_role"] = "boss" if boss else "enemy"
                    if site["castle"] and not boss:
                        record["castle_slot_role"]=policy.castle_slot_role([p])
                        record["source_model"]=p["ModelName"]
                    local_claimed.add(p["Name"])
                    if inplace:
                        local_preserved.update(member_ids(p))

            if self.budgeted(out, site_key, emit):
                claimed |= local_claimed
                preserved |= local_preserved
                self.retained_native.update(local_retained)
            else:
                for p in site_parts:
                    self.retained_native[name+"/"+p["Name"]] = "whole site retained vanilla: " + self.fallbacks[-1]["reason"]
        self.preserve_script_actors(out, script, preserved)
        out["remove"] = sorted(claimed)
        if claimed:
            self.maps.append(out)
            if imported_variation is not None:
                daytime_lots.register(name, imported_variation)

    def single_script_safe(self, e, area):
        stages = e["spawn"]["stages"]
        if len(stages) != 1 or sum(a["count"] for a in stages[0]["actors"]) != 1:
            return False
        d=self.defs[e["spawn"]["stages"][0]["actors"][0]["id"]]
        # Native single-actor death contracts cannot describe multiple phase
        # entities. These bosses remain eligible in complete encounter slots.
        if d.get("successor") or d.get("companions"):return False
        if d.get("open_arena") or d["id"] in ("valheim.moder","minecraft.ender_dragon","ror2.voidraidcrab","ror2.magmaworm","ror2.vagrant","ror2.grandparent"):
            return area==60
        return True

    def plan(self):
        for path in sorted(INVENTORY.glob("*.msb.json")):
            self.compile_map(path)
        if self.custom_final and not self.final_adapter:
            raise ValueError("Custom Nightlord final arena was not emitted; no vanilla fallback")
        coverage = self.coverage_audit()
        # Controller summons inherit their encounter's native faction while
        # retaining zero currency/loot. Only actual controller dependencies
        # need variants; no duplicate character assets are generated.
        helper_factions={};serial=0
        dependencies={child for c in self.controllers.values() if c.get("controller_loaded")
                      for child in [*c.get("dependencies", []), *c.get("reinforcements", [])]}
        base_rows={r["id"]:r for r in self.rows}
        for team in sorted({a["team"] for m in self.maps for a in m["actors"]}):
            variants={}
            for id_ in sorted(dependencies & self.helper_npcs.keys()):
                base=base_rows[self.helper_npcs[id_]]
                old = self.preserved_plan.get("helper_npcs_by_team", {}).get(str(team), {})
                npc=old.get(id_, (980300000 if self.world_spawns else 980100000)+serial);serial+=1
                if npc in self.npc_rows:raise ValueError("Faction helper NPC collision")
                self.rows.append(dict(param="NpcParam",id=npc,copy_from=base["copy_from"],
                                      name=f"POOPREIGN no-reward helper faction {team} {id_}",set={**base["set"],"teamType":team}))
                variants[id_]=npc
            helper_factions[str(team)]=variants
        if self.world_spawns:
            # Keep all old deferred NPC/effect rows verbatim. New identities
            # start after the old allocation; helper rows use stable mappings.
            rows = {(r["param"], r["id"]): r for r in self.preserved_plan.get("rows", [])}
            rows.update({(r["param"], r["id"]): r for r in self.rows})
            self.rows = list(rows.values())
            self.final_adapter = copy.deepcopy(self.preserved_plan.get("custom_nightlord"))
        for m in self.maps:
            for k in ("prefix", "used", "flag_next", "night_region", "event_next", "event_limit"):
                m.pop(k, None)
            m["suppress_calls"] = sorted(set(m["suppress_calls"]))
        registry_files={}
        policy_files = []
        if self.world_spawns:
            import world_spawns
            policy_files = [world_spawns.POLICY, world_spawns.GROUPS, world_spawns.CHOICES, world_spawns.REVIEW,
                            world_spawns.poi_leaders.POLICY,
                            world_spawns.placement_rules.POLICY,
                            ROOT/"data/poopreign/enemy_placement_exceptions.json"]
        for path in (ROOT/"data/enemies.json", ROOT/"data/scaling.json", ROOT/"data/scaling_runtime.json", difficulty.RATINGS, difficulty.POLICY, rune_rewards.POLICY, ROOT/"data/poopreign/rare_enemies.json", *policy_files):
            if path.exists():
                registry_files[path.relative_to(ROOT).as_posix()] = digest(path)
        if self.custom_final or self.final_adapter:
            registry_files[nightlord_designs.DESIGNS.relative_to(ROOT).as_posix()] = digest(nightlord_designs.DESIGNS)
        for id_ in self.helper_npcs.keys() | {m["registry"] for e in self.encounters for m in e["members"]}:
            d=self.defs[id_]
            files={d["registry_file"]} if d.get("registry_file") else {d["folder"]/"boss.json"} if d.get("native_ai") else {d["folder"]/"boss.json",d["folder"]/"animations.json",d["folder"]/d["controller"]["config"],*d["folder"].glob("ai*.json")}
            for path in files:registry_files[path.relative_to(ROOT).as_posix()]=digest(path)
        world_receipt = self.world_spawns.receipt() if self.world_spawns else None
        if self.spawn_testing:
            world_receipt["spawn_testing"] = self.spawn_testing.receipt(self.encounters)
        return dict(schema=2, seed=self.seed, mode=getattr(self,"mode","workbook"), names=self.names, rows=self.rows, maps=self.maps,
                    encounters=self.encounters, excluded=self.excluded, fallbacks=self.fallbacks, coverage=coverage,
                    helper_npcs=self.helper_npcs,helper_npcs_by_team=helper_factions, actor_pool=self.actor_entries, actor_exclusions=self.actor_exclusions,
                    registry_files=registry_files,controller_eligibility=self.controllers,rune_reward_policy=self.rune_rewards.receipt,
                    combat_team_source=dict(path=TEAM_SOURCE.relative_to(ROOT).as_posix(),sha256=digest(TEAM_SOURCE),
                                            teams={str(t):TEAM_NAMES[t] for t in sorted(COMBAT_TEAMS)}),
                    night=self.preserved_plan.get("night", {}) if self.world_spawns else {str(k): v["id"] for k, v in self.night.items()},
                    world_spawns=world_receipt,
                    night_wave_fallbacks=getattr(self, "wave_fallbacks", []),
                    workbook_sha256=digest(build_encounters.WORKBOOK), regulation_sha256=digest(ROOT/"mod/regulation.bin"),
                    custom_nightlord=self.final_adapter, custom_nightlord_pending=self.final_pending,
                    emedf_sha256=digest(RESEARCH/"nr-common.emedf.json"))

    def coverage_audit(self):
        """Independently reconcile every original hostile placement, including skipped maps."""
        compiled = {m["map"]: set(m["remove"]) for m in self.maps}
        previous = list(self.fallbacks)
        gaps, maps = [], []
        aliases = {x["ID"]:x["Name"] for x in read(ROOT/"tools/smithbox/Assets/Aliases/NR/MapNames.json")}
        for path in sorted(INVENTORY.glob("*.msb.json")):
            name = path.name.split(".")[0]
            data = read(path)
            supported = name.startswith("m60_") or map_prefix(name,data) is not None
            hostile = [p for p in data["Enemies"] if hostile_placement(p,self.npcs)]
            covered = 0
            for p in hostile:
                if p["Name"] in compiled.get(name,set()):
                    covered += 1
                    continue
                slot = name+"/"+p["Name"]
                ids = {name+"/"+str(i) for i in member_ids(p)}
                original = next((f for f in previous if f["slot"] == slot or f["slot"] in ids), None)
                intentional = getattr(self, "retained_native", {}).get(slot)
                gaps.append(dict(slot=slot, policy="retain_native", npc=p["NpcParamId"], model=p["ModelName"],
                    supported_map=supported, intentional=bool(intentional),
                    reason=intentional or (original["reason"] if original else "unsupported map contract: " + aliases.get(name,name) if not supported
                           else "hostile placement not claimed by compiler (unresolved source namespace or contract)")))
            if hostile:
                maps.append(dict(map=name, name=aliases.get(name,name), hostile=len(hostile), replaced=covered, retained=len(hostile)-covered,
                                 supported=supported))
        self.fallbacks = gaps
        return dict(maps=maps, hostile=sum(m["hostile"] for m in maps), replaced=sum(m["replaced"] for m in maps),
                    retained=len(gaps), supported_retained=sum(g["supported_map"] for g in gaps),
                    intentional_retained=sum(g["intentional"] for g in gaps),
                    unexpected_retained=sum(g["supported_map"] and not g["intentional"] for g in gaps))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--force-night1")
    parser.add_argument("--force-night2")
    parser.add_argument("--force-nightlord", help="stage one complete approved custom.nightlord.* design; never substitutes a vanilla fight")
    parser.add_argument("--final-preview", action="store_true", help="stage and round-trip only the final arena; no regulation build or installation")
    parser.add_argument("--mode", choices=("workbook", "universal"), default="workbook")
    args = parser.parse_args()
    if args.final_preview and (args.install or args.uninstall):
        parser.error("--final-preview cannot install or uninstall; compile a full package to activate")
    if args.final_preview and not args.force_nightlord:
        parser.error("--final-preview requires --force-nightlord custom.nightlord.<id>")
    # A final-only preview writes exclusively beneath extracted/. It does not
    # build regulation/DLLs or install overrides, so it can be prepared while
    # the owner is playing. Every install/full-package path retains the guard.
    if not args.final_preview:
        closed()
    if args.uninstall:
        if args.install:
            parser.error("--install and --uninstall are exclusive")
        uninstall()
        return
    availability = None
    if OWNED.exists() and not args.final_preview:
        raise RuntimeError("Uninstall the previous native package before generating another; its owned regulation rows must not become the next preserved base")
    if OWNED.exists() and args.final_preview:
        base = next(r for r in read(OWNED)["files"] if r["path"] == "data/poopreign/installed_rows.json")
        availability = read(base["backup"])
    if args.mode == "workbook" and not args.final_preview:
        build_encounters.build()  # read the actual workbook, including author counts
    compiler = Compiler(args.seed if args.seed is not None else random.SystemRandom().randrange(2**63),
                        {1: args.force_night1, 2: args.force_night2}, mode=args.mode, availability=availability,
                        forced_nightlord=args.force_nightlord)
    if args.final_preview:
        compiler.compile_map(INVENTORY / (nightlord_native.MAP + ".msb.json"))
        for m in compiler.maps:
            for key in ("prefix", "used", "flag_next", "event_next", "event_limit"):
                m.pop(key, None)
        staging = ROOT / "extracted/poopreign/custom_nightlord_preview" / str(compiler.seed)
        plan = dict(schema=2, preview_only=True, installable=False, seed=compiler.seed,
                    maps=compiler.maps, names=compiler.names, rows=compiler.rows,
                    custom_nightlord=compiler.final_adapter, encounters=compiler.encounters, pending=compiler.final_pending)
        write(staging / "plan.json", plan)
        subprocess.run([str(TOOL), "poop-native-package", str(staging/"plan.json"), str(SOURCE), str(staging/"mod")], check=True)
        print(f"Final preview {compiler.final_adapter['encounter']}: {compiler.final_adapter['reserved_actors']} reserved actors; {len(compiler.final_pending)} pending designs. No regulation build, installation or game launch.")
        return
    plan = compiler.plan()
    if args.mode == "universal" and plan["coverage"]["supported_retained"]:
        report = ROOT / "extracted/poopreign/universal_coverage_failure.json"
        write(report, dict(coverage=plan["coverage"], fallbacks=plan["fallbacks"]))
        raise RuntimeError(f"Universal replacement left supported hostile placements native; details: {report}")
    staging = ROOT / "extracted/poopreign/native_package" / (str(compiler.seed) if args.mode == "workbook" else f"universal-{compiler.seed}")
    staging.mkdir(parents=True, exist_ok=True)
    plan_path = staging / "plan.json"
    write(plan_path, plan)
    subprocess.run([str(TOOL), "poop-native-package", str(plan_path), str(SOURCE), str(staging/"mod")], check=True)
    import extra_msg
    extra_msg.apply(staging / "mod")
    write(staging/"rows.json", {"rows": compiler.rows})
    sys.path.insert(0, str(ROOT / "tools/convert"))
    import build_sekiro_regulation
    work = build_sekiro_regulation.main(False, False, append_only=staging/"rows.json")
    shutil.copy2(work/"regulation.bin", staging/"mod/regulation.bin")
    shutil.copy2(work/"preservation.json", staging/"preservation.json")
    members = sum(len(m["actors"]) for m in compiler.maps)
    print(f"Seed {compiler.seed}: {len(compiler.maps)} maps, {len(compiler.encounters)} encounters, {members} native members, {len(compiler.fallbacks)} explicit fallbacks")
    if args.install:
        install(staging, plan)


def owned_target(relative):
    """The journal may restore only package outputs inside this workspace."""
    path = (ROOT / relative).resolve()
    path.relative_to(ROOT.resolve())
    allowed_data = {MANIFEST.resolve(), (ROOT/"data/poopreign/params.json").resolve(),
                    (ROOT/"data/poopreign/installed_rows.json").resolve(), (ROOT/"data/poopreign/universal_report.json").resolve()}
    if path not in allowed_data:
        path.relative_to((ROOT/"mod").resolve())
    return path


def install(staging, plan):
    closed()
    if plan.get("preview_only") or plan.get("installable") is False:
        raise RuntimeError("Isolated final-arena previews cannot be installed; compile a complete native package")
    if plan.get("custom_nightlord") and not read(ROOT/"data/poopreign/config.json").get("nightlord", {}).get("custom_pool", {}).get("enabled"):
        raise RuntimeError("Custom Nightlord package installation requires nightlord.custom_pool.enabled; staging alone does not activate it")
    if OWNED.exists():
        raise RuntimeError("A native install journal already exists; uninstall it first")
    if digest(ROOT/"mod/regulation.bin") != plan["regulation_sha256"]:
        raise RuntimeError("Combined regulation changed while staging; installation cancelled")
    expected = {"mod/regulation.bin", "mod/msg/engus/item_dlc01.msgbnd.dcx"}
    for map_ in plan["maps"]:
        expected.add(f"mod/map/mapstudio/{map_['map']}.msb.dcx")
        expected.add(f"mod/event/{map_['map']}.emevd.dcx")
    # Staged sky floors share some map layouts with the encounter package.
    # Journal the matching collision archives and standalone rooms as well.
    for relative in plan.get("arena_decks", []):
        if not re.fullmatch(r"mod/map/(?:mapstudio/m[0-9]{2}(?:_[0-9]{2}){3}\.msb\.dcx|m[0-9]{2}/m[0-9]{2}(?:_[0-9]{2}){3}/[hl][0-9]{2}(?:_[0-9]{2}){3}\.hkxb(?:dt|hd))", relative):
            raise ValueError("Invalid arena deck path: " + relative)
        expected.add(relative)
    outputs = {relative: staging/relative for relative in sorted(expected)}
    for relative, path in outputs.items():
        if not path.is_file():
            raise RuntimeError("Expected staged output is missing: " + relative)
    if plan.get("mode") == "universal":
        report = dict(mode="universal", seed=plan["seed"], nights=plan["night"],
            pools={p:sum(p in e["pools"] for e in plan["actor_pool"]) for p in ("enemy","boss","night1","night2")},
            encounter_weight=1, coverage=plan.get("coverage",{}), fallbacks=plan["fallbacks"],
            excluded=plan["excluded"], native_encounter_exclusions=read(universal_pools.NATIVE_ROSTER).get("excluded_contracts",[]),
            multiplayer_synchronization_verified=False)
        if plan.get("world_spawns"):
            report["world_spawns"] = plan["world_spawns"]
        write(staging/"universal_report.json",report)
        outputs["data/poopreign/universal_report.json"] = staging/"universal_report.json"
    # Never overwrite another mod's map/event/message override. Regulation is
    # the sole existing mod file intentionally replaced, using the append-only
    # preservation report generated by the shared regulation builder.
    for relative in outputs:
        if relative != "mod/regulation.bin" and owned_target(relative).exists():
            raise RuntimeError("Unowned override would be replaced: " + relative)
    manifest = dict(schema=plan.get("schema",1), mode=plan.get("mode","workbook"), installed=True, seed=plan["seed"], night=plan["night"],
                    custom_nightlord=plan.get("custom_nightlord"),
                    world_spawns=plan.get("world_spawns"),
                    encounters=plan["encounters"],
                    helper_npcs=plan.get("helper_npcs",{}),
                    helper_npcs_by_team=plan.get("helper_npcs_by_team",{}),
                    registry_files=plan.get("registry_files",{}),controller_eligibility=plan.get("controller_eligibility",{}),
                    rune_reward_policy=plan.get("rune_reward_policy"),
                    package_files={r: digest(p) for r, p in outputs.items()})
    write(staging/"native_manifest.json", manifest)
    outputs["data/poopreign/native_manifest.json"] = staging/"native_manifest.json"
    metadata = ["data/poopreign/params.json", "data/poopreign/installed_rows.json"]
    records = []
    for relative in [*outputs, *metadata]:
        target = owned_target(relative)
        backup = staging/"previous"/relative
        previous = digest(target) if target.exists() else None
        if previous:
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
        records.append(dict(path=relative, previous=previous, backup=str(backup),
                            installed=digest(outputs[relative]) if relative in outputs else previous))
    journal = dict(schema=1, state="installing", seed=plan["seed"], files=records)
    write(OWNED, journal)
    try:
        closed()
        for record in records:
            relative = record["path"]
            if relative not in outputs:
                continue
            target = owned_target(relative)
            current = digest(target) if target.exists() else None
            if current != record["previous"]:
                raise RuntimeError("Output changed before install: " + relative)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(outputs[relative], target)
        for script in ("gen_params.py", "index_installed_content.py"):
            try:
                subprocess.run([sys.executable, str(ROOT/"tools/poopreign"/script)], cwd=ROOT, check=True)
            finally:
                for record in records:
                    if record["path"] in metadata:
                        target = owned_target(record["path"])
                        record["installed"] = digest(target) if target.exists() else None
                write(OWNED, journal)
        journal["state"] = "installed"
        write(OWNED, journal)
        print(f"Installed native package {plan['seed']}; rollback journal: {OWNED}")
    except Exception:
        # Restore only our expected outputs; a concurrent external edit causes
        # rollback to refuse rather than overwrite the owner's change.
        uninstall()
        raise


def uninstall():
    closed()
    if not OWNED.exists():
        print("No owned native encounter package is installed")
        return
    journal = read(OWNED)
    for record in journal["files"]:
        target = owned_target(record["path"])
        current = digest(target) if target.exists() else None
        if current not in (record["installed"], record["previous"]):
            raise RuntimeError("Owned file changed externally; restore refused: " + record["path"])
        if record["previous"] and digest(record["backup"]) != record["previous"]:
            raise RuntimeError("Backup changed; restore refused: " + record["path"])
    closed()
    for record in reversed(journal["files"]):
        target = owned_target(record["path"])
        if record["previous"]:
            shutil.copy2(record["backup"], target)
        elif target.exists():
            target.unlink()
    OWNED.unlink()
    print("Restored all previous overrides, combined regulation and runtime metadata")


if __name__ == "__main__":
    main()
