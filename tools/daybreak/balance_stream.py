"""Offline Daybreak balance generator. Run after encounters and hk, before lead assembly."""
import sys
sys.dont_write_bytecode = True

from collections import defaultdict
import base64
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
from statistics import median

from balance_measure import (ROOT, WORK, OUT, BOSSES, ROLES, SLOTS, Tables,
                             damage, matches, read, reg, vanilla)

import lotf_overlay

DATA = ROOT / "data"
TARGETS = DATA / "daybreak/balance_targets.json"
MANIFEST = "root/data/poopreign/native_manifest.json"
HK_MANIFEST = WORK/"hk/root/data/poopreign/hk_manifest.json"
HOSTS = {"minecraft.impact", "minecraft.impact_ror2"}
TUNG = "tung.tung_tung_tung_sahur"
DPS = dict(field_boss=85, night1=105, night2=145, nightlord=170)
# The lists are the design fallback, not arena assignments.
HK = {
    "field_boss": "paintmaster_sheo lost_kin god_tamer winged_nosk silksong_savage_beastfly silksong_moorwing",
    "night1": ("hornet_sentinel failed_champion watcher_knights white_defender soul_tyrant grey_prince_zote "
               "great_nailsage_sly silksong_widow silksong_last_judge silksong_trobbio silksong_seth"),
    "night2": ("pure_vessel nightmare_king_grimm absolute_radiance sisters_of_battle silksong_cogwork_dancers "
               "silksong_karmelita silksong_grand_mother_silk silksong_lost_lace"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def optional(path):
    return read(path) if path.exists() else {}


def hk_roles():
    roles = {"hk."+key: (role, "design") for role, keys in HK.items() for key in keys.split()}
    folders = {"hk."+p.name for p in (ROOT/"mod/hollow_knight").iterdir() if p.is_dir()}
    require(len(folders) == 25 and folders == roles.keys(), f"HK roster mismatch {folders ^ roles.keys()}")
    assignments = optional(DATA/"daybreak/hk_arenas.json")
    seen = set()
    for kind in ("evergaol", "night"):
        for entry in assignments.get(kind, []):
            # Terraria hosts take their night's HK budget in hk_stream.py
            if not entry.get("ready", True) or entry["boss"].startswith("terraria_"):
                continue
            key = "hk."+entry["boss"]
            role = "field_boss" if kind == "evergaol" else "night"+str(entry["night"])
            require(key in roles and key not in seen and role in BOSSES, f"Invalid HK placement {entry}")
            roles[key] = (role, str(entry["map"]))
            seen.add(key)
    return roles


def manifest_from_plan(plan, rows, keep, remap):
    """Earlier plans omitted night. Common event 90065900 carries it explicitly."""
    npcs = {r["id"]: r for r in rows["rows"] if r["param"] == "NpcParam"}
    sources = defaultdict(list)
    for k, entry in sorted(keep.items()):
        i = entry["npc"]
        for src in {i, remap.get(str(i), i)}:
            sources[src].append(k)
    helpers = {}
    for i, r in sorted(npcs.items()):
        if i//1000000 == 980:
            helpers[sources[r["copy_from"]].pop(0)] = i
    encounters = []
    for m in plan["maps"]:
        night = m.get("night", 0)
        for call in m.get("constructor", []):
            if call["bank"] == 2000 and call["id"] == 6:
                args = base64.b64decode(call["args"])
                if len(args) >= 16 and struct.unpack_from("<i", args, 4)[0] == 90065900:
                    night = struct.unpack_from("<i", args, 12)[0]
        grouped = defaultdict(list)
        for a in m["actors"]:
            if "registry" in a:
                grouped[a["controller_flag"]].append(a)
        for flag, group in grouped.items():
            pays = any(npcs[a["npc"]]["set"].get("rewardItemLot_2", -1) > 0 for a in group)
            if night:
                boss = any(g % 10000 == 5210 for a in group for g in a["groups"])
                category = "night_boss" if boss else "night_wave"
            else:
                category = "poi_boss" if pays or m["map"].startswith("m46") else "native_placement"
            encounters.append(dict(slot=f"{m['map']}/{flag}", map=m["map"], day=night,
                                   category=category, members=group))
    return dict(encounters=encounters, helper_npcs=helpers)


def mask_hits(key):
    """Read only DamageHero components. Silksong player attacks also have damageDealt."""
    world = (ROOT/"mod/hollow_knight"/key[3:]/"world/world.json").read_text(encoding="utf-8-sig")
    decoder = json.JSONDecoder()
    hits = []
    for m in re.finditer(r'"type"\s*:\s*"DamageHero"[^{}]{0,120}?"data"\s*:\s*(?=\{)', world):
        d, _ = decoder.raw_decode(world, m.end())
        masks = (d.get("damageAsset") or {}).get("value", d.get("damageDealt", 1))
        if masks > 0:
            hits.append(180*min(9, masks))
    require(hits, f"No DamageHero components for {key}")
    return hits


def group_plan(plan, manifest, rows):
    """The plan owns actor identities. Join by clone ID, never by list index or model."""
    actors = {}
    for m in plan.get("maps", []):
        for a in m.get("actors", []):
            if "registry" in a:
                require(a["npc"] not in actors, f"Duplicate placement {a['npc']}")
                actors[a["npc"]] = (m, a)
    seen = set()
    for z in manifest.get("encounters", []):
        members = []
        for b in z["members"]:
            m, a = actors[b["npc"]]
            require(m["map"] == z["map"] and a["registry"] == b["registry"] and a["npc"] not in seen,
                    f"Stale encounter manifest {z['slot']}")
            members.append(a)
            seen.add(a["npc"])
        role = None
        run_role = z.get("run_role")
        if run_role in ("wave", "world", "troop", "camp_troop", "camp"):
            pass
        elif run_role in ("night1", "night2") or z["category"] == "night_boss":
            role = "night"+str(m.get("night") or z["day"])
            require(not run_role or run_role == role, f"Night mismatch {z['slot']}")
        elif run_role in ("field", "camp_chief", "evergaol"):
            role = "field_boss"
        elif z["category"] in ("field_boss", "evergaol", "poi_boss", "nightlord"):
            role = "nightlord" if z["category"] == "nightlord" else "field_boss"
        elif z.get("health_bar_mode") == "shared" and "wave" not in z["category"]:
            raise ValueError(f"Unclassified encounter {z['slot']} {z['category']}")
        if role:
            require(role in BOSSES, z["slot"])
            yield z["slot"], role, members
        else:
            for a in members:
                yield z["slot"]+"/"+str(a["npc"]), None, [a]
    require(actors.keys() == seen, f"Unbound plan actors {len(actors.keys()-seen)}")
    clones = {r["id"] for r in rows.get("rows", []) if r["param"] == "NpcParam"}
    helpers = set(manifest.get("helper_npcs", {}).values())
    require(clones == seen | helpers, f"Encounter rows mismatch {clones ^ (seen | helpers)}")


def progression(key, match, ratings, quests):
    p = match.get("formula", {}).get("p")
    if p is not None:
        return p, "scaling formula"
    rating = ratings.get(key, {}).get("progression_rating")
    if rating is not None:
        return (rating-1)/9, "source rating"
    if key.startswith("mhw."):
        quest = quests[key[4:]]["quest"]
        rank, stars = re.match(r"(M?)★(\d+)", quest).groups()
        return ((9 if rank else 0)+int(stars)-1)/14, quest
    return .5, "unrated midpoint"


def role_for(entry, match, fallback=False):
    key = entry["id"]
    if key in HOSTS or key == "minecraft.end_crystal" or entry["role"] in ("support", "summon") or key == "ds1.pinwheel_clone":
        return "helper"
    if fallback and entry["kind"] in ("boss", "miniboss") and key not in ("ror2.voidjailer", "sekiro.long_arm_centipede_giraffe"):
        return "field_boss"
    if (entry["kind"] != "enemy" or match.get("formula", {}).get("tier") in ("elite", "miniboss", "major", "legendary")
            or key.startswith("hd2.") and match["target_hp"] >= 700):
        return "elite"
    return "enemy"


def actor_configs():
    cfg = {}
    for path in (*sorted((ROOT/"bosses").glob("*/*/boss.json")), *sorted((lotf_overlay.BASE/"root/bosses").glob("*/*/boss.json"))):
        try:
            boss = read(path)
        except json.JSONDecodeError:
            continue
        ctl = boss.get("controller", {})
        if boss.get("id","").startswith("mhw.") and (path.parent/"ai.json").exists():
            cfg[boss["id"]] = read(path.parent/"ai.json")["mhw"]
        elif ctl.get("type") in ("minecraft", "valheim", "hd2", "ror2"):
            cfg[boss["id"]] = read(path.parent/ctl["config"])
    return cfg


class Combat:
    """Resolve authored hits, including secondary bullets and the DLL's impact actors."""
    def __init__(self, keep, ours, db, native, prior):
        self.keep = keep
        self.original = ours["NpcParam"]
        self.npc = dict(self.original)
        self.fx = dict(ours["SpEffectParam"])
        self.occupied = set(self.fx) | set(native["SpEffectParam"]) | set(db["SpEffectParam"])
        self.foreign = set(db["NpcParam"]) | set(native["NpcParam"])
        self.fx.update(db["SpEffectParam"])
        for stream in prior:
            for action in ("rows", "edit", "drop"):
                for r in stream.get(action, []):
                    if r["param"] == "SpEffectParam":
                        self.occupied.add(r["id"])
                    if r["param"] != "NpcParam":
                        continue
                    n = r["id"]
                    if action == "drop":
                        self.npc.pop(n, None)
                    elif action == "edit":
                        if n in self.npc:
                            self.npc[n] = {**self.npc[n], **r["set"]}
                    else:
                        source = self.original if r.get("from") == "ours" else self.npc
                        if r["copy_from"] in source:
                            self.npc[n] = {**source[r["copy_from"]], **r.get("set", {})}
        self.attacks = matches.Attacks(ours)
        self.cfg = actor_configs()
        self.mobs = read(DATA/"minecraft_roster.json")["mobs"]
        self.effects, self.edits, self.audit = {}, {}, {}
        self.schemas = {n: reg.schema_for(ROOT, "NR", n, ours.version) for n in ("NpcParam", "SpEffectParam")}
        self.seed = reg.Raw(ours.raw["SpEffectParam"]).by_id[5255][2]
        self.decoded = {}

    def hk_host(self, n, hp):
        """The invisible HK bar host inherits field correction 7740 from Lost Kin."""
        require(n not in self.foreign and n not in self.edits, f"Foreign or duplicate HK host {n}")
        f = self.npc[n]
        fields = {"hp": hp}
        if f["spEffectID3"] == 7740:
            fields["spEffectID3"] = 7700
        require(math.isclose(matches.effective_hp({**f, **fields}, self.fx), hp), f"Unexpected HK rate {n}")
        self.edits[n] = fields

    def hits(self, key, matchup):
        if key in self.audit:
            return self.audit[key]
        f = self.original[self.keep[key]["npc"]]
        variation = f["behaviorVariationId"]
        ids = self.attacks.ids(variation)
        cfg = self.cfg.get(key, {})
        if key.startswith(("valheim.", "minecraft.", "ror2.", "hd2.")):
            # ROR2 hit.strike and MC/VH impacts refer to animation clips, not judges.
            clips = set(cfg.get("impacts", {}).values())
            clips.update(re.findall(r'"(Strike\w+)"', json.dumps(cfg)))
            for host in ("impact", "impact_ror2"):
                judges = {a["judge"] for a in self.mobs[host]["attacks"] if clips.intersection(a["clips"])}
                if judges:
                    host_npc = self.keep["minecraft."+host]["npc"]
                    ids |= self.attacks.ids(self.original[host_npc]["behaviorVariationId"], judges)
        rates = dict.fromkeys(matches.ATTACK_RATES, 1.)
        raw = damage(self.attacks, ids, rates)
        typical = median(raw.values()) if raw else matchup.get("source_damage")
        peak = max(raw.values(), default=typical or 0)
        if key.startswith("hd2."):
            weapon = cfg.get("weapon", {})
            for judge, count in [(20, weapon.get("burst", 1)*weapon.get("pellets", 1)),
                                 (28, cfg.get("rockets", {}).get("salvo", 1))]:
                hits = damage(self.attacks, self.attacks.ids(variation, {judge}), rates)
                peak = max(peak, max(hits.values(), default=0)*max(1, count))
            typical = max(typical or 0, matchup.get("source_damage") or 0)
            peak = max(peak, typical)
        rage = cfg.get("rage", {}).get("speffect")
        boost = max([1.] + [self.fx[rage][k] for k in matches.ATTACK_RATES[:5]]) if rage else 1.
        self.audit[key] = dict(source=typical, peak=peak*boost, rage=boost, attacks=raw)
        return self.audit[key]

    def apply(self, n, hp, multiplier):
        require(n not in self.foreign, f"Refusing to modify native or dependency NPC {n}")
        f = self.npc[n]
        slots = [k for k in SLOTS if 97000000 <= f[k] < 97100000]
        if not slots and n in lotf_overlay.npcs():   # these creatures never had a conversion effect: the last free slot takes it
            slots = [k for k in SLOTS if f[k] <= 0][-1:]
        require(len(slots) == 1, f"Expected one conversion effect on {n}, got {slots}")
        slot, = slots
        rates = matches.effect_rates(f, self.fx, exclude=[f[slot]])
        changes = {}
        if hp is not None:
            changes["hp"] = max(1, round(hp / rates["maxHpRate"]))
        if multiplier is not None:
            ratios = tuple(round(multiplier / rates[k], 9) for k in matches.ATTACK_RATES)
            if ratios not in self.effects:
                effect = 97100000 + len(self.effects)
                require(effect not in self.occupied, f"Effect collision {effect}")
                values = dict(zip(matches.ATTACK_RATES, ratios))
                values.update(effectEndurance=-1., maxHpRate=1., soulRate=1., bGameClearBonus=0)
                values.update({f"vowType{i}": 1 for i in range(16)})
                values.update({"effectTarget"+s: 1 for s in ("Self", "Friend", "Enemy", "Player", "AI", "Live", "Ghost")})
                schema = self.schemas["SpEffectParam"]
                decoded = schema.decode(schema.encode(values, self.seed))
                require(all(math.isclose(decoded[k], v, rel_tol=1e-6) for k, v in values.items()), effect)
                self.decoded[effect] = decoded
                self.effects[ratios] = {"param": "SpEffectParam", "id": effect, "copy_from": 5255, "from": "ours", "set": values}
            changes[slot] = self.effects[ratios]["id"]
        schema = self.schemas["NpcParam"]
        check = schema.decode(schema.encode(changes, bytes(schema.size)))
        require(all(check[k] == v for k, v in changes.items()), n)
        if changes:
            require(self.edits.setdefault(n, changes) == changes, f"Conflicting clone {n}")
        if multiplier is not None:
            decoded = self.decoded[changes[slot]]
            for k in matches.ATTACK_RATES:
                require(math.isclose(decoded[k]*rates[k], multiplier, rel_tol=1e-5), (n, k, multiplier))
        return (changes.get("hp", f["hp"])*rates["maxHpRate"], changes.get(slot, f[slot]))


def budget(samples, role, p):
    # Interpolate within the central 80% of the empirical distribution.
    hp = sorted(s["hp"] for s in samples[role])
    require(0 <= p <= 1, p)
    x = (.1 + .8*p)*(len(hp)-1)
    return round(hp[int(x)] + (x-int(x))*(hp[math.ceil(x)]-hp[int(x)]))


def build():
    dependencies = [DATA/"daybreak/content.json", DATA/"daybreak/hk_arenas.json", HK_MANIFEST,
                    WORK/"encounters/plan.json", WORK/"encounters"/MANIFEST, WORK/"chr/remap.json",
                    *(WORK/s/"rows.json" for s in ("chr", "weapons", "lotf", "encounters", "hk")), WORK/"lotf/catalog.json"]
    def fingerprint():
        return {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in dependencies if p.exists()}
    inputs = fingerprint()
    selection = read(DATA/"daybreak/content.json")
    content = [*selection["keep"], *lotf_overlay.kept()]
    keep = {r["id"]: r for r in content}
    require(len(keep) == len(content), "Duplicate kept identity")
    runtime = read(DATA/"scaling_runtime.json")
    old = runtime["matchups"]
    old.update(lotf_overlay.matchups())
    policy = read(DATA/"scaling.json")["hp_formula"]
    fights = read(DATA/"scaling_fights.json")
    ratings = read(DATA/"poopreign/difficulty_ratings.json")["entries"]
    quests = read(DATA/"mhw_quest_hp.json")["monsters"]
    hk = hk_roles()
    plan = optional(WORK/"encounters/plan.json")
    manifest = optional(WORK/"encounters"/MANIFEST)
    prior = [optional(WORK/s/"rows.json") for s in ("chr", "weapons", "encounters", "hk")]   # the lotf rows are in our tables, see lotf_overlay.add_rows
    moved = optional(WORK/"chr/remap.json")
    remap = moved.get("npc", {})
    plan_only = bool(plan and not manifest)
    if plan_only:
        manifest = manifest_from_plan(plan, prior[2], keep, remap)
    groups = list(group_plan(plan, manifest, prior[2]))
    effects = moved.get("params", {}).get("SpEffectParam", {})
    runtime["effects"] = [effects.get(str(i), i) for i in runtime["effects"]]
    samples, players, native = vanilla(policy)
    ours = Tables(ROOT/"mod")
    lotf_overlay.add_rows(ours)
    combat = Combat(keep, ours, Tables(reg.DB), native, prior)
    med = {role: median(s["guarded"] for s in group if s["guarded"]) for role, group in samples.items()}
    # Raw attack power against raw attack power (lead, 2026-12-23): the engine takes the player's defense off both, so a cap at the
    # player's HP made imports hit for a third of vanilla. Ceiling = upper quartile of the vanilla fights' hardest hits.
    # `med` / players' cap stay for Hollow Knight masks only: they take HP directly.
    for role, group in samples.items():
        peaks = sorted(max(max(a["attacks"].values()) for a in s["actors"] if a["attacks"]) for s in group if any(a["attacks"] for a in s["actors"]))
        players[role].update(raw=median(s["hit"] for s in group if s["hit"]), raw_ceiling=peaks[int(len(peaks)*.75)])
    print("raw targets", {r: (round(p["raw"], 1), round(p["raw_ceiling"], 1)) for r, p in players.items()})
    meta = {k: progression(k, old[k], ratings, quests) for k in keep.keys() | hk.keys()}
    placed = defaultdict(list)
    summary = []
    by_npc = {}
    for k, v in keep.items():
        by_npc.setdefault(v["npc"], k)

    def power(key, role):
        if key in HOSTS:
            return dict(attack_multiplier=1., typical_hit=None, peak_hit=None)
        stats = combat.hits(key, old[key])
        aim = players[role]["raw"]
        source, peak = stats["source"], stats["peak"]
        if not source:
            require(key in (TUNG, "encounter.tung_guest", "ds3.lothric"), f"Missing attacks {key}")
            return dict(attack_multiplier=1., typical_hit=None, peak_hit=None)
        factor = min(aim/source, players[role]["raw_ceiling"]/peak)
        return dict(attack_multiplier=round(factor, 9), typical_hit=round(source*factor, 2),
                    peak_hit=round(peak*factor, 2), capped=factor < aim/source)

    def allocate(slot, role, members, fallback=False):
        keys = [a["registry"] for a in members]
        first = keys[0]
        role = role or role_for(keep[first], old[first], fallback)
        base_role = "enemy" if role == "helper" else role
        roots = {}
        for key, member in zip(keys, members):
            roots.setdefault(member.get("root", 0), key)
        p = sum(meta[k][0] for k in roots.values()) / len(roots)
        basis = ", ".join(f"{k} {meta[k][1]}" for k in roots.values())
        target = budget(samples, base_role, p)
        if role == "helper":
            target = max(1, round(min(old[first]["target_hp"], target)))
        # Each independent root earns its own share of ONE placement budget.
        # Weight bodies by the existing source split. Fraction is the amount of
        # a maximum actually fought, including threshold and carried handoffs.
        parts = []
        for key, a in zip(keys, members):
            match = old[key]
            phase = match.get("phase", {})
            fraction = phase.get("fraction", 1.)
            root = roots[a.get("root", 0)]
            composition = fights["compositions"].get(root, {}).get("members", {})
            weight = composition.get(key, phase.get("hp", match["target_hp"]))
            if key != root and (keep[key]["role"] == "support" or key in policy["follow_parent"]):
                fraction = 0.
                weight = old[root]["target_hp"] * min(1., match["target_hp"]/old[root]["target_hp"])
            parts.append((key, a, weight, fraction))
        totals = defaultdict(float)
        for _, a, weight, fraction in parts:
            totals[a.get("root", 0)] += weight*fraction
        require(all(v > 0 for v in totals.values()), slot)
        shares = {idx: 1+meta[k][0] for idx, k in roots.items()}
        results = []
        for key, a, weight, fraction in parts:
            n = a.get("npc")
            idx = a.get("root", 0)
            actor = max(1, round(target*shares[idx]/sum(shares.values())*weight/totals[idx]))
            role_key = "helper" if not fraction else role
            packet = power(key, base_role)
            if n is not None:
                actor, effect = combat.apply(n, actor, packet["attack_multiplier"] if packet["typical_hit"] else None)
                packet.update(npc=n, attack_effect=effect)
            results.append(dict(registry=key, slot=slot, role=role_key, actor_hp=round(actor, 4),
                                fraction=fraction, basis=basis, progression=round(p, 6), **packet))
        effective = round(sum(r["actor_hp"]*r["fraction"] for r in results), 3)
        for r in results:
            r["fight_hp"] = effective
            placed[r["registry"]].append(r)
        hits = [r["typical_hit"] for r in results if r["typical_hit"] and r["fraction"]]
        summary.append(dict(slot=slot, role=role, keys=keys, hp=effective, hit=median(hits) if hits else None,
                            fallback=fallback, actors=results))

    stale = set()
    dropped = {r["id"] for r in selection["drop"]}
    assigned = set()
    for slot, role, members in groups:
        stale.update(a["registry"] for a in members if a["registry"] in dropped)
        members = [a for a in members if a["registry"] not in dropped]
        if members:
            assigned.update(a["npc"] for a in members)
            allocate(slot, role, members)
    # For kept actors without placements, reconstruct phase/composition groups,
    # excluding aliases of the same underlying row and optional summons.
    remaining = keep.keys()-placed.keys()
    for key in sorted(remaining):
        if key in placed or by_npc[keep[key]["npc"]] != key:
            continue
        root = old[key].get("phase", {}).get("fight", key)
        if root not in remaining or keep[key]["role"] == "support":
            root = key
        pool = [root] + sorted(k for k in remaining if k != root and k not in placed
                               and by_npc[keep[k]["npc"]] == k and keep[k]["role"] != "support"
                               and old[k].get("phase", {}).get("fight") == root)
        allocate("fallback/"+root, None, [dict(registry=k) for k in pool], True)
    for key, entry in keep.items():
        if key not in placed:
            canonical = by_npc[entry["npc"]]
            require(canonical in placed, f"No source for alias {key}")
            placed[key].append({**placed[canonical][0], "registry": key, "slot": "alias/"+canonical, "npc": None})

    hosts = {"hk."+h["boss"]: h for h in optional(HK_MANIFEST).get("hosts", []) if "terraria" not in h}
    require(hosts.keys() <= hk.keys(), "Unknown HK actor")
    for key, (role, location) in sorted(hk.items()):
        p, why = meta[key]
        hp = budget(samples, role, p)
        source_hp = fights["hollow_knight_source_hp"][key]
        match = old[key]
        hits = mask_hits(key)
        # Direct mask loss bypasses engine defense and area effects. The legacy
        # hazard proxy is a separate native attack and keeps the area allowance.
        mult = min(med[role]/median(hits), players[role]["cap"]/max(hits))
        require(.25 <= mult <= 4, f"Outside HK DLL clamp {key}")
        hit = round(mult*median(hits))
        combat.audit[key] = dict(source=median(hits), peak=max(hits), mask_hits=hits)
        n = match["hazard_npc"]
        _, effect = combat.apply(n, None, players[role]["raw"]/match["source_damage"])
        match["source_damage"] = median(hits)
        r = dict(registry=key, slot="hk/"+location+"/"+key, role=role, fight_hp=hp, actor_hp=hp, fraction=1.,
                 progression=round(p, 6), basis=f"{location}, {why}, shared source HP {source_hp}",
                 attack_multiplier=round(mult, 9), attack_effect=effect, typical_hit=round(hit, 2),
                 peak_hit=round(max(hits)*mult), hazard_npc=n, native_per_source_hp=hp/source_hp)
        if key in hosts and location != "design":
            host = hosts[key]
            require(role == ("night"+str(host["night"]) if host.get("night") else "field_boss"), host)
            combat.hk_host(host["npc"], hp)
            r["host_npc"] = host["npc"]
        placed[key].append(r)
        summary.append(dict(slot=r["slot"], role=role, keys=[key], hp=hp, hit=hit, fallback=location=="design", actors=[r]))

    targets = {}
    for key, entries in sorted(placed.items()):
        # Prefer a real boss placement to a troop or optional helper instance.
        primary = min(entries, key=lambda r: (r["role"] not in BOSSES, r["role"] == "helper", r["slot"]))
        targets[key] = {**primary, "placements": [a for a in entries if a.get("npc") or a.get("hazard_npc")]}
    require(targets.keys() == keep.keys() | hk.keys(), "Missing or extra targets")
    # Helpers and registry rows may be used by reinforcements without an arena
    # clone. Shared aliases get a single base edit. Never edit an old moved ID.
    base = {}
    for original in by_npc:
        n = remap.get(str(original), original)
        alternatives = [k for k in keep if keep[k]["npc"] == original]
        base[min(alternatives, key=lambda k: (targets[k]["role"] == "helper",
                                              not targets[k]["placements"]))] = n
    for k, n in manifest.get("helper_npcs", {}).items():
        base["helper/"+k] = n
    for label, n in base.items():
        key = label.removeprefix("helper/")
        r = targets[key]
        if key in HOSTS:
            continue
        _, effect = combat.apply(n, r["actor_hp"], r["attack_multiplier"] if r["typical_hit"] else None)
        if not label.startswith("helper/"):
            for alias, entry in keep.items():
                if entry["npc"] == keep[key]["npc"]:
                    targets[alias].update(base_npc=n, base_effect=effect)
    changes = dict(rows=list(combat.effects.values()),
                   edit=[dict(param="NpcParam", id=i, set=v) for i, v in sorted(combat.edits.items())], drop=[])
    runtime["effects"] = sorted(set(runtime["effects"]) | {r["id"] for r in changes["rows"]})
    runtime["daybreak"] = dict(placements={str(r["npc"]): r for t in targets.values()
                                          for r in t["placements"] if r.get("npc")}, players=players)
    require(assigned == set(map(int, runtime["daybreak"]["placements"])), "Missing placement targets")
    require(assigned <= combat.edits.keys(), "Missing placement edits")
    for key, r in targets.items():
        m = old[key]
        m.update(target_hp=r["actor_hp"], attack_multiplier=r["attack_multiplier"], native_damage=med.get(r["role"]),
                 formula=dict(policy="Daybreak placement", p=r["progression"], tier=r["role"], fight_hp=r["fight_hp"],
                              new_hp=r["actor_hp"]))
        if m.get("phase"):
            m["phase"].update(fight_hp=r["fight_hp"], hp=r["actor_hp"])
        if key in hk:
            m.update(native_per_source_hp=r["native_per_source_hp"], source_fight_hp=fights["hollow_knight_source_hp"][key])
    # scaling.cpp consumes the ID list. Keep audit records in sync for base rows.
    records = []
    for record in runtime["records"]:
        key = record["registry"]
        if key not in keep:
            continue
        n = remap.get(str(record["npc"]), record["npc"])
        if n in combat.edits:
            fields = combat.edits[n]
            effect = next((v for k, v in fields.items() if k in SLOTS), record["attack_effect"])
            rec = next((r for r in changes["rows"] if r["id"] == effect), None)
            if rec:
                record.update(attack_ratios={k: rec["set"][k] for k in matches.ATTACK_RATES})
            record.update(npc=n, attack_effect=effect, base_hp=fields["hp"], target_effective_hp=targets[key]["actor_hp"],
                          matchup=old[key], evidence="Daybreak primary placement")
        records.append(record)
    runtime.update(records=records, matchups={k: old[k] for k in targets})
    validate(summary, samples, targets, keep, players, hk)
    report = describe(summary, samples, players, targets, changes, native.version)
    if plan_only:
        report = report.replace("Offline staging only.", "Manifest unavailable. Used plan actor groups, reward rows and 90065900. "
                                "Rerun after the manifest is restored.\n\nOffline staging only.")
    if stale:
        warning = "Rebuild encounters before assembly. Ignored dropped actors in stale plan: " + ", ".join(sorted(stale))
        print(warning)
        report = report.replace("Offline staging only.", "**"+warning+"**\n\nOffline staging only.")
    # The TUNG controller defaults to replacing the boss on the very first hit.
    boss_path = Path("bosses/TUNG/TungTungTungSahur/boss.json")
    outputs = {
        TARGETS: dict(targets=targets),
        OUT/"rows.json": changes,
        OUT/"root/data/scaling_runtime.json": runtime,
        OUT/"vanilla.json": dict(version=native.version, samples=samples, players=players),
        OUT/"audit.json": dict(inputs=inputs, stale_drops=sorted(stale), fights=summary, source=combat.audit),
        OUT/"REPORT.md": report,
    }
    if TUNG in keep:
        outputs[OUT/"root"/boss_path] = {**read(ROOT/boss_path), "tung_replace_on_hit": False}
    require(inputs == fingerprint(), "Another stream changed during calculation. Rerun balance_stream.py")
    publish(outputs)


def validate(summary, samples, targets, keep, players, hk):
    global_hp = [s["hp"] for role in BOSSES for s in samples[role]]
    ordinary = defaultdict(float)
    for s in summary:
        if s["role"] in ("enemy", "elite"):
            for k in s["keys"]:
                game = keep[k]["game"]
                ordinary[game] = max(ordinary[game], s["hp"])
    for s in summary:
        role, hp = s["role"], s["hp"]
        if role in BOSSES:
            band = [x["hp"] for x in samples[role]]
            require(min(global_hp) <= hp <= max(global_hp) and min(band) <= hp <= max(band), f"Out of band {s['slot']} {hp}")
            for k in s["keys"]:
                if k not in hk:
                    require(hp > ordinary[keep[k]["game"]], f"Below strongest ordinary enemy {s['slot']} {k}")
        for a in s["actors"]:
            require(a["actor_hp"] > (1 if role in BOSSES and a["fraction"] else 0)
                    and a["attack_multiplier"] > 0 and a["registry"] in targets, a)
            limit = players.get(role, players["enemy"])["cap" if a["registry"] in hk else "raw_ceiling"]
            require((a["peak_hit"] or 0) <= limit+.02, a)
        require(abs(hp - sum(a["actor_hp"]*a["fraction"] for a in s["actors"])) < .01, s["slot"])
    bosses = sorted((s for s in summary if s["role"] in BOSSES), key=lambda s: s["hp"])
    for label, entries in (("Lowest", bosses[:10]), ("Highest", bosses[-10:][::-1])):
        print(label, "10 boss fights")
        for r in entries:
            print(f'{r["hp"]:9.1f} {r["role"]:12} {r["slot"]} {", ".join(r["keys"])}')


def describe(summary, samples, players, targets, changes, version):
    def stats(rows, k):
        v = [s[k] for s in rows if s[k]]
        return " / ".join(f"{n:.1f}" for n in (min(v), median(v), max(v))) if v else "—"

    lines = ["# Daybreak balance", "", "## 2026-12-23 (Codex)", "",
             f"Offline staging only. {len(targets)} targets, {len(changes['edit'])} NPC edits, {len(changes['rows'])} private attack effects. "
             "Merge balance after chr, weapons, encounters and hk. Copy root overrides last. Rebuild after placement changes.",
             "", "## Effective fight HP and typical raw hit", "",
             "Values are minimum / median / maximum. Counts include design fallbacks, exclude helper identities and count each placement once.",
             "", "|Role|Vanilla n|Vanilla HP|Addon n|Addon HP|Vanilla hit|Vanilla with cap|Addon hit|Solo level / HP|",
             "|---|---:|---|---:|---|---|---|---|---|"]
    for role, group in samples.items():
        ours = [s for s in summary if s["role"] == role]
        p = players[role]
        lines.append(f"|{role}|{len(group)}|{stats(group,'hp')}|{len(ours)}|{stats(ours,'hp')}|"
                     f"{stats(group,'hit')}|{stats(group,'guarded')}|{stats(ours,'hit')}|{p['level']} / {p['hp']}|")
    boss_hp = [s["hp"] for role in BOSSES for s in samples[role]]
    placed = sum(len(t["placements"]) for k, t in targets.items() if not k.startswith("hk."))
    lines += ["", "## Build checks", "",
              f"- Passed range, strongest ordinary enemy, actor fraction, damage ceiling and target checks. "
              f"Vanilla fight limits {min(boss_hp):.1f} to {max(boss_hp):.1f} effective HP.",
              f"- {placed} encounter clones, {sum('host_npc' in t for t in targets.values())} ready HK hosts. "
              "Unready HK entries receive design targets only. All generated rate and NPC fields passed PARAM encoding.",
              "- Regenerate with `tools/.venv/Scripts/python.exe -B tools/daybreak/balance_stream.py`. "
              "Check the in-memory merge with `tools/.venv/Scripts/python.exe -B tools/daybreak/balance_check.py`.",
              "", "## Method and limits", "",
              f"- Original Steam regulation {version}, original MSB and EMEVD inventory only for vanilla. "
              "vanilla.json gives each row, contributing effect IDs, rates and attack IDs. NpcParam.hp × permanent maxHpRate product "
              "uses the scaling library’s reference exclusions for day, clear, party and depth. No runtime bonuses included.",
              "- One combat row nearest median HP per camp model and correction tier (7700–7729 ordinary, 7730–7749 elite). "
              "Field reward actors and evergaol event 90045002 groups use separate variations. Night layouts cross-check 90065900. "
              "Count independent bars, excluding opening waves, optional reinforcements, mounts, tails, effects and duplicate forms. "
              "Nightlords use scaling.json native pools checked against MSBs. Balancers use seven bodies.",
              "- Night entity 0800 is the primary. Added bodies are the second cavalry rider, the 5200 pair, all four 5202 "
              "bars, 5203 and 5213 demon pairs, King of the Storm and rider, Godskin duo, and the 4925 pair. "
              "Omit 5213 entity 0820 (90065215/16 auxiliary), and the conditional 4929 helper (90065041).",
              "- Source progression maps linearly to role percentiles 10–90. Source phase fractions and composition weights split a single budget. "
              "Support actors spend zero. Multiple independent roots use 1 + progression for relative weights. "
              "Quest stars fill missing MHW progression, with Master Rank after high rank. All other unrated actors use midpoint. "
              "Fallback bosses use field budgets until placed. Placement NPCs are authoritative over the primary target.",
              "- Hits are medians of positive five-channel AtkParam_Npc sums reached via behavior, bullets and child bullets. "
              "Median across bodies, no frequency weighting. audit.json lists source rows. Include configured impact clips and HD2 bursts. "
              "The DLL reads scaling_runtime.effects to copy effects to impact hosts. Rates replace the old conversion exactly once.",
              "- HeroStatusParam 10000–100003 minimum Vigor interpolated at the assumed levels, CalcCorrectGraph 100. "
              "Imports target the uncapped vanilla role median of raw attack power; their hardest hit is capped at the upper quartile of vanilla fight peaks. The 95% HP cap ('Vanilla with cap') now only guards Hollow Knight, whose hits bypass defense: "
              "actor for comparison and target the resulting role median. The raw vanilla column stays uncapped. MHW peaks include "
              "the rage SpEffect from ai.json. Defense, status, combos, day/depth/party and Daybreak modifiers remain unverified.",
              "- No deliberate lethal signature exceptions. TUNG has no attack row. Its staged boss.json disables replacement on hit. "
              "tung_ai.cpp still sets player HP to zero after the jumpscare and despawns TUNG. Lead must change that path for addon bosses. "
              "Lothric has no independent damaging attack row.",
              "- HK native_per_source_hp converts the whole source fight. Ready host clones replace Lost Kin’s 1.58× inherited "
              "7740 with 7700 to keep the bar at the budget. The addon branch of hollow_knight.cpp reads attack_multiplier "
              "for hits and pits. Fit the median positive DamageHero value from each world at 180 HP per mask, bound the maximum "
              "against full HP without area correction, and check the DLL clamp. Dynamic FSM changes are unverified. No gameplay run.",
              "", "## Boss estimates", "",
              "Assumed solo sustained DPS in base HP units is 85 field, 105 Night 1, 145 Night 2 and 170 Nightlord. "
              "Seconds exclude staging, invulnerability and regeneration. Design entries are budgets only.",
              "", "|Slot|Role|Participants|Total HP|Solo seconds|", "|---|---|---|---:|---:|"]
    for s in sorted(summary, key=lambda r: (r["role"], r["hp"])):
        if s["role"] in BOSSES:
            lines.append(f"|{s['slot']}|{s['role']}|{', '.join(s['keys'])}|{s['hp']:.1f}|{s['hp']/DPS[s['role']]:.1f}|")
    lines += ["", "## Reference rows", "", "|Role|Map|NPCs|Evidence|HP|Hit|", "|---|---|---|---|---:|---:|"]
    for role, group in samples.items():
        for s in group:
            ns = ", ".join(str(a["npc"]) for a in s["actors"])
            lines.append(f"|{role}|{s['site']}|{ns}|{s['basis']}|{s['hp']:.1f}|{s['hit'] or 0:.1f}|")
    return "\n".join(lines)+"\n"


def publish(outputs):
    staged = {}
    for path, data in outputs.items():
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = OUT/(path.name+".new")
        tmp.write_text(data if isinstance(data, str) else json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False)+"\n",
                       encoding="utf-8")
        staged[path] = tmp
    for path, tmp in staged.items():
        tmp.replace(path)


if __name__ == "__main__":
    build()

