"""MHW hunter weapon action graphs (hm/wp/wpNN/wpNN_action.fsm, own XFS reader tools/mhw/mhw_xfs.py) -> JSON + text.

Every node of the graph: its name (Japanese, as authored), its process (Action_WNN = an action number of the weapon's
action table, LinkMotion_WNN = a motion of the weapon bank played as a link), and its outgoing links with the
condition that gates them. A condition is a small operator tree over named FSM properties of cFSMPl_WNN; the property
names are the inputs (△ Triangle/Y, ○ Circle/B, × Cross/A, □ Square/X, R2 / R1 / L2, レバー stick, キープ held,
溜め解放 charge released ...) or state flags (フェイズ0/1 = before / after a point of the motion, 抜刀 drawn ...).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_fsm.py [wp01 ...]   (default: all 14)
      -> extracted/mhw/hunter/wpNN_fsm.json, wpNN_fsm_dump.txt
"""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_xfs  # noqa: E402

FILES = ROOT / "extracted/mhw/files/hm/wp"
OUT = ROOT / "extracted/mhw/hunter"


def props(node, out):
    """property names of a condition tree, in order"""
    if isinstance(node, dict):
        v = node.get("mVariable")
        if isinstance(v, dict) and v.get("mPropertyName"):
            out.append(v["mPropertyName"])
        for k in ("mpChildList",):
            if k in node:
                props(node[k], out)
    elif isinstance(node, list):
        for x in node:
            props(x, out)
    return out


def condition(tree):
    root = tree.get("mpRootNode") or {}
    return {"op": root.get("mOperator", 0), "props": props(root.get("mpChildList"), [])}


def read(wp):
    d = mhw_xfs.read(str(FILES / wp / f"{wp}_action.fsm"))
    conds = {t["mName"]["mId"]: condition(t) for t in d["root"]["mpConditionTree"]["mpTreeList"]}
    nodes = []
    for n in d["root"]["mpRootCluster"]["mpNodeList"]:
        procs = n.get("mpProcessList")
        procs = procs if isinstance(procs, list) else [procs] if procs else []
        proc = []
        for p in procs:
            par = p.get("mpParameter") or {}
            if "ActionNo" in par:
                proc.append({"kind": "action", "container": p["mContainerName"], "action": par["ActionNo"]["EnumValue"]})
            elif "MotionNo" in par:
                proc.append({"kind": "link", "container": p["mContainerName"], "motion": par["MotionNo"],
                             "motion_phase1": par.get("MotionNo_Phase1", -1)})
            else:
                proc.append({"kind": "other", "container": p.get("mContainerName"), "param": par})
        links = n.get("mpLinkList")
        links = links if isinstance(links, list) else [links] if links else []
        nodes.append({"id": n["mId"], "name": n["mName"], "procs": proc,
                      "links": [{"to": l["mDestinationNodeId"],
                                 "cond": conds.get(l["mConditionId"]) if l.get("mExistCondition") else None,
                                 "cond_id": l["mConditionId"] if l.get("mExistCondition") else None} for l in links],
                      "from_all": conds.get(n["mConditionTrainsitionFromAllId"]) if n.get("mExistConditionTrainsitionFromAll") else None})
    return {"wp": wp, "owner": d["root"]["mOwnerObjectName"], "initial": d["root"]["mpRootCluster"]["mInitialStateId"],
            "nodes": nodes, "conditions": {str(k): v for k, v in conds.items()}}


def dump(doc):
    lines = [f"{doc['owner']}: {len(doc['nodes'])} nodes, {len(doc['conditions'])} conditions"]
    for n in doc["nodes"]:
        pr = ", ".join(f"{p['container']}({p['kind']} {p.get('action', p.get('motion'))})" for p in n["procs"])
        lines.append(f"NODE {n['id']} '{n['name']}' {pr}" + (f"  FROM ALL if {n['from_all']}" if n["from_all"] else ""))
        for l in n["links"]:
            c = l["cond"]
            lines.append(f"   -> {l['to']}" + (f" if OP{c['op']}({', '.join(c['props'])})" if c else " (always)"))
    return "\n".join(lines) + "\n"


def main():
    wps = sys.argv[1:] or [f"wp{i:02d}" for i in range(14)]
    for wp in wps:
        doc = read(wp)
        (OUT / f"{wp}_fsm.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False), encoding="utf-8")
        (OUT / f"{wp}_fsm_dump.txt").write_text(dump(doc), encoding="utf-8")
        acts = sorted({p["action"] for n in doc["nodes"] for p in n["procs"] if p["kind"] == "action"})
        print(f"{wp}: {len(doc['nodes'])} nodes, {len(acts)} actions, "
              f"{sum(1 for n in doc['nodes'] for p in n['procs'] if p['kind'] == 'link')} link motions")


if __name__ == "__main__":
    main()
