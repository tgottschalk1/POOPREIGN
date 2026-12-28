"""Build a boss's animations.json (Boss Lab animation test mode list) from the pipeline outputs.

    python ds1_anim_list.py <anim_inventory.json> <export manifest.json> <anim_purposes.json> <out animations.json> [anim_requests.json]

Every converted clip is listed (failed ones too, flagged), with its purpose from the boss's anim_purposes.json -
or "<category> <id> (purpose unconfirmed)" when the purposes file has nothing, so nothing is invented.
"""
import json
import sys


def main(inventory, manifest, purposes, out, requests=None):
    inv = {r["anim_id"]: r for r in json.load(open(inventory))}
    man = json.load(open(manifest))
    pur = json.load(open(purposes))
    names = pur.get("animations", {})
    # NR id the Boss Lab must request to play each clip (nr-graph-remap: attack role or event slot)
    req = {int(k): v for k, v in json.load(open(requests)).items()} if requests else {}

    def category(i):
        for r in pur.get("category_by_range", []):
            if r["from"] <= i <= r["to"]:
                return r["category"]
        return "animation"

    rows = []
    for c in man["clips"]:
        i = c["anim_id"]
        p = names.get(str(i), {})
        name = p.get("name") or f"{category(i)} {i} (purpose unconfirmed)"
        if p and p.get("confidence") not in (None, "confirmed"):
            name += f" [{p['confidence']}]"
        if c["status"] != "ok":
            name += " [CONVERSION FAILED]"
        if requests and i not in req:
            name += " [NO REQUEST SLOT]"
        rows.append({"id": i, "name": name, "duration": round(inv.get(i, {}).get("duration", 0.0), 3),
                     "loop": bool(p.get("loop", False)), "source": f"DSR {c['source_entry']}", "category": category(i),
                     "converted": c["status"] == "ok", "request": req.get(i, -1 if requests else i)})
    json.dump({"_generated_by": "tools/convert/ds1_anim_list.py", "animations": rows}, open(out, "w"), indent=1)
    print(f"{out}: {len(rows)} animations ({sum(r['converted'] for r in rows)} converted)")


if __name__ == "__main__":
    main(*sys.argv[1:6])
