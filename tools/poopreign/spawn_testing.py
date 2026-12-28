"""Give installed experimental imports one compatible daytime test placement."""


class SpawnTesting:
    def __init__(self, compiler, policy):
        self.entries = []
        self.unavailable = {}
        explicit = set(policy.get("include", []))
        for id_, d in sorted(compiler.defs.items()):
            if d.get("origin") != "import" or id_.startswith("hd2.") or not (
                    d.get("status") in ("PARTIAL", "SHELVED") or id_ in explicit):
                continue
            boss = d.get("kind") in ("boss", "miniboss")
            name = d.get("display_name", id_)
            profile = d.get("spawn_difficulty", compiler.spawn_policy.ratings.get(id_, {}))
            entry = dict(id="spawn_test." + id_, name=name, canonical_registry=id_,
                         pools=["boss", "field_boss", "poi"] if boss else ["enemy", "poi", "roaming"],
                         spawn_test=True,
                         difficulty=profile.get("rating", 1), weight=1,
                         rating_basis="owner requested expedition spawn test", enabled=True, status="IMPLEMENTED",
                         health_bar=(d.get("health_bar_name") or name) if boss else "",
                         spawn=dict(stages=[dict(phase="main", trigger="start",
                                                 actors=[dict(id=id_, count=1, required=True)])]))
            if why := compiler.eligibility(entry, experimental=True):
                self.unavailable[id_] = why
            else:
                self.entries.append(entry)

    def choose(self, compiler, site, map_name, parts, boss, *, scripted=False):
        area = int(map_name[1:3])
        if site["castle"]:
            return None
        if not site["vanilla"] and not (boss and site["field"]):
            return None
        placed = {e["encounter"]: e for e in compiler.encounters if e.get("selection_system") == "spawn_test"}
        slot_type = "boss" if boss else "enemy"
        if sum(e["site_key"] == site["site"] and e["spawn_test_role"] == slot_type
               for e in placed.values()) >= (1 if boss else 3):
            return None
        return next((e for e in self.entries if e["id"] not in placed
                     and compiler.compatible(e, parts, boss, "poi_boss" if boss else "camp", area)
                     and (not scripted or compiler.single_script_safe(e, area))), None)

    def receipt(self, encounters):
        slots = {e["encounter"]: e["slot"] for e in encounters if e.get("selection_system") == "spawn_test"}
        return dict(placements={e["canonical_registry"]: slots[e["id"]] for e in self.entries if e["id"] in slots},
                    unplaced=[e["canonical_registry"] for e in self.entries if e["id"] not in slots],
                    unavailable=self.unavailable)
