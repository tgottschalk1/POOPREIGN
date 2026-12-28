"""Record owner-authorized quantities/timing without changing archived ideas.

No asset builds, installation or game automation. Named missing imports stay
explicitly missing. Broad thematic groups get concrete existing actors.
"""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
import shutil

import nightlord_designs as nd
import universal_pools


def actor(id_, count):
    return dict(id=id_, count=count)


def unresolved(name, count):
    return dict(missing=name, count=count)


def complete(document):
    result = deepcopy(document)
    if result.get("policy", {}).get("implementation_choices_version") == 1:
        return result
    entries = result["entries"]
    by_name = {e["name"]: e for e in entries}
    # Canonical native boss groups keep their actual complete source contracts;
    # isolated boss bodies are deliberately not promoted into full encounters.
    aliases = {
        "Runebear": "native.encounter.f845057887da",
        "Fallingstar Beast": "native.encounter.fe6896c7126c",
        "Magma Wyrm": "native.encounter.cffc61ec2152",
        "Red Wolf": "native.encounter.3415fcecb87e",
        "Godrick": "native.encounter.10529b840d2f",
        "Knight Artorias (Nightreign's own; not DLL-spawnable)": "native.encounter.f71ccc1185a5",
        "Divine Beast Dancing Lion": "native.encounter.1d6699cfdd6d",
        "Divine Beast Dancing Lion (second)": "native.encounter.1d6699cfdd6d",
        "Horned Warriors": "native.encounter.bda9d8494d20",
        "Cleanrot Knights": "native.c3800.enemy",
        "Messmer Soldiers": "native.c5830.enemy",
        "Redmane Soldiers": "native.c4314.enemy",
        "Redmane Knights": "native.c4354.enemy",
        "Lion Guardians": "native.encounter.f68973ec3896",
        "Man-Serpents": "native.c3950.enemy",
        "Black Flame Monks": "native.c3901.enemy",
        "Banished Knights": "native.c3010.enemy",
        "Kindred of Rot": "native.c3810.enemy",
        "miners": "native.c4382.enemy",
        "Elden Ring undead": "native.c3661.enemy",
        "Elden Ring Skeletons": "native.c3500.enemy",
        "Fingercreepers": "native.c4240.enemy",
        "Crucible Knights": "native.encounter.5cc6b1d394cc",
        "Blazing Bulls": "sekiro.blazing_bull",
    }
    defs = universal_pools.definitions()
    for id_ in aliases.values():
        if id_ not in defs:
            raise ValueError("Unknown explicit native alias: " + id_)

    for e in entries:
        for s in e["stages"]:
            for a in [*s["actors"], *[a for b in s.get("branches", []) for a in b["spawn"]]]:
                label = a.get("missing") or a.get("unspecified")
                if a.get("id") == "vanilla.troll":
                    a["id"] = "native.encounter.0d69a387d097"
                if label in aliases:
                    a.pop("missing", None)
                    a.pop("unspecified", None)
                    a.update(id=aliases[label], label=label)
                if a.get("count") is None and "roster" not in a:
                    # Overridden below for every authored pre-boss group. A
                    # singular named boss or missing phase adapter is one.
                    a["count"] = 1 if s.get("phase") == "main" else 6
            if s.pop("interpreted", False):
                s["notes"] = "Owner delegated timing: joins at 50% HP of the explicitly named preceding boss."
            if s.get("staggered"):
                s["stagger_s"] = 3 if e["name"] == "The Ape Convention" else 8
        e["special_rules"] = (
            "Keep archived named bosses, exact stated counts, full source successors/companions and phase boundaries. "
            "Owner delegated unspecified counts/timing on 2026-11-02; concrete choices are in Stages and "
            "docs/NIGHTLORD_ENCOUNTER_CHOICES.md. Named missing imports remain blocked. "
            "Shared HP for overlapping actors; fresh hidden bars after clear barriers."
        )

    # Explicit pre-boss groups. Plain enemy names denote deliberate choices for
    # broad source categories; named absent imports are never replaced.
    pre = {
        "The Ape Convention": [unresolved("Sekiro monkeys", 20), actor("sekiro.chained_ogre", 3)],
        "Troll Toll": [actor("native.c4311.enemy", 12), actor("valheim.greydwarf", 12), actor("sekiro.ashina_sword_soldier", 8)],
        "Pillager Raid": [actor("minecraft.pillager", 10), actor("minecraft.vindicator", 6), actor("minecraft.ravager", 2)],
        "Black Forest Army": [actor("valheim.greydwarf", 10), actor("valheim.greydwarf_brute", 3), actor("valheim.greydwarf_shaman", 2), actor("valheim.skeleton", 8), actor("valheim.troll", 2)],
        "Dragon Party": [unresolved("Valheim Drakes", 8), actor("native.c3900.enemy", 6), actor("ror2.wisp", 8)],
        "Ornstein & Smough": [unresolved("Silver Knights", 6), actor("ds1.sentinel", 2)],
        "Bell Gargoyles": [actor("ds1.undead_soldier", 12), actor("ds1.balder_knight_sword", 4)],
        "Headless Ape Duo": [unresolved("Sekiro monkeys", 16), actor("sekiro.guardian_ape", 1)],
        "The Four Kings": [actor("ds3.darkwraith", 6), unresolved("Ghosts (DS1)", 8)],
        "The Monkey Business": [unresolved("Sekiro monkeys", 12), actor("minecraft.spider", 8), actor("valheim.greydwarf", 8)],
        "The Undead Union": [actor("minecraft.zombie", 12), unresolved("DS1 Skeletons", 8), actor("valheim.draugr", 6), actor("native.c3661.enemy", 8)],
        "Bugged Out": [actor("minecraft.spider", 10), actor("ror2.beetle", 12), actor("native.c3810.enemy", 4)],
        "Lightning Round": [actor("minecraft.skeleton", 10), actor("native.c4313.enemy", 8), unresolved("Leyndell Knights (on foot, lightning variant)", 4)],
        "The Worm Problem": [actor("ror2.lemurian", 10), actor("native.c4382.enemy", 8), actor("native.c3900.enemy", 4)],
        "The Swordmasters": [actor("ds1.black_knight_sword", 4), actor("sekiro.ashina_sword_soldier", 10), actor("native.c3010.enemy", 4)],
        "The Abyss": [actor("ds3.darkwraith", 6), actor("ror2.voidjailer", 4), actor("native.c4375.enemy", 8)],
        "The Worst Zoo": [actor("minecraft.spider", 10), unresolved("Sekiro monkeys", 12), unresolved("Valheim Wolves", 8), actor("native.c4070.enemy", 8)],
        "The Fire Department": [actor("ror2.lemurian", 12), unresolved("Surtlings", 8), actor("native.c3900.enemy", 4)],
        "The Skeleton Olympics": [actor("ds3.bonewheel_skeleton", 10), actor("minecraft.skeleton", 12), actor("native.c3500.enemy", 10)],
        "The Royal Rumble": [actor("native.c3010.enemy", 4), actor("ds1.black_knight_sword", 3), actor("sekiro.ashina_sword_soldier", 6)],
        "The Bug Kingdom": [actor("ror2.beetle", 12), actor("minecraft.spider", 8), actor("valheim.greydwarf", 8)],
        "The Clay Army": [actor("ror2.claybruiser", 6), unresolved("Clay Apothecaries", 4), actor("ror2.clayboss", 1)],
        "Impocalypse": [actor("ror2.imp", 8), actor("ror2.greaterwisp", 3)],
        "Solar Catastrophe": [actor("ror2.lemurian", 12), actor("ror2.lemurianbruiser", 3), actor("native.c3900.enemy", 4)],
        "The Flying Circus": [unresolved("Valheim Drakes", 8), unresolved("Minecraft Phantoms", 8), actor("native.c5090.enemy", 8)],
        "The Final Exam": [actor("native.c3010.enemy", 4), actor("ds1.black_knight_sword", 3), actor("sekiro.ashina_sword_soldier", 8)],
        "Ashina Palace Army": [actor("sekiro.ashina_sword_soldier", 20), actor("sekiro.ashina_gunner", 10), actor("sekiro.chained_ogre", 3)],
        "Eat My Butthole": [actor("ds1.black_knight_sword", 2), actor("sekiro.ashina_sword_soldier", 4), actor("ror2.lemurianbruiser", 2), actor("minecraft.ravager", 2), actor("valheim.fuling", 6), actor("native.c3010.enemy", 2), actor("ds3.darkwraith", 2)],
        "Demon Princes": [actor("ds1.taurus_demon", 2), actor("sekiro.blazing_bull", 2), actor("native.c3900.enemy", 4)],
        "The Monkey Industrial Complex": [unresolved("Sekiro monkeys", 20), actor("sekiro.chained_ogre", 3), actor("sekiro.blazing_bull", 2)],
        "Oops! All Malenias": [actor("native.c3800.enemy", 6), actor("native.c4316.enemy", 12)],
        "The Fire Nation Attacks": [unresolved("Surtlings", 10), actor("ror2.lemurian", 12), actor("native.c3901.enemy", 4), unresolved("Fire Knights", 3)],
        "The Skeleton War": [actor("minecraft.skeleton", 8), actor("valheim.skeleton", 6), actor("ds3.bonewheel_skeleton", 6)],
        "The Elden Ring Experience": [actor("native.c4311.enemy", 8), actor("native.c3010.enemy", 3), actor("native.c3810.enemy", 4)],
        "The Abyss Watches Back": [actor("ds3.darkwraith", 6), unresolved("Void Reavers", 4), actor("native.c4375.enemy", 8)],
        "The Family Reunion": [actor("ds1.black_knight_sword", 3), actor("native.c3010.enemy", 4), actor("sekiro.ashina_sword_soldier", 8)],
        "Performance Test": [actor("minecraft.zombie", 4), actor("valheim.greydwarf", 4), actor("ror2.beetle", 4), actor("sekiro.ashina_sword_soldier", 4), actor("ds1.undead_soldier", 4), actor("ds3.darkwraith", 2), actor("native.c4311.enemy", 4)],
        "Fat Cuck Nesting Doll": [actor("ds1.undead_soldier", 12), actor("ds1.taurus_demon", 2)],
        "Silly Goblin EXTREME": [actor("valheim.fuling", 12)],
        "Messmer's Birthday Party": [actor("native.c5830.enemy", 12), unresolved("Fire Knights", 3), actor("ds1.black_knight_sword", 3), actor("native.c3900.enemy", 4)],
        "Radahn's Daycare": [actor("native.c4314.enemy", 30), actor("native.c4354.enemy", 5), actor("native.encounter.f68973ec3896", 3)],
        "The Snake Pit": [actor("native.c3950.enemy", 10), actor("native.c5830.enemy", 8), unresolved("snakes", 8)],
        "The Ultimate Gank Squad": [actor("native.c3800.enemy", 4), unresolved("Fire Knights", 3), actor("native.encounter.5cc6b1d394cc", 2), actor("sekiro.ashina_sword_soldier", 8)],
        "Furnace of Nightmares": [unresolved("Fire Knights", 3), unresolved("Surtlings", 8), actor("ror2.lemurian", 10), actor("native.c5830.enemy", 10)],
        "The Divine Beast Circus": [actor("native.encounter.bda9d8494d20", 4), unresolved("Divine Beast Warriors", 2), actor("native.encounter.f845057887da", 2)],
        "The DLC Final Exam": [actor("native.c5830.enemy", 12), actor("native.c5090.enemy", 6), actor("native.encounter.bda9d8494d20", 2)],
        "The Lord of Frenzied Flame": [actor("native.c3201.enemy", 20)],
        "Tickle My Toes": [actor("native.c4240.enemy", 8), actor("native.c4250.enemy", 12), actor("native.c4241.enemy", 2), actor("native.c3900.enemy", 4)],
        "Finger Your Butthole": [actor("native.c4240.enemy", 10), unresolved("Sekiro monkeys", 16), actor("sekiro.chained_ogre", 3)],
    }
    for name, values in pre.items():
        by_name[name]["stages"][0]["actors"] = values
    by_name["The Skeleton War"]["stages"][0]["repeat"] = 10  # 200, not a truncated single wave
    by_name["The Lord of Frenzied Flame"]["stages"][0]["repeat"] = 3

    def main(name):
        return next(s for s in by_name[name]["stages"] if s.get("phase") == "main")

    main("Pillager Raid")["actors"] = [actor("minecraft.pillager", 8), actor("minecraft.ravager", 2), actor("minecraft.evoker", 1)]
    main("Black Forest Army")["actors"] = [actor("valheim.elder", 1), actor("valheim.greydwarf", 8), actor("valheim.greydwarf_brute", 2), actor("valheim.greydwarf_shaman", 2)]
    main("The Undead Union")["actors"] = [unresolved("Gravelord Nito", 1), actor("valheim.bonemass", 1), actor("minecraft.zombie", 10), actor("valheim.draugr", 6)]
    main("The Skeleton Olympics")["actors"] = [unresolved("Gravelord Nito", 1), actor("ds3.bonewheel_skeleton", 8)]
    main("The Bug Kingdom")["actors"] = [actor("ror2.beetlequeen", 1), actor("ror2.impboss", 1), actor("ror2.beetle", 12), actor("ror2.imp", 8)]
    main("The Clay Army")["actors"] = [actor("ror2.clayboss", 1), actor("ror2.titan", 1), actor("ror2.claybruiser", 4)]
    main("Impocalypse")["actors"] = [actor("ror2.impboss", 1), actor("ror2.imp", 6)]
    main("Solar Catastrophe")["actors"] = [actor("ror2.grandparent", 1), actor("ror2.lemurian", 8)]
    main("Ashina Palace Army").update(trigger="delay", delay_s=20, survivors_join=True)
    # Vague "other demonic bosses" is deliberately concretized, not discarded.
    main("Demon Princes")["actors"][-1] = actor("ror2.impboss", 1)
    main("The Skeleton War")["actors"] = [unresolved("Gravelord Nito", 1), actor("valheim.bonemass", 1), actor("native.c3060.enemy", 3), actor("minecraft.skeleton", 12)]
    for name, of in {"Lightning Round": "sekiro.genichiro", "The Worst Zoo": "ds1.sif", "The Flying Circus": "valheim.moder",
                     "Messmer's Birthday Party": "er.messmer", "Furnace of Nightmares": "er.messmer",
                     "The Divine Beast Circus": "native.encounter.1d6699cfdd6d", "The Lord of Frenzied Flame": "er.midra"}.items():
        for s in by_name[name]["stages"]:
            if s.get("trigger") == "health_below":
                s["of"] = of
    for s in by_name["The Abyss Watches Back"]["stages"]:
        if s.get("trigger") == "health_below":
            preceding = by_name["The Abyss Watches Back"]["stages"][by_name["The Abyss Watches Back"]["stages"].index(s)-1]["actors"][0]
            # Missing Four Kings stays a named blocker; graph validation must
            # not invent a different parent or skip this stage.
            s["of"] = preceding.get("id") or preceding.get("missing")
    main("Radahn's Daycare")["branches"][0]["parent"] = "er.starscourge_radahn"
    by_name["Furnace of Nightmares"]["stages"][-1]["actors"] = [actor("ror2.magmaworm", 2)]
    main("The Four Kings").update(staggered=True, stagger_s=15)
    # Explicit short reinforcement waves retain the active boss and shared bar.
    for name, values, waves in [
        ("Pillager Raid", [actor("minecraft.pillager", 8), actor("minecraft.ravager", 1)], 2),
        ("Solar Catastrophe", [actor("ror2.lemurian", 8)], 2),
        ("The Skeleton Olympics", [actor("ds3.bonewheel_skeleton", 8)], 2),
    ]:
        for _ in range(waves):
            by_name[name]["stages"].append(dict(actors=deepcopy(values), trigger="delay", delay_s=12, phase="main"))
    # Three increasing stress waves followed by canonical boss batches of five.
    stress = by_name["Performance Test"]
    first = stress["stages"][0]
    stress["stages"][1:1] = [dict(actors=[{**a, "count": a["count"] * multiplier} for a in first["actors"]],
                                         trigger="previous_cleared", phase="pre_boss") for multiplier in (2, 3)]
    for e in entries:
        e["notes"] += "\nImplementation choices: owner delegated unspecified counts/timing; see docs/NIGHTLORD_ENCOUNTER_CHOICES.md."
        for s in e["stages"]:
            for a in s["actors"]:
                if "id" in a and a["id"] not in defs:
                    raise ValueError("Unknown chosen actor: " + a["id"])
    result.setdefault("policy", {})["implementation_choices_version"] = 1
    return result


