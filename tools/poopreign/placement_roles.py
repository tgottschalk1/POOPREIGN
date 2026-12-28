"""Native combat factions from the local Nightreign parameter definitions.

Keep this build-time classifier shared by replacement, role export and audit.
Unknown teams are not silently assumed to be ordinary enemies or friendly NPCs.
"""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
TEAM_SOURCE=ROOT/"tools/smithbox/Assets/PARAM/NR/Param Enums/TEAM_TYPE.json"


def team_names():
    data=json.loads(TEAM_SOURCE.read_text(encoding="utf-8-sig"))
    return {int(row["Key"]):next(n["Text"] for n in row["Names"] if n["Language"]=="English") for row in data["Options"]}


TEAM_NAMES=team_names()
COMBAT_TEAMS=frozenset(team for team,name in TEAM_NAMES.items()
    if any(word in name.lower() for word in ("enemy","boss","hostile","invader"))
    or name in ("Black Ghost","Wandering Ghost","Indiscriminate","Balancer Raid"))
HELPER_MODELS=frozenset(("c0100","c1000"))


def hostile_placement(part,npcs):
    return part["ModelName"] not in HELPER_MODELS and npcs.get(part["NpcParamId"],{}).get("teamType") in COMBAT_TEAMS


def event_entity_ids(events):
    """Include numeric MSB contracts (not only EMEVD constructor arguments)."""
    ids=set()
    def visit(value,key=""):
        if isinstance(value,dict):
            for k,v in value.items():visit(v,k)
        elif isinstance(value,list):
            for v in value:visit(v,key)
        elif isinstance(value,int) and "Entity" in key and "ID" in key and value>0:ids.add(value)
    visit(events)
    return ids
