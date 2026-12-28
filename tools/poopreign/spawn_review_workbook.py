"""Owner placement and small Night-wave review. Import saves planning choices only."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

import native_encounters as native
import night_approaches
import poi_group_workbook
import universal_pools
import placement_rules

ROOT = native.ROOT
WORKBOOK = ROOT/"docs/Nightreign_Enemy_Placement_Review.xlsx"
CHOICES = ROOT/"data/poopreign/spawn_review_choices.json"
TYPES = {
    "Small encampment": [4090,4300,4301,4302,4330,4340,4341,4350],
    "Large encampment": [3200,3210,3220],
    "Fort / small castle": [2030,3000,3030],
    "Major ruins": [3400,3410,3420,3430],
    "Village": [3790],
    "Cathedral / great church": [2140,3800,3810],
    "Flask church": [4100,4101,4130],
    "Mausoleum": [2000,2010,2040,2050,2060,2080,2090,2100,2110,2120,2130,2150],
    "Sorcerer's rise": [4000], "Shack": [4401],
    "Open field / roaming": [4500,4501,4600,4601,4602,4603,4604,4605,4606],
    "Central castle": [4941,4942,4943],
}
SUGGESTED = {
    "forest_guardians": "Major ruins, Open field / roaming",
    "ashina_forces": "Fort / small castle, Large encampment",
    "corpulent_horrors": "Village, Major ruins",
    "royal_court": "Fort / small castle, Cathedral / great church",
    "crypt_spectres": "Mausoleum, Major ruins",
    "deep_cult": "Cathedral / great church, Major ruins",
    "minecraft.end": "Major ruins, Sorcerer's rise",
    "fallen_knights": "Fort / small castle, Cathedral / great church",
    "fiery_demons": "Major ruins, Fort / small castle",
    "ror2_fire": "Major ruins, Open field / roaming",
    "frozen_court": "Central castle",
    "valheim.plains": "Large encampment, Village",
    "construct_ruins": "Major ruins, Sorcerer's rise",
    "hollow_settlement": "Village, Small encampment",
    "minecraft.settlement": "Village, Fort / small castle",
    "minecraft.overworld": "Village, Major ruins",
    "petrichor_elders": "Open field / roaming, Major ruins",
    "petrichor_swarms": "Open field / roaming, Large encampment",
    "swamp_horde": "Major ruins, Village",
    "twisted_woodland": "Open field / roaming, Village",
    "undead_garrison": "Fort / small castle, Large encampment",
    "darkroot_basin": "Major ruins, Small encampment, Open field / roaming",
    "sens_fortress": "Fort / small castle, Major ruins, Large encampment",
}
EDITABLE = {
    "Group placements": ("Group ID", ["Your POI types", "Your notes"]),
    "Vanilla setups": ("Setup ID", ["Your POI types", "Your notes"]),
    "Night approaches": ("Encounter ID", ["Your decision", "Your enemy lineup", "Your total", "Your notes"]),
}


def placements():
    choices = poi_group_workbook.load_workbook_choices(poi_group_workbook.WORKBOOK)
    data = poi_group_workbook.build(choices)
    config = universal_pools.read(ROOT/"data/poopreign/world_spawns.json")
    defs = universal_pools.definitions()
    rows = []
    accepted=placement_rules.load().get("groups",{})
    for group in data["groups"]:
        allowed=accepted.get(group["id"],{}).get("allowed_types")
        rows.append(dict(id=group["id"], theme=group["area"],
                         enemies="; ".join(a["name"]+(" [HELD]" if not a["roster_available"] else "") for a in group["enemies"]),
                         leaders="; ".join(a["name"]+(" [HELD]" if not a["roster_available"] else "") for a in group["boss_options"]),
                         current=(", ".join(allowed) if allowed else "Disabled") if allowed is not None else
                                 "Central castle only" if group["placement"]=="castle_only" else "Any compatible POI / roaming location",
                         suggestion=SUGGESTED[group["id"].removeprefix("poi_group.")], state=group["state"]))
    for group in config["castle_themes"]:
        recipe=group.get("leader_recipe_id")
        named={r["id"]:r["name"] for r in [*poi_group_workbook.poi_leaders.policy()["groups"].values(),*poi_group_workbook.poi_leaders.policy().get("castle_leaders",{}).values()]}
        rows.append(dict(id=group["id"], theme=group["name"]+" — castle roster",
                         enemies=("\n".join(role.title()+": "+("; ".join(defs[k]["display_name"] for k in ids) if ids else "Original native castle troops retained") for role,ids in group["slot_rosters"].items())
                                  if group.get("slot_rosters") else "; ".join(defs[k]["display_name"] for k in group["enemy_ids"])),
                         leaders=named[recipe] if recipe else "Independent elite field boss",
                         current="Central castle only", suggestion="Central castle", state="Approved castle roster"))
    return rows, data, defs


def vanilla_rows(defs):
    from placement_roles import hostile_placement
    npcs={r["id"]: r["fields"] for r in native.read(ROOT/"extracted/nightreign/params/NpcParam.json")["rows"]}
    aliases={r["ID"]:r["Name"] for r in native.read(ROOT/"tools/smithbox/Assets/Aliases/NR/Characters.json")}
    cache={}
    rows=[]
    for entry in native.read(ROOT/"data/poopreign/pools/vanilla.json")["entries"]:
        source=entry["spawn"]
        if source.get("type") != "vanilla_variation" and "roaming" not in entry.get("pools",[]): continue
        piece, variation=source["small_base_map"],source.get("variation",-1)
        map_name=f"m{piece//100:02d}_{piece%100:02d}_00_00"
        if map_name not in cache:
            path=native.INVENTORY/(map_name+".msb.json")
            cache[map_name]=native.read(path)["Enemies"] if path.exists() else []
        counts=Counter(aliases.get(p["ModelName"],p["ModelName"]) for p in cache[map_name]
                       if p["EntityData"]["Variation"] in (-1,variation) and hostile_placement(p,npcs))
        type_=next((label for label, pieces in TYPES.items() if piece in pieces), "Existing native POI")
        rows.append(dict(id=entry["id"],name=entry["name"],type=type_,
                         composition="; ".join(f"{n} x {name}" for name,n in sorted(counts.items())) or "Native setup; no ordinary guard roster listed in the inspected source map.",
                         note="Native layout/variant remains a pool option at its compatible geometry; relocation requests are review choices."))
    for piece in (4941,4942,4943):
        name=f"m{piece//100:02d}_{piece%100:02d}_00_00"
        data=native.read(native.INVENTORY/(name+".msb.json"))
        counts=Counter(aliases.get(p["ModelName"],p["ModelName"]) for p in data["Enemies"] if hostile_placement(p,npcs))
        rows.append(dict(id=f"vanilla.castle.{piece}",name=native.read(ROOT/"data/poopreign/map_m60.json")["piece_names"][str(piece)],
                         type="Central castle",composition="; ".join(f"{n} x {label}" for label,n in counts.items()),
                         note="Alternative castle layout; counts are not simultaneous with the other two layouts."))
    return rows


def read_choices(path=WORKBOOK,validate_roster=True):
    from openpyxl import load_workbook
    wb=load_workbook(path,read_only=True,data_only=False)
    result={}
    try:
        for sheet,(key,fields) in EDITABLE.items():
            ws=wb[sheet]; headers=next(ws.iter_rows(values_only=True)); columns={v:i for i,v in enumerate(headers)}
            if any(k not in columns for k in [key,*fields]):raise ValueError("Review workbook headers changed: "+sheet)
            saved={}; seen=set()
            for cells in ws.iter_rows(min_row=2,values_only=True):
                id_=cells[columns[key]]
                if not isinstance(id_,str) or id_ in seen:raise ValueError("Unknown/duplicate review row: "+str(id_))
                seen.add(id_)
                values={f:cells[columns[f]] for f in fields}
                for f,v in values.items():
                    if v is not None and f!="Your total" and not isinstance(v,str):raise ValueError("Review choices/notes must be text")
                if values.get("Your total") is not None:
                    v=values["Your total"]
                    if isinstance(v,bool) or not isinstance(v,int) or not 0<=v<=24:raise ValueError("Night approach total must be 0..24")
                if values.get("Your POI types"):
                    suggestion=cells[columns["Suggested POI types"]] if "Suggested POI types" in columns else cells[columns["Current POI type"]]
                    placement_rules.parse(values["Your POI types"],suggestion or "")
                if values.get("Your decision") not in (None,"","Accept proposal","Change lineup","Keep vanilla approach"):
                    raise ValueError("Unknown night approach decision: "+id_)
                saved[id_]={f:(v if v is not None else "") for f,v in values.items()}
            if sheet=="Group placements":
                expected={g["id"] for g in native.read(ROOT/"data/poopreign/poi_groups.json")["groups"]}
                expected|={g["id"] for g in native.read(ROOT/"data/poopreign/world_spawns.json")["castle_themes"]}
            elif sheet=="Vanilla setups":
                expected={e["id"] for e in native.read(ROOT/"data/poopreign/pools/vanilla.json")["entries"] if e["spawn"].get("type")=="vanilla_variation" or "roaming" in e.get("pools",[])}
                expected|={f"vanilla.castle.{p}" for p in (4941,4942,4943)}
            else:
                expected={e["id"] for e in native.read(ROOT/"data/poopreign/night_encounters.json")["encounters"]}
            if validate_roster and seen!=expected:raise ValueError("Review rows changed; preserve/reconcile missing or unknown IDs: "+sheet)
            result[sheet]=saved
        return result
    finally:wb.close()


def accept_placements(path=WORKBOOK):
    from openpyxl import load_workbook
    raw=read_choices(path)
    wb=load_workbook(path,read_only=True,data_only=False)
    groups,vanilla={},{}
    previous=placement_rules.load()
    try:
        for title,target,key in (("Group placements",groups,"Group ID"),("Vanilla setups",vanilla,"Setup ID")):
            ws=wb[title];headers=next(ws.iter_rows(values_only=True));col={h:i for i,h in enumerate(headers)}
            for cells in ws.iter_rows(min_row=2,values_only=True):
                id_=cells[col[key]];value=raw[title][id_]
                suggested=cells[col["Suggested POI types"]] if title=="Group placements" else cells[col["Current POI type"]]
                types=placement_rules.parse(value["Your POI types"],suggested or "")
                old=previous.get("groups" if title=="Group placements" else "vanilla",{}).get(id_,{})
                target[id_]=dict(allowed_types=types if types is not None else old.get("allowed_types"),
                                 raw_type_text=value["Your POI types"],notes=value["Your notes"],suggested_types=suggested)
                if types is None and old.get("placement_basis"):target[id_]["placement_basis"]=old["placement_basis"]
        result=dict(schema=1,status="accepted_for_daytime_generation",source_workbook_sha256=native.digest(path),
                    groups=groups,vanilla=vanilla,night_choices_activated=False)
        native.write(placement_rules.POLICY,result)
        native.write(CHOICES,dict(schema=1,status="daytime_choices_accepted_night_choices_preserved",choices=raw,
                                  source_workbook_sha256=result["source_workbook_sha256"]))
        return result
    finally:wb.close()


def export(refresh=False):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.worksheet.table import Table, TableStyleInfo
    from openpyxl.workbook.defined_name import DefinedName
    if WORKBOOK.exists() and not refresh:raise FileExistsError("Review workbook exists; --refresh preserves your yellow choices")
    saved=read_choices(validate_roster=False) if WORKBOOK.exists() else {}
    groups,data,defs=placements()
    proposals=night_approaches.build(native.read(ROOT/"data/poopreign/night_encounters.json")["encounters"],defs)
    native.write(night_approaches.OUTPUT,proposals)
    vanilla=vanilla_rows(defs)
    wb=Workbook();wb.remove(wb.active)
    def sheet(title,headers,rows,editable=()):
        ws=wb.create_sheet(title);ws.append(headers)
        for row in rows:ws.append(row)
        ws.freeze_panes="B2";ws.sheet_view.showGridLines=False
        for c in ws[1]:c.fill=PatternFill("solid",fgColor="243B53");c.font=Font(color="FFFFFF",bold=True)
        for col in ws.columns:
            label=col[0].value
            ws.column_dimensions[col[0].column_letter].width=65 if label in ("Enemies","Boss / leader","Suggested lineup","Why this fits","Your enemy lineup","Your notes","Composition","Guidance") else 38
            if label in ("Group ID","Setup ID","Encounter ID"):ws.column_dimensions[col[0].column_letter].hidden=True
        for row in ws.iter_rows(min_row=2):
            height=32
            for c in row:
                c.alignment=Alignment(vertical="top",wrap_text=True)
                if isinstance(c.value,str):c.data_type="s"
                if headers[c.column-1] in editable:c.fill=PatternFill("solid",fgColor="FFF2CC")
                height=max(height,math.ceil(len(str(c.value or ""))/max(12,ws.column_dimensions[c.column_letter].width-3))*15+8)
            ws.row_dimensions[row[0].row].height=min(200,height)
        if ws.max_row>1:
            t=Table(displayName=title.replace(" ","")+"Review",ref=ws.dimensions);t.tableStyleInfo=TableStyleInfo(name="TableStyleMedium2",showRowStripes=True);ws.add_table(t)
        return ws
    sheet("Start here",["Topic","Guidance"],[
        ["Group placements","Every imported POI and approved castle grouping is listed. Edit yellow Your POI types and Your notes. Choose one type or type multiple labels separated by commas. Blank keeps the current placement; Disabled requests removal."],
        ["Suggestions","Suggested POI types are editorial suggestions, not assignments. You choose which sites each grouping belongs to. Current castle-only decisions are shown separately."],
        ["POI types","Reference tab lists the game's real encampment/POI layouts. Central castle is distinct from ordinary forts/small castles. Shifting Earth remains vanilla."],
        ["Vanilla setups","All existing native POI variations and three native castle layouts remain represented. Native layouts are tied to their geometry; relocation requests are recorded for review before application."],
        ["Night approaches","All 44 reviewed Night 1/2 fights (52 boss identities) have small themed suggestions: 2–4 actors total. Accept a proposal, request changes, or keep vanilla. Original boss-content holds remain; no Nightlord redesign here."],
        ["Small groups","Counts are fixed totals, not counts per spawn point or repeated waves. Shield phantoms only appear during Looking Glass Knight's fight. Spawn-heavy caster/helper choices are avoided."],
        ["Review only","This workbook does not install placement or Night-wave choices. Tell Codex when ready. Import saves exact choices/notes to planning JSON; it does not alter maps, bosses, night stats or source imports."],
        ["Current fixes","Separate installed fixes shorten world acquisition and boss-bar distances and remove Looking Glass phantoms from normal pools. New night lineups remain proposals until reviewed."],
    ])
    def owner(sheet,id_,field):return saved.get(sheet,{}).get(id_,{}).get(field,"")
    sheet("Group placements",["Grouping","Enemies","Boss / leader","Current placement","Suggested POI types","Your POI types","Your notes","State","Group ID"],
          [[g["theme"],g["enemies"],g["leaders"],g["current"],g["suggestion"],owner("Group placements",g["id"],"Your POI types"),owner("Group placements",g["id"],"Your notes"),g["state"],g["id"]] for g in groups],EDITABLE["Group placements"][1])
    sheet("Vanilla setups",["Vanilla grouping","Current POI type","Composition","Your POI types","Your notes","Layout note","Setup ID"],
          [[r["name"],r["type"],r["composition"],owner("Vanilla setups",r["id"],"Your POI types"),owner("Vanilla setups",r["id"],"Your notes"),r["note"],r["id"]] for r in vanilla],EDITABLE["Vanilla setups"][1])
    sheet("Night approaches",["Night","Boss encounter","Suggested lineup","Total enemies","Why this fits","Your decision","Your enemy lineup","Your total","Your notes","Boss content holds","Encounter ID"],
          [[p["night"],p["encounter"],"; ".join(f"{a['count']} x {a['name']}" for a in p["actors"]),p["total"],p["rationale"],
            *[owner("Night approaches",p["encounter_id"],f) for f in EDITABLE["Night approaches"][1]],
            "; ".join(p["boss_content_holds"]+p["blockers"]),p["encounter_id"]] for p in proposals["proposals"]],EDITABLE["Night approaches"][1])
    sheet("POI types",["POI type","Native pieces","Guidance"],[[label,", ".join(map(str,pieces)),"Enter this exact label; combine several with commas if needed."] for label,pieces in TYPES.items()]+[["Disabled","","Request removal of this grouping."],["Keep current","","Keep its existing placement policy."]])
    config=native.read(ROOT/"data/poopreign/world_spawns.json")
    sheet("Castle slot roles",["Castle theme","Original slot strength","Replacement enemies","Specialist cap"],
          [[t["name"],role.title()+" ("+{"common":"ordinary soldier/ambient slots","knight":"Banished Knight / Elder Lion slots","heavy":"Troll / Crucible Knight slots"}[role]+")",
            "; ".join(defs[k]["display_name"] for k in ids) or "Retain original native castle troops",
            "; ".join(defs[k]["display_name"]+": "+str(v)+" per alternative layout" for k,v in t.get("max_per_layout",{}).items() if k in ids)]
           for t in config["castle_themes"] for role,ids in t.get("slot_rosters",{}).items()])
    accepted=placement_rules.load()
    sheet("Applied placements",["Grouping","Approved POI types","Original choice text","Exact owner notes","Decision basis"],
          [[g["theme"],", ".join(r["allowed_types"]) if r.get("allowed_types") is not None else "Keep current",
            r.get("raw_type_text",""),r.get("notes",""),r.get("placement_basis","Owner workbook choice; suggested expands to the visible suggestions")]
           for g in groups if (r:=accepted.get("groups",{}).get(g["id"])) is not None])
    wb.defined_names.add(DefinedName("POITypes",attr_text="'POI types'!$A$2:$A$15"))
    exceptions=native.read(ROOT/"data/poopreign/enemy_placement_exceptions.json")
    sheet("Reserved and removed",["Enemy or theme","Restriction","Guidance"],
          [[defs[k]["display_name"],"Looking Glass Knight shield summon only",v["reason"]] for k,v in exceptions.get("encounter_only",{}).items()]+
          [[defs[k]["display_name"],"Optional pre-night reserve",v["reason"]] for k,v in exceptions["pre_night_reserves"].items()]+
          [["Void Incursion","Removed daytime theme","Void Jailers can still fit the separately proposed Voidling approach. No Looking Glass phantoms appear in any approach."]])
    for title in ("Group placements","Vanilla setups"):
        ws=wb[title];column=next(c.column_letter for c in ws[1] if c.value=="Your POI types")
        validation=DataValidation(type="list",formula1="POITypes",allow_blank=True)
        validation.showErrorMessage=False;validation.showInputMessage=True;validation.promptTitle="Choose sites";validation.prompt="Choose one or type several labels separated by commas; blank keeps current."
        ws.add_data_validation(validation);validation.add(f"{column}2:{column}{ws.max_row}")
    ws=wb["Night approaches"]
    decision=DataValidation(type="list",formula1='"Accept proposal,Change lineup,Keep vanilla approach"',allow_blank=True)
    ws.add_data_validation(decision);decision.add(f"F2:F{ws.max_row}")
    total=DataValidation(type="whole",operator="between",formula1=0,formula2=24,allow_blank=True)
    ws.add_data_validation(total);total.add(f"H2:H{ws.max_row}")
    # Refuse a refresh that would silently drop an old row with owner input.
    generated={title:{ws.cell(i,next(c.column for c in ws[1] if c.value==EDITABLE[title][0])).value for i in range(2,ws.max_row+1)} for title,ws in ((t,wb[t]) for t in EDITABLE)}
    for title,rows in saved.items():
        if any(id_ not in generated[title] and any(values.values()) for id_,values in rows.items()):raise ValueError("Review row with saved owner choices disappeared: "+title)
    wb.save(WORKBOOK)
    rows=read_choices()
    for title,values in saved.items():
        for id_,value in values.items():
            if id_ in rows[title] and rows[title][id_]!=value:raise ValueError("Owner choices changed on refresh")
    lines=["# Enemy placement review","",f"Open `docs/{WORKBOOK.name}`. Yellow columns are yours; blank keeps current.","",
           "Choose one POI type or type several labels separated by commas. The workbook records choices for review; it does not install them.","",
           "| Group | Ordinary enemies | Boss / leader | Suggested sites |","| --- | --- | --- | --- |"]
    lines += ["| "+" | ".join(str(g[k]).replace("|","/") for k in ("theme","enemies","leaders","suggestion"))+" |" for g in groups]
    lines += ["","## Small Night approach proposals","","| Night | Encounter | Proposed approach | Total |","| --- | --- | --- | ---: |"]
    lines += [f"| {p['night']} | {p['encounter']} | "+"; ".join(f"{a['count']} x {a['name']}" for a in p["actors"])+f" | {p['total']} |" for p in proposals["proposals"]]
    (ROOT/"docs/ENEMY_PLACEMENT_REVIEW.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
    print(f"{len(groups)} imported groupings; {len(vanilla)} vanilla setups; {len(proposals['proposals'])} Night approaches (all 2–4 actors).")
    print(WORKBOOK)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("command",choices=("export","import","accept-placements"));parser.add_argument("--refresh",action="store_true");args=parser.parse_args()
    if args.command=="export":export(args.refresh)
    elif args.command=="accept-placements":
        value=accept_placements();print(f"{len(value['groups'])} group placement rows resolved; exact notes retained. Next daytime generation consumes these rules; Night choices remain separate.")
    else:
        native.write(CHOICES,dict(schema=1,status="owner_review_not_installed",choices=read_choices()))
        print("Exact placement/wave choices saved to planning JSON; no runtime package changed.")
