"""Refresh reviewed controller/paired-state repairs in existing staged DS2/DS3 packages.

Does not install anything. Asset conversion is intentionally left to the builders.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_ds3_enemy as builder
import ds3_ai
from ds3_common import OUT, ROOT, nrtool, read_json, write_json


def cooldown_weights(ai):
    branches = ds3_ai.resolve(ai["source_goal"])
    name = ai["source_goal_name"]
    path = next((p for n, p, _ in branches if n == name), None)
    if path is None:
        path = ds3_ai.scripts().get(name)
    if path is None:
        candidates = [ds3_ai.COMMON / ai["source_script"],
                      *sorted((OUT / "ai_maps").glob(f"*/{ai['source_script']}"))]
        path = next((p for p in candidates if p.exists() and name in ds3_ai.disassemble(p)), None)
    if path is None:
        raise ValueError(f"Cannot resolve recorded source goal {name} ({ai['source_script']})")
    funcs = ds3_ai.bb_ai.functions(ds3_ai.disassemble(path))
    if f"{name}:Activate" in funcs:
        funcs.update({k.split(":", 1)[1]: v for k, v in list(funcs.items()) if k.startswith(f"{name}:")})
    context = dict(ai["evaluation"]["context"])
    context["numbers"] = {float(k): v for k, v in context.get("numbers", {}).items()}
    ctx = ds3_ai.goal_eval.Context(**context)
    body = funcs[ai.get("source_activate", "Activate")]
    out = {}
    for p in ds3_ai.goal_eval.run(body, ctx)[0]:
        for e in p.events:
            if e["call"] == "SetCoolTime" and e.get("weight", 0) > 0:
                ratio = e.get("cooled_weight", 0) / e["weight"]
                key = str(e["anim"])
                out[key] = min(out.get(key, ratio), ratio)
    return {k: round(v, 6) for k, v in out.items()}


def latest(base, dst):
    candidates = [w for w in base.glob(f"{dst}-*") if (w / "install_payload.json").exists()
                  and read_json(w / "build_report.json").get("status") in ("staged", "installed")]
    return max(candidates)


def refresh(game):
    for cfg in read_json(ROOT / f"data/{game}_roster.json")["models"]:
        dst = cfg["dst"]
        work = latest(ROOT / f"extracted/{game}/build", dst)
        payload = read_json(work / "install_payload.json")
        animations = {a["id"]: a for a in payload["animations"]}
        aliases = {}
        for role in read_json(work / "graph_map.json")["roles"].values():
            sid = role.get("state_id")
            if sid is None or "paired owner" not in role.get("role", "") and "grab owner" not in role.get("role", ""):
                continue
            aliases[str(sid)] = role["to"]
            if sid not in animations:
                animations[sid] = {"id": sid, "name": f"native paired state (original {role['to']})",
                                   "duration": animations[role["to"]]["duration"], "loop": False, "request": -1}
        if aliases:
            write_json(work / "paired_alias_repairs.json", aliases)
            nrtool("tae-import-aliases", Path(payload["stage"]) / f"chr/{dst}.anibnd.dcx",
                   work / "paired_alias_repairs.json", work / "paired_alias_repairs_report.json")
        payload["animations"] = sorted(animations.values(), key=lambda a: a["id"])
        for definition in payload["definitions"].values():
            for ai in [definition[2], *definition[3].values()]:
                if game == "ds3" and "source_cooldown_weights" not in ai:
                    ai["source_cooldown_weights"] = cooldown_weights(ai)
                builder.attach_effects(ai, cfg.get("attack_effects", {}), cfg.get("attack_followups"))
        spec = read_json(work / "spec.json")
        if game == "ds3":
            builder.aim_bullets(spec["rows"])
        write_json(work / "spec.json", spec)
        nrtool("param-check", work / "spec.json")
        write_json(work / "install_payload.json", payload)
        print(f"{game} {cfg['key']}: {work.name} refreshed", flush=True)


if __name__ == "__main__":
    for game in sys.argv[1:] or ["ds3", "ds2"]:
        if game not in ("ds3", "ds2"):
            raise ValueError(game)
        refresh(game)
