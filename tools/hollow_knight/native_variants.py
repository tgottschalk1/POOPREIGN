"""Create variation-specific Nightreign hit data from source collider catalogues."""
import copy
import json
from pathlib import Path

from build_encounters import PROFILES, build as build_encounter

NPC_BASE = 68421500
THINK_BASE = 68421500
VARIATION_BASE = 84620
ATK_BASE = 684217000
PROJECTILE_JUDGE = 100
PROJECTILE_BULLET = 68421100
SOURCE_SCALE = .45
ACTOR_SPAWNS = {
    "sisters_of_battle": [-9.0, 0.0, 9.0],
    "watcher_knights": [-15.0, -9.0, -3.0, 3.0, 9.0, 15.0],
}


def _clear_hits(values):
    for index in range(16):
        values[f"hit{index}_Radius"] = 0.0
        values[f"hit{index}_DmyPoly1"] = -1
        values[f"hit{index}_DmyPoly2"] = -1


def _rotated_box_points(shape):
    cx, cy, _ = shape["center"]
    sx, sy = shape["size"]
    q = shape["rotation"]
    z, w = q[2], q[3]
    out = []
    for dx in (-sx/2, sx/2):
        for dy in (-sy/2, sy/2):
            x = (1-2*z*z)*dx - 2*z*w*dy
            y = 2*z*w*dx + (1-2*z*z)*dy
            out.append((cx+x, cy+y))
    return out


def _body_dimensions(entry):
    points = []
    for shape in entry.get("colliders", []):
        if shape["type"] == "BoxCollider2D":
            points.extend(_rotated_box_points(shape))
        elif shape["type"] == "PolygonCollider2D":
            points.extend((p[0], p[1]) for path in shape.get("paths", []) for p in path)
        elif shape["type"] == "CircleCollider2D":
            x, y, _ = shape["center"]
            r = shape["radius"]
            points.extend(((x-r,y-r),(x+r,y+r)))
    if not points:
        return None
    return {"foot":-min(p[1] for p in points)*SOURCE_SCALE,
            "hitRadius": max(.05, (max(p[0] for p in points)-min(p[0] for p in points))*.5*SOURCE_SCALE),
            "hitHeight": max(.1, (max(p[1] for p in points)-min(p[1] for p in points))*SOURCE_SCALE)}


