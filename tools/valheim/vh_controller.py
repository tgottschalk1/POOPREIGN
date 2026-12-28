"""A Valheim creature's AnimatorController (offline, UnityPy): layers, states with their clips (blend tree children with
thresholds and the blend parameter), and every transition with its conditions - so an attack trigger from the item
data ("punch", "throw", "swing_logv") resolves to the state and clip it plays, and locomotion to its blend tree.

    tools/.venv/Scripts/python.exe tools/valheim/vh_controller.py Assets/Characters/Troll/Troll.prefab
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vh_unity as vu  # noqa: E402

MODES = {1: "if", 2: "ifnot", 3: "greater", 4: "less", 6: "equals", 7: "notequal"}


def _d(x):
    return x["data"] if isinstance(x, dict) and "data" in x else x


def controller(prefab_path, env=None):
    env = env or vu.load_for(prefab_path)
    root = vu.prefab(env, prefab_path)
    anim = None
    for go, _ in vu.walk(root):
        for c in vu.components(go):
            r = c.deref()
            if r.type.name == "Animator":
                anim = r
                break
        if anim:
            break
    ctr = anim.read().m_Controller.deref()
    if ctr.type.name == "AnimatorOverrideController":  # base controller + clip overrides
        ov = ctr.read_typetree()
        base = ctr.read().m_Controller.deref()
        overrides = {}
        for pair in ov.get("m_Clips", []):
            try:
                o = ctr.assets_file.objects[pair["m_OriginalClip"]["m_PathID"]].peek_name() if pair["m_OriginalClip"]["m_FileID"] == 0 else None
                n = ctr.assets_file.objects[pair["m_OverrideClip"]["m_PathID"]].peek_name() if pair["m_OverrideClip"]["m_FileID"] == 0 else None
            except Exception:  # noqa: BLE001
                o = n = None
            if o and n:
                overrides[o] = n
        ctr = base
    else:
        overrides = {}
    ct = ctr.read_typetree()
    tos = {h: p for h, p in ct["m_TOS"]}
    clip_names = []
    for p in ct["m_AnimationClips"]:
        try:
            clip_names.append(overrides.get(ctr.read().m_AnimationClips[len(clip_names)].deref().peek_name(),
                                            ctr.read().m_AnimationClips[len(clip_names)].deref().peek_name()))
        except Exception:  # noqa: BLE001
            clip_names.append(None)
    c = ct["m_Controller"]
    params = []
    vals = _d(c["m_Values"])
    for v in vals["m_ValueArray"]:
        v = _d(v)
        params.append({"name": tos.get(v["m_ID"], str(v["m_ID"])), "type": v["m_Type"]})
    layers = []
    for li, layer in enumerate(c["m_LayerArray"]):
        layer = _d(layer)
        sm = _d(c["m_StateMachineArray"][layer["m_StateMachineIndex"]])
        states = []
        for st in sm["m_StateConstantArray"]:
            st = _d(st)
            clips = []
            blend = None
            for bt in st["m_BlendTreeConstantArray"]:
                bt = _d(bt)
                nodes = [_d(n) for n in bt["m_NodeArray"]]
                where = {}  # child node -> its blend threshold (1D) or [x, y] position (2D) in its parent
                for node in nodes:
                    th = _d(node.get("m_Blend1dData", {})).get("m_ChildThresholdArray", [])
                    pos = _d(node.get("m_Blend2dData", {})).get("m_ChildPositionArray", [])
                    for k, ci in enumerate(node.get("m_ChildIndices", [])):
                        if k < len(pos):
                            where[ci] = [pos[k]["x"], pos[k]["y"]]
                        elif k < len(th):
                            where[ci] = th[k]
                for i, node in enumerate(nodes):
                    if blend is None and node.get("m_BlendEventID") not in (None, 4294967295):
                        blend = tos.get(node["m_BlendEventID"])
                        blend_y = tos.get(node.get("m_BlendEventYID"))
                        if blend_y:
                            blend = [blend, blend_y]
                    cid = node["m_ClipID"]
                    if cid not in (-1, 4294967295):
                        clips.append({"clip": clip_names[cid] if cid < len(clip_names) else None, "threshold": where.get(i),
                                      "duration": node.get("m_Duration")})  # clip length / the child's time scale
            trans = []
            for tr in st["m_TransitionConstantArray"]:
                trans.append(_transition(_d(tr), tos))
            states.append({"name": tos.get(st["m_NameID"], f"#{st['m_NameID']}"), "speed": st["m_Speed"],
                           "speed_param": tos.get(st.get("m_SpeedParamID")), "loop": bool(st.get("m_Loop", 0)), "blend": blend,
                           "clips": clips, "transitions": trans})
        any_state = [_transition(_d(tr), tos) for tr in sm.get("m_AnyStateTransitionConstantArray", [])]
        names = [s["name"] for s in states]
        for tr in any_state:
            tr["to"] = names[tr["dst"]] if 0 <= tr["dst"] < len(names) else None
        for s in states:
            for tr in s["transitions"]:
                tr["to"] = names[tr["dst"]] if 0 <= tr["dst"] < len(names) else None
        layers.append({"name": tos.get(layer["m_Binding"], f"layer{li}"), "default": names[sm.get("m_DefaultState", 0)] if names else None,
                       "states": states, "any_state": any_state})
    return {"name": ct["m_Name"], "params": params, "layers": layers}


def _transition(tr, tos):
    conds = []
    for cd in tr.get("m_ConditionConstantArray", []):
        cd = _d(cd)
        conds.append({"mode": MODES.get(cd["m_ConditionMode"], cd["m_ConditionMode"]), "param": tos.get(cd["m_EventID"], str(cd["m_EventID"])),
                      "threshold": cd.get("m_EventThreshold")})
    return {"dst": tr["m_DestinationState"], "conditions": conds, "duration": tr.get("m_TransitionDuration"),
            "exit_time": tr.get("m_ExitTime") if tr.get("m_HasExitTime") else None}


def trigger_clips(ctl):
    """{trigger parameter: [(layer, state, [clips])]} for every transition a trigger starts."""
    out = {}
    for layer in ctl["layers"]:
        by_name = {s["name"]: s for s in layer["states"]}
        for tr in layer["any_state"] + [t for s in layer["states"] for t in s["transitions"]]:
            for cd in tr["conditions"]:
                if cd["mode"] == "if" and tr["to"] in by_name:
                    st = by_name[tr["to"]]
                    out.setdefault(cd["param"], [])
                    entry = (layer["name"], st["name"], [x["clip"] for x in st["clips"]])
                    if entry not in out[cd["param"]]:
                        out[cd["param"]].append(entry)
    return out


if __name__ == "__main__":
    ctl = controller(sys.argv[1])
    for layer in ctl["layers"]:
        print("LAYER", layer["name"], "default", layer["default"])
        for s in layer["states"]:
            print("  ", s["name"], s["blend"], [(x["clip"], x["threshold"]) for x in s["clips"]], s["speed"], s["speed_param"])
    print("params", [p["name"] for p in ctl["params"]])
    print(json.dumps(trigger_clips(ctl), indent=0)[:4000])