def choices_markdown(document):
    lines = ["# Nightlord encounter choices — 2026-11-02", "",
             "The owner authorized sensible unspecified counts/timing. Original ideas remain unchanged in Source Archive. "
             "All stages below are explicit. Missing named actors/phase adapters remain blockers, rather than being replaced. "
             "Readiness is reported separately in NIGHTLORD_IMPLEMENTATION_STATUS.md.", "",
             "Pre-boss groups clear before the main stage unless a timed survivor join is stated. "
             "Delayed reinforcements share the active round's HP; clear-separated waves get fresh bars. "
             "Health joins use the named boss's current source phase/family, and are one-shot. "
             "Three-second ape entrances, eight-second serpent entrances and fifteen-second Kings entrances are deliberate choices.", "",
             "| Fight | Placement | Explicit stage sequence |", "|---|---|---|"]
    defs = universal_pools.definitions()
    for e in document["entries"]:
        stages = []
        for s in e["stages"]:
            values = []
            for a in s["actors"]:
                if "roster" in a:
                    roster = "all currently imported " + a["source"].upper() + " " + a["role"] + " encounters" if a["roster"] == "source_roster" else "all complete eligible bosses"
                    values.append(roster + ", batches of " + str(a["batch"]))
                else:
                    id_ = a.get("id")
                    label = defs.get(id_, {}).get("display_name", id_) if id_ else "MISSING: " + a.get("missing", a.get("unspecified", "unknown"))
                    # Some current native display names are still opaque; keep
                    # the registry ID, so the exact choice is reviewable.
                    values.append(str(a["count"]) + " × " + label + (" (`"+id_+"`)" if id_ and label.startswith("c") else ""))
            prefix = s.get("phase", "main") + ": "
            rule = s.get("trigger", "start")
            if rule == "health_below":
                prefix += "join at " + str(int(s["fraction"]*100)) + "% of `" + s["of"] + "`; "
            elif rule == "delay":
                prefix += "join " + str(s["delay_s"]) + " s after preceding entrance; "
            elif rule == "previous_cleared":
                prefix += "after clear; "
            if s.get("survivors_join"):
                prefix += "keep survivors; "
            suffix = ""
            if s.get("staggered"):
                suffix += "; entrances " + str(s["stagger_s"]) + " s apart"
            if s.get("repeat", 1) > 1:
                suffix += "; " + str(s["repeat"]) + " waves"
            if s.get("intermission"):
                guests = s["intermission"].get("actors", [])
                guest = ", ".join(str(a["count"]) + " x " + defs[a["id"]].get("display_name",a["id"]) for a in guests) if guests else "one full random boss"
                suffix += "; " + guest + " BETWEEN adjacent waves (" + str(s.get("repeat",1)-1) + " intermissions)"
            for b in s.get("branches", []):
                if "at_depth" in b:
                    suffix += "; generation " + str(b["at_depth"])
                suffix += "; each `" + b["parent"] + "` death → " + ", ".join(str(a["count"]) + " × `" + a["id"] + "`" for a in b["spawn"])
            stages.append(prefix + ", ".join(values) + suffix)
        lines.append("| " + e["name"] + " | " + e.get("placement","custom_nightlord") + " | " + "<br>".join(stages) + " |")
    return "\n".join(lines) + "\n"


