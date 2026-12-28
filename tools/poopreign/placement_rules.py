"""Explicit owner POI type rules; raw workbook text remains separate and exact."""
import re

import universal_pools

ROOT=universal_pools.ROOT
POLICY=ROOT/"data/poopreign/poi_placement_rules.json"
TYPES={
    "Small encampment":[4090,4300,4301,4302,4330,4340,4341,4350],
    "Large encampment":[3200,3210,3220], "Fort / small castle":[2030,3000,3030],
    "Major ruins":[3400,3410,3420,3430], "Village":[3790],
    "Cathedral / great church":[2140,3800,3810], "Flask church":[4100,4101,4130],
    "Mausoleum":[2000,2010,2040,2050,2060,2080,2090,2100,2110,2120,2130,2150],
    "Sorcerer's rise":[4000], "Shack":[4401],
    "Open field / roaming":[4500,4501,4600,4601,4602,4603,4604,4605,4606],
    "Central castle":[4941,4942,4943],
}


def normalize(value):return re.sub(r"[^a-z0-9]","",value.casefold())


def parse(value,suggested=""):
    """Blank keeps current; suggested/suggested add X approves visible suggestions."""
    text=(value or "").strip()
    if not text or normalize(text)=="keepcurrent":return None
    if normalize(text)=="disabled":return []
    labels={normalize(k):k for k in TYPES}
    labels.update(cathedral="Cathedral / great church",church="Flask church",fort="Fort / small castle",
                  smallcastle="Fort / small castle",ruins="Major ruins",roaming="Open field / roaming")
    accepted=[]
    match=re.match(r"suggested\b",text,re.I)
    if match:
        if not suggested:raise ValueError("Suggested requires the workbook's visible suggestions")
        accepted=parse(suggested) or []
        text=re.sub(r"^(?:\s|[,;+]|add\b|plus\b)+","",text[match.end():],flags=re.I)
    if text:
        for label in text.split(","):
            key=normalize(label)
            if key not in labels:raise ValueError("Unknown POI type: "+label)
            if labels[key] not in accepted:accepted.append(labels[key])
    return accepted


def load():
    return universal_pools.read(POLICY) if POLICY.exists() else dict(schema=1,groups={})


def site_type(map_name,castle=False):
    if castle:return "Central castle"
    if map_name.startswith("m60_"):return "Open field / roaming"
    piece=int(map_name[1:3])*100+int(map_name[4:6])
    return next((name for name,pieces in TYPES.items() if piece in pieces),"Other native site")


def allowed(config,group,map_name,castle=False):
    rule=config.get("groups",{}).get(group,{})
    types=rule.get("allowed_types")
    return types is None or site_type(map_name,castle) in types
