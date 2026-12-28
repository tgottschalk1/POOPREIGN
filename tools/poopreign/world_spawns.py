"""Daytime site themes, reviewed roles and explicit vanilla/deferred scope.

Selection is baked per seed, just like the native compiler. Native variations
and enemy positions remain owned by the game; a theme is shared across a site's
guards, leaders and all of its mutually exclusive variations.
"""
from copy import deepcopy
import math

import difficulty
import universal_pools
import poi_leaders
import placement_rules

POLICY = difficulty.ROOT / "data/poopreign/world_spawns.json"
GROUPS = difficulty.ROOT / "data/poopreign/poi_groups.json"
CHOICES = difficulty.ROOT / "data/poopreign/poi_group_choices.json"
REVIEW = difficulty.ROOT / "data/poopreign/encounter_rework.json"


class WorldSpawns:
    def __init__(self, policy, groups, choices, review):
        if policy.get("schema") != 1 or policy.get("shifting_earth") != "vanilla":
            raise ValueError("Unknown daytime spawning policy/scope")
        self.policy, self.groups, self.choices, self.review = policy, groups, choices, review
        self.leader_policy = poi_leaders.policy()
        self.placement_rules = placement_rules.load()
        self.castle_counts = {}
        for key in ("vanilla_site_weight", "theme_weight"):
            value = policy[key]
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
                raise ValueError("Site weights must be finite and positive")
        for theme in policy["castle_themes"]:
            weights = theme.get("member_weights", {})
            if set(weights) - set(theme["enemy_ids"]):
                raise ValueError("Castle weight names an enemy outside its theme")
            if any(isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w <= 0
                   for w in weights.values()):
                raise ValueError("Castle member weights must be finite and positive")
        if not 1 <= policy["normal_field_min_rating"] < policy["elite_field_min_rating"] <= policy["elite_field_max_rating"] <= 10:
            raise ValueError("Invalid field boss rating split")
        self.roles = {}
        for row in review.values():
            if row.get("selection_alias_of"):
                continue
            for id_ in row["source_registry_ids"]:
                self.roles.setdefault(id_, set()).update(row["roles"])
        self.held = []
        self.sites = {}

    @classmethod
    def load(cls):
        # Read yellow workbook decisions without rewriting the owner's workbook.
        import poi_group_workbook
        choices = poi_group_workbook.load_workbook_choices(poi_group_workbook.WORKBOOK)
        data = poi_group_workbook.build(choices)
        return cls(universal_pools.read(POLICY), data["groups"], choices,
                   universal_pools.read(REVIEW)["review"]["resolved_choices"])

    def apply_roles(self, entries, definitions):
        """Review choices outrank old kind/rating roles, including blank imports."""
        # Review rows can name a public encounter alias while the universal
        # pool correctly keeps only its canonical source identity (Serpent).
        # Transfer the accepted role to that identity before filtering pools.
        for id_, roles in list(self.roles.items()):
            target, seen = id_, set()
            while target not in seen and definitions.get(target, {}).get("equivalent_to"):
                seen.add(target)
                target = definitions[target]["equivalent_to"]
            if target != id_ and target not in seen:
                self.roles.setdefault(target, set()).update(roles)
        result = []
        for source in entries:
            e = deepcopy(source)
            id_ = e.get("canonical_registry")
            if not id_:
                result.append(e)
                continue
            d = definitions[id_]
            roles = self.roles.get(id_, set())
            e["reviewed_roles"] = sorted(roles)
            if "enemy" in roles or d.get("kind") == "enemy" and not roles:
                e.update(pools=["enemy", "poi", "roaming"], health_bar="", world_enemy=True)
            elif d.get("native_assets") and d.get("kind") == "enemy" and roles <= {"preserve_vanilla"}:
                e.update(pools=["enemy", "poi", "roaming"], health_bar="", world_enemy=True)
            else:
                e["pools"] = ["boss", *[r for r in ("field_boss", "poi_boss") if r in roles]]
                # The complete original site is a vanilla alternative. Blank
                # native Night bosses do not become random daytime bosses.
                if "preserve_vanilla" in roles:
                    e["preserve_vanilla"] = True
            result.append(e)
        # Chained Ogre is approved as an Ashina castle guard AND a POI leader.
        # Keep the exception local, preserving its POI role and original stats.
        for theme in self.policy["castle_themes"]:
            for id_ in theme["enemy_ids"]:
                e = next((x for x in result if x.get("canonical_registry") == id_), None)
                if e and "enemy" not in e["pools"]:
                    guard = deepcopy(e)
                    guard.update(id="castle_guard." + id_, pools=["enemy", "poi", "roaming"],
                                 health_bar="", world_enemy=True, castle_only=True)
                    if not any(x["id"] == guard["id"] for x in result):
                        result.append(guard)
        leaders = poi_leaders.entries(result, definitions, self.leader_policy)
        assigned_sources = {r["source_authored"] for r in self.leader_policy["groups"].values() if r.get("source_authored")}
        result = [e for e in result if e.get("authored_source") not in assigned_sources]
        return result + leaders

    def is_castle(self, compiler, map_name, parts):
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        return piece in self.policy["castle_piece_ids"] or any(
            compiler.spawn_policy.location(map_name, [p]) == "central_castle" for p in parts)

    def field_band(self, compiler, map_name, parts):
        location = compiler.spawn_policy.location(map_name, parts, boss=True)
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        elite = (self.is_castle(compiler, map_name, parts) or piece in self.policy["castle_boss_piece_ids"]
                 or location in ("elite_field_boss", "hard_area_boss"))
        return ("elite_field_boss", [self.policy["elite_field_min_rating"], self.policy["elite_field_max_rating"]]) if elite else (
            "field_boss", [self.policy["normal_field_min_rating"], self.policy["elite_field_min_rating"]])

    def field_candidates(self, compiler, entries, map_name, parts):
        location, band = self.field_band(compiler, map_name, parts)
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        castle = self.is_castle(compiler, map_name, parts) or piece in self.policy["castle_boss_piece_ids"]
        return [e for e in entries if "field_boss" in e.get("reviewed_roles", [])
                and (not e.get("castle_only_field_boss") or castle)
                and band[0] <= e["difficulty"] <= band[1]
                and (location == "elite_field_boss" or e["difficulty"] < band[1])]

    def site_key(self, compiler, map_name, parts):
        piece=int(map_name[1:3])*100+int(map_name[4:6])
        if self.is_castle(compiler, map_name, parts) or piece in self.policy["castle_boss_piece_ids"]:
            # The three castle layouts and the fixed world-tile guards share
            # one roll, so the game's layout lottery cannot mix guard themes.
            return "central_castle"
        if map_name.startswith("m60_"):
            p = parts[0]["Position"]
            return f"{map_name}/field/{math.floor(p['X']/60)}/{math.floor(p['Z']/60)}"
        return map_name

    def deferred(self, compiler, map_name, part):
        if map_name == "m19_00_00_00":
            return "existing Nightlord deferred"
        label = compiler.spawn_policy.map_names.get(map_name, "").lower()
        if "night boss" in label:
            return "existing Night boss deferred"
        if placement_rules.site_type(map_name) == "Flask church":
            return "original Flask church grace and altar retained"
        # Changed-world maps can retain another world's entity namespaces.
        # Do not infer their scope from those IDs or coarse geographic boxes.
        # Preserve the complete authored variant, including DLC world variants.
        if map_name.startswith("m60_") and int(map_name.split("_")[-1]) // 10:
            return "changed-world/Shifting Earth variant retained vanilla"
        if "rotted" in label and not map_name.startswith("m60_"):
            return "Shifting Earth retained vanilla"
        if compiler.spawn_policy.location(map_name, [part]) == "shifting_earth":
            return "Shifting Earth retained vanilla"
        return ""

    @staticmethod
    def ordinary_entry(entries, id_):
        return next((e for e in entries if e.get("canonical_registry") == id_ and "enemy" in e["pools"]), None)

    def choose_site(self, compiler, map_name, parts, boss_slots):
        """Admit a theme only if every original slot has a compatible member."""
        key = self.site_key(compiler, map_name, parts)
        if key in self.sites:
            return self.sites[key]
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        castle = key == "central_castle" or piece in self.policy["castle_boss_piece_ids"]
        field = (map_name.startswith("m60_") or int(map_name[1:3]) == 46) and not castle
        options = [dict(id="vanilla", name="Original vanilla composition", vanilla=True,
                        enemy_entries=[], boss_entries=[], weight=self.policy["vanilla_site_weight"])]
        themes = self.policy["castle_themes"] if castle else self.groups
        used = {site["id"] for site in self.sites.values()} if self.policy.get("unique_imported_themes") else set()
        area = int(map_name[1:3])
        for theme in themes:
            if theme["id"] in used:
                continue
            if not placement_rules.allowed(self.placement_rules,theme["id"],map_name,castle):
                continue
            if not castle:
                if theme.get("leader_scope") == "castle_only":
                    continue
                choice = self.choices.get(theme["id"], {})
                placement = "boss_poi" if theme["boss_options"] else choice.get("placement", "")
                if placement not in ("boss_poi", "bossless_encampment"):
                    self.held.append(dict(site=key, theme=theme["id"], reason="awaiting owner boss-or-bossless choice"))
                    continue
                # A bossless choice cannot erase native reward/completion
                # contracts. Such themes are eligible at genuine bossless sites.
                if placement == "bossless_encampment" and boss_slots:
                    continue
                if placement == "boss_poi" and not boss_slots and not field:
                    continue
            enemy_entries = [e for id_ in theme["enemy_ids"]
                             if (e := self.ordinary_entry(compiler.actor_entries, id_))]
            enemy_entries = [e for e in enemy_entries if compiler.single_script_safe(e, area)]
            boss_entries = []
            if not castle:
                for boss in theme["boss_options"]:
                    reason = ("; ".join(boss["blockers"]) if not boss["roster_available"] else
                              self.policy.get("poi_variant_holds", {}).get(boss["id"], ""))
                    if reason:
                        self.held.append(dict(site=key, theme=theme["id"], registry=boss["id"], reason=reason))
                        continue
                    if boss["id"].startswith("poi_leader."):
                        boss_entries += [e for e in compiler.actor_entries if e["id"] == boss["id"]]
                    else:
                        ids = set(self.review[boss["id"]]["source_registry_ids"])
                        boss_entries += [e for e in compiler.actor_entries if e.get("canonical_registry") in ids
                                         and "poi_boss" in e.get("reviewed_roles", [])]
                if boss_slots and not field and not all(any(compiler.compatible(e, slot, True, "poi_boss", area)
                                              for e in boss_entries) for slot in boss_slots):
                    continue
            guards = [p for p in parts if not compiler.is_boss_part(p)
                      and not any(p in slot for slot in boss_slots)]
            if not enemy_entries or not all(any(compiler.compatible(e, [p], False, "camp", area)
                                               for e in enemy_entries) for p in guards):
                continue
            options.append(dict(id=theme["id"], name=theme.get("name", theme.get("area")), vanilla=False,
                                enemy_entries=enemy_entries, boss_entries=boss_entries,
                                # optional per-theme weight (2026-11-16: new DS1 themes boosted so they appear)
                                weight=self.policy.get("theme_weight_overrides", {}).get(theme["id"], self.policy["theme_weight"])))
        selected = compiler.rng("world-site:" + key).choices(options, weights=[x["weight"] for x in options], k=1)[0]
        selected = dict(selected, site=key, options=[x["id"] for x in options], castle=castle, field=field)
        self.sites[key] = selected
        return selected

    def castle_slot_role(self, parts):
        models={p.get("ModelName") for p in parts}
        if models & set(self.policy.get("castle_heavy_models",[])):return "heavy"
        if models & set(self.policy.get("castle_knight_models",[])):return "knight"
        return "common"

    def castle_theme(self, site):
        return next((t for t in self.policy["castle_themes"] if t["id"]==site["id"]),None)

    def retain_native_castle_guard(self, site, parts):
        theme=self.castle_theme(site)
        return bool(site["castle"] and not site["vanilla"] and theme and theme.get("slot_rosters") is not None
                    and not theme["slot_rosters"][self.castle_slot_role(parts)])

    def draw(self, compiler, entries, parts, key, map_name, boss=False, inplace=False):
        area = int(map_name[1:3])
        site = self.sites.get(self.site_key(compiler, map_name, parts))
        if not boss:
            if site and not site["vanilla"]:
                allowed = {e["id"] for e in site["enemy_entries"]}
                entries = [e for e in entries if e["id"] in allowed]
                if site["castle"]:
                    theme=self.castle_theme(site)
                    if theme and theme.get("slot_rosters"):
                        roles=theme["slot_rosters"][self.castle_slot_role(parts)]
                        entries=[e for e in entries if e.get("canonical_registry") in roles]
                        cap_key=(getattr(compiler,"seed",0),site["id"],map_name,parts[0]["EntityData"]["Variation"])
                        counts=self.castle_counts.setdefault(cap_key,{})
                        entries=[e for e in entries if counts.get(e.get("canonical_registry"),0)<theme.get("max_per_layout",{}).get(e.get("canonical_registry"),float("inf"))]
            else:
                entries = [e for e in entries if e.get("world_enemy") and not e.get("castle_only")]
        elif site and not site["castle"] and not site["field"] and not site["vanilla"]:
            allowed = {e["id"] for e in site["boss_entries"]}
            entries = [e for e in entries if e["id"] in allowed]
        else:
            entries = self.field_candidates(compiler, entries, map_name, parts)
            if site and site["castle"]:
                theme=self.castle_theme(site)
                recipe=theme.get("leader_recipe_id") if theme else None
                if recipe:
                    entries=[e for e in entries if e["id"]==recipe]
                else:
                    bound={a["id"] for r in [*self.leader_policy["groups"].values(),*self.leader_policy.get("castle_leaders",{}).values()]
                           if r.get("castle_theme") for a in r["actors"]}
                    entries=[e for e in entries if not e.get("castle_only_field_boss") and e.get("canonical_registry") not in bound]
        entries = [e for e in entries if compiler.compatible(e, parts, boss, "poi_boss" if boss else "camp", area)
                   and (not inplace or compiler.single_script_safe(e, area))]
        if not entries:
            return None, 0
        if boss and self.policy.get("unique_imported_themes"):
            previous = {e["encounter"] for e in getattr(compiler, "encounters", [])
                        if e.get("site_key") != (site or {}).get("site")}
            entries = [e for e in entries if e["id"] not in previous]
            if not entries:
                return None, 0
        # Ordinary species stay equally weighted. Explicit owner rarity is
        # local to the approved castle theme and never comes from ratings/HP.
        ordered = sorted(entries, key=lambda e: e["id"])
        overrides = (theme or {}).get("member_weights", {}) if not boss and site and site["castle"] and not site["vanilla"] else {}
        rng = compiler.rng("world-member:" + key)
        chosen = (rng.choices(ordered, weights=[overrides.get(e.get("canonical_registry"), 1) for e in ordered], k=1)[0]
                  if overrides else rng.choice(ordered))
        if not boss and site and site["castle"] and not site["vanilla"]:
            theme=self.castle_theme(site)
            if theme and theme.get("slot_rosters"):
                counts[chosen.get("canonical_registry")]=counts.get(chosen.get("canonical_registry"),0)+1
        return chosen, 1

    def receipt(self):
        return dict(schema=1, policy="data/poopreign/world_spawns.json", seed_baked=True,
                    vanilla_compositions_included=True, guard_ratings_filter=False,
                    elite_field_min_rating=self.policy["elite_field_min_rating"],
                    sites=[{k: v for k, v in site.items() if k not in ("enemy_entries", "boss_entries")}
                           for site in self.sites.values()], held=self.held,
                    owner_poi_choices=deepcopy(self.choices),
                    placement_rules=deepcopy(self.placement_rules),castle_slot_roles=True,
                    shifting_earth="vanilla", nights="preserved installed package")
