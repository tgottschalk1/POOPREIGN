"""Owner placement overrides shared by workbook and universal native selection."""
from copy import deepcopy
import math

import nightlord_designs as nd
import universal_pools


def entries(defs=None):
    defs = defs if defs is not None else universal_pools.definitions()
    result = []
    for d in universal_pools.read(nd.DESIGNS)["entries"]:
        placement = d.get("placement", "custom_nightlord")
        if d.get("status") != "APPROVED" or placement == "custom_nightlord":
            continue
        if placement not in ("night1", "night2", "poi"):
            raise ValueError("Unknown owner-authored encounter placement: " + placement)
        stages = deepcopy(d["stages"])
        # Explicit root formations, independent of how many original boss parts
        # the POI happened to have. Authored 50-body fights never stack at one point.
        for s in stages:
            values = []
            for actor in s["actors"]:
                for _ in range(actor["count"]):
                    n = len(values)
                    radius, angle = 3.5*math.sqrt(n), n*2.39996323
                    offset = actor.get("offset", [0,0])
                    values.append({**actor, "count": 1, "offset": [offset[0]+radius*math.cos(angle),offset[1]+radius*math.sin(angle)]})
            s["actors"] = values
        pending = [a.get("missing", a.get("unspecified", "")) for s in stages for a in s["actors"] if "id" not in a]
        unknown = [a["id"] for s in stages for a in s["actors"] if "id" in a and a["id"] not in defs]
        incomplete = [a["id"] for s in stages for a in s["actors"] if "id" in a and a["id"] in defs and
                      (not defs[a["id"]].get("spawnable") or str(defs[a["id"]].get("status", "")).upper() not in ("PLAYABLE","EXISTING","IMPLEMENTED_PENDING_USER_TEST","COMPLETE"))]
        why = sorted(set(pending+unknown+incomplete))
        row = dict(id="authored."+placement+"."+d["id"].split("custom.nightlord.",1)[1],
                   name=d["name"], authored_source=d["id"], authored_custom=True, placement=placement,
                   status="PENDING_DEPENDENCIES" if why else "IMPLEMENTED", enabled=not why,
                   difficulty=d["difficulty"], weight=d.get("weight",1), category="night" if placement.startswith("night") else "poi_miniboss",
                   pools=["boss",placement], health_bar=d["name"], spawn=dict(type="encounter",stages=stages),
                   active_actor_budget=128, rating_basis="owner play-test placement and group rating", pending_dependencies=why)
        if placement.startswith("night"):
            row["night_only"] = True
        else:
            row.update(locations=["poi_boss"], rare_probability=d.get("rare_probability", .01), owner_any_poi=True)
        result.append(row)
    return result
