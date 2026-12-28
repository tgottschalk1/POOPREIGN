"""Export Boss Lab Nightlord test graphs and visible content blockers."""
import argparse
import json
from pathlib import Path

import difficulty
import native_encounters as native
import nightlord_designs as nd
import nightlord_graph as graph


def write_status(entries):
    target = native.ROOT / "docs/NIGHTLORD_IMPLEMENTATION_STATUS.md"
    previous = target.read_text(encoding="utf8") if target.exists() else ""
    history = previous[previous.index("## Claude:"):] if "## Claude:" in previous else ""
    ready = sum(e["ready"] for e in entries)
    experimental = sum(bool(e.get("experimental_actors")) for e in entries)
    lines = ["# Custom Nightlord content readiness - 2026-11-02", "",
             f"**{ready}/{len(entries)} Boss Lab graphs ready**: {ready-experimental} use available complete contracts; "
             f"{experimental} include existing PARTIAL imports and are explicitly experimental manual tests. "
             f"{len(entries)-ready} remain blocked by named actors or source encounter mechanics. "
             "No partial import was promoted into the native expedition pool.", "",
             "Owner play-test revisions include shorter approach groups and explicit Night/POI placements. "
             "See [NIGHTLORD_ENCOUNTER_CHOICES.md](NIGHTLORD_ENCOUNTER_CHOICES.md) and the custom workbook. "
             "Boss Lab data refreshes with F12. The owner authorized closed-game builds and controlled offline checks. "
             "Custom final activation stays off, and native gameplay/completion verification is pending.", "",
             "| Approved design | Placement | Boss Lab readiness / first blocker |", "|---|---|---|"]
    for e in entries:
        status = ("READY (experimental): " + ", ".join(e["experimental_actors"]) if e.get("experimental_actors") else "READY") if e["ready"] else e["reason"]
        lines.append("| " + e["name"] + " | " + e.get("placement","custom_nightlord") + " | " + status.replace("|", "/") + " |")
    lines += ["", "The first blocker can hide further dependencies; the workbook keeps the complete missing/held list. "
              "Full source recipes and original rows remain in Source Archive. A ready test graph certifies installed "
              "actor/controller availability and choreography, not gameplay fidelity or native final completion.", "",
              "Sif was relocated from native c5210 to private c9521; original Dancing Lion assets are accessible again. "
              "Rathalos/MHW files remain untouched. Goblin Party completed a controlled live check: 500 Fulings and nine fixed Tungs; "
              "this checked spawning/transitions, not combat balance. See extracted/poopreign/goblin_party_live_check.json.", "", history]
    target.write_text("\n".join(lines).rstrip()+"\n", encoding="utf8")


def export(seed=201030):
    availability = None
    if native.OWNED.exists():
        # Owned generated NPC/helper rows must never become the next build's
        # source identities. Lab export remains usable after native install.
        index = next(r for r in native.read(native.OWNED)["files"] if r["path"] == "data/poopreign/installed_rows.json")
        if native.digest(index["backup"]) != index["previous"]:
            raise ValueError("Preserved source availability index changed")
        availability = native.read(index["backup"])
    compiler = native.Compiler(seed, mode="universal", availability=availability)
    ratings = difficulty.read(difficulty.RATINGS)["entries"]
    entries = []
    for design in difficulty.read(nd.DESIGNS)["entries"]:
        row = dict(id=design["id"], name=design["name"], description=design.get("description", ""),
                   source_design=design, placement=design.get("placement", "custom_nightlord"), ready=False, reason="", graph=None)
        try:
            experimental = set()
            plan = graph.prepare(design, compiler.actor_entries, lambda pool,key: compiler.rng(key).choice(pool),
                                 max_active=compiler.config.get("nightlord",{}).get("custom_pool",{}).get("max_active_actors",256))
            for segment in plan["segments"]:
                entry = dict(id=design["id"],enabled=True,status="IMPLEMENTED",difficulty=design["difficulty"],spawn=dict(stages=[dict(actors=segment["actors"])]))
                if why := compiler.eligibility(entry,final=True,lab_only=True):
                    raise ValueError(why)
                for member in compiler.parts_for(entry):
                    d = compiler.defs[member["registry"]]
                    difficulty.profile(d,ratings)
                    if str(d.get("status", "")).upper() == "PARTIAL" or d["id"] in native.LAB_NIGHTLORDS:
                        experimental.add(d["id"])
            plan["source_phases"]={}
            plan["required_members"]={}
            for segment in plan["segments"]:
                for a in segment["actors"]:
                    root = dict(a,count=1)
                    source = dict(spawn=dict(stages=[dict(actors=[root])]))
                    plan["required_members"][a["id"]] = sorted({a["id"],*[m["registry"] for m in compiler.parts_for(source) if m["required"]]})
                    phases=[]
                    id_=a["id"]
                    while id_:
                        d=compiler.defs[id_]
                        name = a.get("label") if id_ == a["id"] and a.get("label") else d.get("display_name",id_)
                        phases.append(dict(id=id_,name=name,members=[id_,*[c["id"] for c in d.get("companions",[])]]))
                        id_=d.get("successor",{}).get("id")
                    plan["source_phases"][a["id"]]=phases
            warning = "Experimental existing imports: " + ", ".join(sorted(experimental)) + ". Manual testing only; native final eligibility stays unchanged." if experimental else ""
            row.update(ready=True,graph=plan,reason=warning,experimental_actors=sorted(experimental))
            if warning:
                row["description"] += "\n" + warning
        except (ValueError,KeyError) as error:
            row["reason"]=str(error)
        entries.append(row)
    target=native.ROOT/"data/poopreign/nightlord_lab.json"
    native.write(target,dict(schema=1,seed=seed,comment="Boss Lab tests only; no expedition rewards, progression or custom-pool activation.",entries=entries))
    write_status(entries)
    print(f"Nightlord test tab: {len(entries)} designs; {sum(e['ready'] for e in entries)} ready; source blockers retained. {target}")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed",type=int,default=201030)
    export(parser.parse_args().seed)
