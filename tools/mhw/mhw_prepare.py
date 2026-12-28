"""Offline preparation of the MHW roster (tools/mhw/mhw_roster.py): every import step that needs neither Nightreign
nor MHW running. Owner, 2026-11-05: no agent game testing (and the MHW reference lab launches MHW), so the
action -> motion recordings wait for a lab session the owner allows; everything else is done here.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_prepare.py [em101 em108 ...] [--skip-model] [--force]

Per monster:
1. archive files: em/<em>/00/, its sound set (sound/em/<em>*, sound/wwise/Windows/<em>_*) -> extracted/mhw/files/
2. model / skeleton / textures (mhw_extract) -> extracted/mhw/<em>/
3. think tables with the monster's own action names -> extracted/mhw/thk_dump/<em>/think.json + think_dump.txt
4. report extracted/mhw/prep/<em>.json: motion banks, contexts, think-reachable actions (all ranks), unknown condition
   functions, lab quests (solo arena first), what is still missing
Summary: extracted/mhw/prep/summary.json + MHW_ROSTER_PREP.md (repo root, written by --write-doc).
"""
import argparse
import json
import re
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
sys.path.insert(0, str(ROOT / "tools/mhw/reflab"))
import mhw_roster  # noqa: E402

OUT = ROOT / "extracted/mhw/prep"
FILES = ROOT / "extracted/mhw/files"


def extract_files(em, force=False):
    import mhw_chunk
    base = FILES / "em" / em / "00"
    if base.exists() and any(base.rglob("*.mod3")) and not force:
        return "present"
    done = mhw_chunk.extract([f"^em/{em}/00/", f"^sound/em/{em}", f"^sound/wwise/Windows/{em}_"])
    return f"{len(done)} files"


def model(em, dst, force=False):
    import mhw_extract
    out = ROOT / "extracted/mhw" / em / "model.json"
    if out.exists() and not force:
        return "present"
    mhw_extract.extract(em, dst)
    m = json.loads(out.read_text())
    return {"meshes": len(m["meshes"]), "materials": len(m["materials"]), "textures": len(m["textures"]),
            "height_m": m["height_m"], "bones": len(m["nodes"])}


def reachable(data):
    """Action ids reachable from every context's first node (Combat_Main all ranks), following branches and calls."""
    files = {int(k): v for k, v in data["files"].items()}
    stack = [(int(f), 0) for f in data["contexts"].values()]
    seen, acts = set(), {}
    while stack:
        f, n = stack.pop()
        if (f, n) in seen or n < 0 or n >= len(files.get(f, [])):
            continue
        seen.add((f, n))
        for seg in files[f][n]["segments"]:
            if seg[8] > 0:
                acts.setdefault(seg[8], set()).add(f)
            if seg[6] >= 0:
                stack.append((seg[6], seg[7]))
    return acts


def think(em):
    import mhw_think
    import mhw_thk
    data = mhw_think.export(em)
    out = ROOT / "extracted/mhw/thk_dump" / em
    out.mkdir(parents=True, exist_ok=True)
    (out / "think.json").write_text(json.dumps(data))
    (out / "think_dump.txt").write_text(mhw_think.dump(data))
    names = {int(k): v for k, v in data["action_names"].items()}
    fn = mhw_thk.function_names()
    used_fn = {}
    for nodes in data["files"].values():
        for node in nodes:
            for seg in node["segments"]:
                f = seg[3]
                if f > 2 and mhw_think.register_op(f) is None:
                    used_fn[f] = used_fn.get(f, 0) + 1
    acts = reachable(data)
    ctx_names = {int(k): mhw_think.CONTEXT_NAMES.get(int(k), f"ctx{k}") for k in data["contexts"]}
    return {
        "action_table": mhw_roster.action_table(em), "action_names": len(names),
        "contexts": {str(k): f"{ctx_names[int(k)]} -> thk{v:02d}" for k, v in data["contexts"].items()},
        "reachable_actions": {str(a): names.get(a, "?") for a in sorted(acts)},
        "unnamed_actions": sorted(a for a in acts if a not in names),
        "functions": {f"{f:X}": [fn.get(f, "?"), k] for f, k in sorted(used_fn.items())},
        "unknown_functions": sorted(f"{f:X}" for f in used_fn if fn.get(f, "?") == "?"),
    }