def summary(design, defs):
    """Keep spawn-list prose consistent with the actual overlap/clear gates."""
    parts = []
    for index, stage in enumerate(design["stages"]):
        names = []
        for actor in stage["actors"]:
            if actor.get("roster") == "source_roster":
                names.append("all currently imported " + actor["source"].upper() + " " + actor["role"] + " encounters, one at a time")
            elif actor.get("roster"):
                names.append("all complete available bosses, in batches of " + str(actor["batch"]))
            else:
                label = defs.get(actor.get("id"),{}).get("display_name") or actor.get("missing") or actor.get("label") or actor.get("id", "unknown")
                names.append(str(actor["count"]) + " x " + label)
        text = " + ".join(names)
        if stage.get("repeat",1) > 1:
            text = str(stage["repeat"]) + " waves of " + text
        intermission = stage.get("intermission",{}).get("actors",[])
        if intermission:
            text += ", with " + ", ".join(defs[a["id"]]["display_name"] for a in intermission) + " between waves"
        for branch in stage.get("branches", []):
            parent = defs.get(branch["parent"],{}).get("display_name",branch["parent"])
            children = ", ".join(str(a["count"]) + " x " + defs.get(a["id"],{}).get("display_name",a["id"]) for a in branch["spawn"])
            depth = " at generation " + str(branch["at_depth"]) if "at_depth" in branch else ""
            text += "; each " + parent + " death" + depth + " spawns " + children
        if stage.get("phase") == "pre_boss":
            text = "Approach: " + text
        elif index:
            if stage.get("trigger") == "health_below":
                text = "At " + str(round(100*stage["fraction"])) + "% of " + defs.get(stage["of"],{}).get("display_name", stage["of"]) + ", add " + text
            elif stage.get("trigger") == "delay" and stage.get("survivors_join"):
                text = "After " + str(stage["delay_s"]) + " seconds, add " + text + " alongside survivors"
            elif stage.get("trigger") == "previous_cleared" or design["stages"][index-1].get("phase") == "pre_boss":
                text = "After clear: " + text
            elif stage.get("trigger") == "delay":
                text = "After " + str(stage["delay_s"]) + " seconds, add " + text
            else:
                text = "Alongside survivors: " + text
        parts.append(text)
    return ". ".join(parts) + "."


if __name__ == "__main__":
    before = universal_pools.read(nd.DESIGNS)
    after = complete(before)
    if after != before:
        backup = nd.ROOT / "backups/nightlord_choices" / datetime.now().strftime("%Y%m%d-%H%M%S")
        backup.mkdir(parents=True)
        for path in (nd.DESIGNS, nd.WORKBOOK):
            if path.exists():
                shutil.copy2(path, backup / path.name)
        nd.DESIGNS.write_text(json.dumps(after, indent=2) + "\n", encoding="utf8")
    (nd.ROOT / "docs/NIGHTLORD_ENCOUNTER_CHOICES.md").write_text(choices_markdown(after), encoding="utf8")
    print("Explicit quantities/timing saved for", len(after["entries"]), "designs; no builds or installation.")
