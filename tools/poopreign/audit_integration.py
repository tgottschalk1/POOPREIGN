"""Audit a native package and available source sound/music assets without a game.

Writes explicit per-enemy evidence and gaps; never treats static checks as
gameplay verification or treats a catalog entry as an installed music track.
"""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import sys
import wave

ROOT=Path(__file__).resolve().parents[2]
from native_encounters import read,write,member_ids,READY_EFFECT,SPAWN_EFFECT,INVENTORY
from placement_roles import hostile_placement,TEAM_NAMES,COMBAT_TEAMS
from combat_policy import ENEMY_TEAM


def audit(plan):
    definitions={}
    catalog={e["id"]:e for e in read(ROOT/"data/enemies.json")["entries"]}
    for p in ROOT.glob("bosses/*/*/boss.json"):
        try:d=read(p)
        except json.JSONDecodeError:continue
        d.update(catalog.get(d["id"],{}));definitions[d["id"]]=d
    errors=[];coverage=[];actors=[];unclassified=[]
    music_path=ROOT/"data/poopreign/music_status.json"
    music=read(music_path)["tracks"] if music_path.exists() else {}
    imported={m["registry"] for e in plan["encounters"] for m in e["members"]}
    imported|={a["id"] for e in plan["actor_pool"] for stage in e["spawn"]["stages"] for a in stage["actors"]}
    pending=list(imported)
    while pending:
        d=definitions[pending.pop()]
        children=[d.get("successor",{}).get("id"),*[a["id"] for a in d.get("companions",[])],
                  *plan.get("controller_eligibility",{}).get(d["id"],{}).get("dependencies",[])]
        for child in children:
            if child and child not in imported:imported.add(child);pending.append(child)
    native_npcs={r["id"]:r["fields"] for r in read(ROOT/"extracted/nightreign/params/NpcParam.json")["rows"]}
    covered={m["map"] for m in plan["maps"]}
    # Check the inventory as well as maps already admitted by the compiler. This
    # catches whole omitted POI families, not just skipped placements inside them.
    for path in INVENTORY.glob("*.msb.json"):
        name=path.name.split(".")[0];area,block,_,_=map(int,name[1:].split("_"))
        if not (30<=area<=59 or area==60 and block>=40):continue
        source=read(path)
        hostile=any(hostile_placement(p,native_npcs) for p in source["Enemies"])
        if hostile and name not in covered:errors.append("Applicable map omitted: "+name)
    for map_ in plan["maps"]:
        area,block,grid,_=map(int,map_["map"][1:].split("_"))
        prefix=1000000000+block*1000000+grid*10000 if area==60 else area*1000000+block*10000
        if any(not prefix+7000<=e["id"]<prefix+10000 for e in map_["events"]):
            errors.append("Event outside native map namespace: "+map_["map"])
        source=read(ROOT/"extracted/nightreign/native_encounters/inventory"/(map_["map"]+".msb.json"))
        removed=set(map_["remove"])
        unprocessed=[p["Name"] for p in source["Enemies"] if p["Name"] not in removed and hostile_placement(p,native_npcs)]
        if unprocessed:errors.append("Unprocessed hostile placements: "+map_["map"]+" "+str(unprocessed))
        for part in source["Enemies"]:
            if part["Name"] in removed or part["ModelName"] in ("c0100","c1000"):continue
            team=native_npcs.get(part["NpcParamId"],{}).get("teamType")
            if team not in TEAM_NAMES:
                unclassified.append(dict(map=map_["map"],part=part["Name"],npc=part["NpcParamId"],team=team,
                                         reason="Missing original NPC row" if team is None else "Unknown native faction"))
        for a in map_["actors"]:
            original=next(p for p in source["Enemies"] if p["Name"]==a["template"])
            if a.get("preserve_native_links"):
                if a["variation"]!=original["EntityData"]["Variation"]:errors.append("Native variation lost: "+a["part"])
                if not set(v for v in original["EntityData"]["EntityGroupIDs"] if v).issubset(a["groups"]):errors.append("Native group lost: "+a["part"])
                entity=original["EntityData"]["EntityID"]
                if entity and a["entity"]!=entity:errors.append("Native entity lost: "+a["part"])
            if a.get("ready_effect")!=READY_EFFECT:errors.append("Missing per-actor activation receipt: "+a["part"])
            if not a.get("preserve_native_links"):
                if not prefix+8000<=a.get("spawned_flag",0)<prefix+10000:
                    errors.append("Spawn receipt outside registered flag banks: "+map_["map"]+"/"+a["part"])
                if a.get("spawn_effect")!=SPAWN_EFFECT:
                    errors.append("Missing native activation lifecycle receipt: "+a["part"])
                if a.get("generator"):errors.append("Unverified generator path selected: "+a["part"])
        coverage.append(dict(map=map_["map"],original_parts=len(source["Enemies"]),removed=len(removed),new_members=len(map_["actors"]),native_contracts=len(map_.get("replace_calls",[]))))
    for e in plan["encounters"]:
        if e.get("reward_budget")!=e.get("reward_allocated"):errors.append("Rune budget mismatch: "+e["slot"])
        if not any(m["required"] for m in e["members"]):errors.append("No required members: "+e["slot"])
    alternatives=collections.defaultdict(list)
    budgets={};allocated={}
    npc_rows={r["id"]:r["fields"] for r in read(ROOT/"extracted/nightreign/installed_params/NpcParam.json")["rows"]}
    for e in plan["encounters"]:
        key=e.get("alternative_group",e["slot"])
        if key in budgets and budgets[key]!=e["reward_budget"]:errors.append("Alternative reward budget changed: "+key)
        budgets[key]=e["reward_budget"]
        actual=sum(npc_rows.get(m["npc"],{}).get("getSoul",-1000000) for m in e["members"])
        allocated[key]=actual
        if actual!=e["reward_budget"]:errors.append("Installed NPC rune budget mismatch: "+e["slot"])
        if e.get("alternative_group"):alternatives[key].append(e)
    for map_ in plan["maps"]:
        source={p["Name"]:p for p in read(INVENTORY/(map_["map"]+".msb.json"))["Enemies"]}
        for actor in map_["actors"]:
            original=source[actor["template"]]
            expected=ENEMY_TEAM
            if npc_rows.get(actor["npc"],{}).get("teamType")!=expected:
                errors.append("Native faction changed: "+map_["map"]+"/"+actor["part"])
    for id_,npc in plan.get("helper_npcs",{}).items():
        if npc_rows.get(npc,{}).get("getSoul")!=0:errors.append("Summon helper awards runes: "+id_)
    for team,entries in plan.get("helper_npcs_by_team",{}).items():
        for id_,npc in entries.items():
            fields=npc_rows.get(npc,{})
            if fields.get("getSoul")!=0 or fields.get("teamType")!=int(team):
                errors.append("Summon helper reward/faction mismatch: "+team+"/"+id_)
    for key,choices in alternatives.items():
        if {e.get("selection_day") for e in choices}!={1,2,3} or len(choices)!=3:errors.append("Incomplete native day alternatives: "+key)
        if len({e["completion_flag"] for e in choices})!=1:errors.append("Alternatives do not share one completion receipt: "+key)
    for id_ in sorted(imported):
        d=definitions[id_];model=d["spawn"]["model"];path=ROOT/"mod/audio"/model/"audio.json"
        audio=read(path) if path.exists() else {}
        files={f for events in audio.get("clips",{}).values() for event in events for f in event.get("files",[])}|set(audio.get("samples",[]))
        missing=sorted(f for f in files if not (path.parent/f).is_file())
        invalid=[]
        for f in files:
            p=path.parent/f
            if p.is_file() and p.suffix.lower()==".wav":
                try:
                    with wave.open(str(p),"rb") as wav:
                        if wav.getnframes()<=0 or wav.getframerate()<=0:invalid.append(f)
                except (wave.Error,EOFError):invalid.append(f)
        track=music.get(id_,{})
        status="NO_VERIFIED_SOURCE_ROUTING"
        if track.get("installed"):
            mp=ROOT/"mod"/track["file"]
            status="INSTALLED_PCM_VALIDATED" if mp.is_file() and hashlib.sha256(mp.read_bytes()).hexdigest()==track.get("sha256") else "INSTALLED_FILE_MISSING_OR_CHANGED"
        elif d.get("source_game")=="Minecraft" and id_!="minecraft.ender_dragon":
            status="NO_DEDICATED_CHARACTER_TRACK_IN_SOURCE"
        elif d.get("source_game")=="Risk of Rain 2":
            status="SOURCE_SCENE_DEPENDENT_TELEPORTER_MUSIC_ROUTING_UNASSIGNED"
        elif d.get("source_game")=="Valheim" and not id_ in ("valheim.eikthyr","valheim.elder","valheim.bonemass","valheim.moder"):
            status="NO_DEDICATED_CHARACTER_TRACK_IN_SOURCE"
        actors.append(dict(registry=id_,kind=d.get("kind"),model=model,audio_pack=path.is_file(),referenced_samples=len(files),
                           missing_samples=missing,invalid_pcm_headers=invalid,unresolved_source_events=audio.get("unresolved",{}),
                           music_status=status,music_file=track.get("file"),music_sha256=track.get("sha256"),surface_policy=audio.get("surface_policy")))
        if missing or invalid or not path.is_file():errors.append("Sound asset gap: "+id_)
    report=dict(schema=1,static_errors=errors,maps=coverage,actors=actors,actor_exclusions=plan.get("actor_exclusions",[]),
                encounters_excluded=plan["excluded"],fallbacks=plan["fallbacks"],
                unclassified_native_parts=unclassified,combat_team_source=plan.get("combat_team_source"),
                native_slots=len(budgets),day_aware_slots=len(alternatives),
                rune_budget=sum(budgets.values()),allocated_runes=sum(allocated.values()),
                limitations=["Static coverage does not establish every native quest/POI reward/grace in game.",
                             "Native alternatives latch the day on first approach in unclaimed complete slots; script-owned one-actor identities stay fixed and retain native stat progression.",
                             "No universal clearance/navigation certification or global active-controller budget.",
                             "Source audio unresolved events/loops remain explicit; PCM/header validation is not audible gameplay proof."])
    write(ROOT/"extracted/poopreign/integration_audit.json",report)
    lines=["# POOPREIGN integration audit","","Generated by `tools/poopreign/audit_integration.py`. This is static evidence; gameplay results are recorded separately.","",
           f"{len(coverage)} maps; {report['native_slots']} native slots ({report['day_aware_slots']} with exclusive day alternatives); {len(plan['encounters'])} definitions; {len(plan['fallbacks'])} explicit retained-placement fallbacks.",
           f"NPC rune budgets: native {report['rune_budget']:,}, replacement allocation {report['allocated_runes']:,}. These totals include mutually exclusive maps/variants, not a single expedition's payout.","",
           "| Registry actor | Sound pack / referenced samples | Missing / invalid files | Music |","|---|---|---|---|"]
    for a in actors:
        lines.append(f"| `{a['registry']}` | {a['audio_pack']} / {a['referenced_samples']} | {len(a['missing_samples'])} / {len(a['invalid_pcm_headers'])} | {a['music_status']} |")
    lines += ["","## Unresolved boss music","","These are unverified associations or absent dedicated source themes, not claims that a guessed track was imported.",""]
    for a in actors:
        if a["kind"] in ("boss","miniboss") and a["music_status"]!="INSTALLED_PCM_VALIDATED":
            lines.append(f"- `{a['registry']}`: {a['music_status']}.")
    lines += ["","## Unresolved source sound events","","Exact IDs and reference counts follow. Existing playable samples are counted above. Repeated floor events now route to the source default surface; terrain-material switching is not implemented.",""]
    for a in actors:
        if a["unresolved_source_events"]:
            lines.append(f"- `{a['registry']}`: `{json.dumps(a['unresolved_source_events'],sort_keys=True)}`.")
    lines += ["","## Explicit exclusions","",*['- `'+x['registry']+'`: '+x['reason'] for x in report['actor_exclusions']],"","## Remaining limits","",*['- '+x for x in report['limitations']],"",
              "Per-enemy unresolved sound-event IDs, map coverage, exact music files/hashes and every excluded workbook encounter: `extracted/poopreign/integration_audit.json`."]
    if unclassified:
        lines += ["","## Native placements requiring source-data classification","",
                  "These retained parts cannot be claimed as covered combat placements. Their missing/unknown native data is explicit:","",
                  *[f"- `{p['map']}/{p['part']}`: NPC `{p['npc']}`, {p['reason']}." for p in unclassified]]
    (ROOT/"docs/POOPREIGN_INTEGRATION_AUDIT.md").write_text("\n".join(lines)+"\n")
    print(f"Audit: {len(coverage)} maps, {len(actors)} actor identities; {len(errors)} static errors; rune budgets {report['rune_budget']} == {report['allocated_runes']}")
    for error in errors:print(error)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("plan",type=Path);args=p.parse_args()
    report=audit(read(args.plan));sys.exit(bool(report["static_errors"]))