def generate(base_spec_path, model_path, output_dir):
    """Return param rows and model dummies; update generated combat manifests.

    Every source fight receives a separate NPC row and BehaviorParam variation,
    while sharing the invisible c8421 model/animation host. Attack judges without
    a source shape are emitted with no active capsule instead of inheriting PV's
    unrelated attack geometry.
    """
    base = json.loads(Path(base_spec_path).read_text(encoding="utf-8"))
    model_path = Path(model_path)
    model = json.loads(model_path.read_text(encoding="utf-8"))
    rows = base["rows"]
    npc_template = copy.deepcopy(next(r for r in rows if r["param"] == "NpcParam" and r["id"] == 68421000))
    think_template = copy.deepcopy(next(r for r in rows if r["param"] == "NpcThinkParam" and r["id"] == 68421000))
    atk_templates = {r["id"] - 684210000: copy.deepcopy(r) for r in rows
                     if r["param"] == "AtkParam_Npc" and 684210000 <= r["id"] < 684210100}
    behavior_templates = {r["set"]["behaviorJudgeId"]: copy.deepcopy(r) for r in rows
                          if r["param"] == "BehaviorParam" and r["set"]["variationId"] == 84210}
    judge_by_name = {r["name"].removeprefix("Pure Vessel "): judge
                     for judge, r in atk_templates.items() if "name" in r}
    if not atk_templates or not behavior_templates or 0 not in atk_templates:
        raise ValueError("Pure Vessel base combat rows do not expose the expected attack judges")

    next_dummy = max((int(d["id"]) for d in model.get("dummies", [])), default=99) + 1
    new_dummies = []
    added_rows = []
    variants = {}
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    for index, key in enumerate(PROFILES):
        combat_path = build_encounter(key, False)
        combat = json.loads(combat_path.read_text(encoding="utf-8"))
        variation = VARIATION_BASE + index
        npc_id = NPC_BASE + index * 100
        think_id = THINK_BASE + index * 100
        catalogue = combat["source_hitbox_catalog"]
        actor = combat.get("source_actor", "")
        capsules_by_judge = {judge: [] for judge in atk_templates}
        body = catalogue.get(actor)
        # Watcher starts dormant with DamageHero=0; Roar End enables 1.
        if body and (int(body.get("damage", 0)) > 0 or key=='watcher_knights'):
            capsules_by_judge[0].extend(body.get("native_capsules", []))

        # Each native judge belongs to one source damage window. Never union
        # unrelated source attacks into a shared Pure Vessel judge.
        body_dimensions = _body_dimensions(body) if body else None
        foot=body_dimensions['foot'] if body_dimensions else 0.
        combat['sprite_origin_y']=foot
        judge=1
        for steps in combat['plans'].values():
            for step in steps:
                if not step.get('hit'):continue
                capsules_by_judge[judge]=[dict(c,a=[c['a'][0],c['a'][1]+foot,c['a'][2]],b=[c['b'][0],c['b'][1]+foot,c['b'][2]])
                    for entry in step.get('source_hitboxes',[]) for c in entry.get('native_capsules',[])]
                step['native_judge']=judge
                judge+=1
        capsules_by_judge[0]=[dict(c,a=[c['a'][0],c['a'][1]+foot,c['a'][2]],b=[c['b'][0],c['b'][1]+foot,c['b'][2]]) for c in capsules_by_judge[0]]
        npc = copy.deepcopy(npc_template)
        npc["id"] = npc_id
        npc["name"] = combat["title"] + " source-shaped combat proxy"
        npc["set"]["behaviorVariationId"] = variation
        npc["set"]["chrHitRadius"]=.001
        npc["set"]["chrHitHeight"]=.001
        npc["set"]["hp"] = max(1000, int(combat.get("source_hp", 100)) * 10)
        dimensions = _body_dimensions(body) if body else None
        if dimensions:
            npc["set"].update({k:v for k,v in dimensions.items() if k!='foot'})
        think = copy.deepcopy(think_template)
        think["id"] = think_id
        added_rows.extend((npc, think))

        for judge in sorted(capsules_by_judge):
            template=atk_templates[0]
            attack = copy.deepcopy(template)
            attack_id = ATK_BASE + index * 1000 + judge
            attack["id"] = attack_id
            attack["name"] = f"{combat['title']} source judge {judge}"
            values = attack["set"]
            _clear_hits(values)
            # Match the project's existing provisional Nightreign damage and
            # dodge/guard/Deflect flags. Source collider geometry is per-fight.
            shape_list = capsules_by_judge.get(judge, [])
            unique = {}
            for capsule in shape_list:
                key_capsule = tuple(round(float(x), 5) for x in
                    [*capsule["a"], *capsule["b"], capsule["radius"]])
                unique[key_capsule] = capsule
            shape_list = list(unique.values())[:16]
            for slot, capsule in enumerate(shape_list):
                a_id, b_id = next_dummy, next_dummy + 1
                next_dummy += 2
                for dummy_id, point in ((a_id, capsule["a"]), (b_id, capsule["b"])):
                    new_dummies.append({"id": dummy_id, "bone": 0, "position": point,
                        "forward": [0, 0, -1], "up": [0, 1, 0]})
                values[f"hit{slot}_Radius"] = float(capsule["radius"])
                values[f"hit{slot}_DmyPoly1"] = a_id
                values[f"hit{slot}_DmyPoly2"] = b_id
            attack["set"] = values
            added_rows.append(attack)

            behavior = copy.deepcopy(behavior_templates[0])
            behavior["set"]["behaviorJudgeId"]=judge
            behavior["id"] = 200000000 + variation * 1000 + judge
            behavior["set"]["variationId"] = variation
            behavior["set"]["refId"] = attack_id
            added_rows.append(behavior)

        # The shared TAE projectile event uses judge 100 and Bullet 68421100.
        projectile = copy.deepcopy(behavior_templates[PROJECTILE_JUDGE])
        projectile["id"] = 200000000 + variation * 1000 + PROJECTILE_JUDGE
        projectile["set"]["variationId"] = variation
        projectile["set"]["refType"] = 1
        projectile["set"]["refId"] = PROJECTILE_BULLET
        added_rows.append(projectile)

        combat["model"] = "c8421"
        combat["npc"] = npc_id
        combat["think"] = think_id
        arena=json.loads((Path(__file__).resolve().parents[2]/"data/arenas"/f"hollow_knight_{key}.json").read_text())
        width=arena["half_width"]
        offsets={"sisters_of_battle":[-width*.6,0,width*.6],"watcher_knights":[width*t for t in [-.75,-.45,-.15,.15,.45,.75]]}
        combat["actor_spawns"] = offsets.get(key,[min(4.,width*.6)])
        combat["max_active_actors"]=2 if key=="watcher_knights" else (3 if key=="sisters_of_battle" else 1)
        for row in added_rows:
            if row.get('param')=='AtkParam_Npc' and row.get('id',0)>=ATK_BASE+index*1000:
                row['set']['knockbackDist']=0.
                if row['id']==ATK_BASE+index*1000:row['set']['isDisableParry']=1
        target = out_dir / ("encounter_" + key) / "combat.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(combat, indent=2), encoding="utf-8")
        variants[key] = {"npc": npc_id, "think": think_id, "variation": variation,
                         "actor_spawns":combat["actor_spawns"],"combat": str(target), "source_attack_judges": {
                             str(j): len(capsules_by_judge[j]) for j in sorted(capsules_by_judge)}}

    model["dummies"].extend(new_dummies)
    model_path.write_text(json.dumps(model), encoding="utf-8")
    return added_rows, new_dummies, variants