def motion_banks(em):
    """LMT bank -> motion count (header offsets only; decoding every track is the builder's job)."""
    import struct
    out = {}
    for p in sorted((FILES / "em" / em / "00" / "mot").glob("*/*.lmt")):
        data = p.read_bytes()
        if data[:4] != b"LMT\0":
            out[p.stem] = "not an LMT"
            continue
        count = struct.unpack_from("<H", data, 6)[0]
        out[p.stem] = sum(1 for o in struct.unpack_from(f"<{count}Q", data, 0x10) if o)
    return out


def lab_quests(game_id):
    try:
        import find_quests
    except Exception as e:  # noqa: BLE001  (pycryptodome missing)
        return f"unavailable: {e}"
    found = [(q, st, mons) for q, st, mons in find_quests.quests() if any(t == game_id for t, _ in mons)]
    solo = [q for q, st, mons in found if len(mons) == 1]
    arena = [q for q, st, mons in found if len(mons) == 1 and st in (201, 202)]
    return {"solo_arena": arena[:5], "solo": solo[:8], "any": [q for q, *_ in found][:8], "count": len(found)}


def sounds(em):
    return sorted(p.name for p in (FILES / "sound").rglob(f"{em}*") if p.is_file())


def prepare(e, skip_model=False, force=False):
    em, rep = e["em"], {**e}
    for step, fn in (("files", lambda: extract_files(em, force)),
                     ("model", (lambda: "skipped") if skip_model else (lambda: model(em, e["dst"], force))),
                     ("think", lambda: think(em)),
                     ("motion_banks", lambda: motion_banks(em)),
                     ("sounds", lambda: sounds(em)),
                     ("lab_quests", lambda: lab_quests(e["game_id"]))):
        try:
            rep[step] = fn()
        except Exception as ex:  # noqa: BLE001  (one monster's failure must not stop the batch)
            rep[step] = {"error": f"{type(ex).__name__}: {ex}", "trace": traceback.format_exc()[-1500:]}
            print(f"{em} {step}: {type(ex).__name__}: {ex}", flush=True)
    rec = ROOT / f"extracted/mhw/reflab/{em}_actions.json"
    rep["recorded_actions"] = len(json.loads(rec.read_text())) if rec.exists() else 0
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{em}.json").write_text(json.dumps(rep, indent=1))
    t = rep.get("think", {})
    print(f"{em} {e['name']}: files {rep.get('files')}, model {'ok' if isinstance(rep.get('model'), (dict, str)) and 'error' not in rep.get('model', {}) else 'ERR'}, "
          f"{len(t.get('reachable_actions', {})) if isinstance(t, dict) else '?'} reachable actions, "
          f"banks {len(rep.get('motion_banks') or {}) if isinstance(rep.get('motion_banks'), dict) else '?'}", flush=True)
    return rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ems", nargs="*")
    ap.add_argument("--skip-model", action="store_true")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    todo = [mhw_roster.entry(x) for x in a.ems] if a.ems else [dict(zip(mhw_roster.FIELDS, r)) for r in mhw_roster.ROSTER
                                                               if r[2] not in ("em002",)]
    summary = {}
    for e in todo:
        r = prepare(e, a.skip_model, a.force)
        summary[e["em"]] = {k: r.get(k) for k in ("key", "name", "dst", "dlc", "recorded_actions")}
        summary[e["em"]]["reachable"] = len(r["think"]["reachable_actions"]) if isinstance(r.get("think"), dict) and "reachable_actions" in r["think"] else None
        summary[e["em"]]["errors"] = [k for k, v in r.items() if isinstance(v, dict) and "error" in v]
    old = json.loads((OUT / "summary.json").read_text()) if (OUT / "summary.json").exists() else {}
    old.update(summary)
    (OUT / "summary.json").write_text(json.dumps(old, indent=1))


if __name__ == "__main__":
    main()
