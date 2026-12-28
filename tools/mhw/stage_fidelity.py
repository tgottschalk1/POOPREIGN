"""Collect completed MHW builds under extracted/mhw/fidelity22. No live writes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import mhw_roster
from mhw_tree import ROOT, OUT
sys.path.insert(0, str(ROOT / "tools"))
import death_mist
import validate_roster


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def stage(work):
    report = read(work/"build_report.json")
    em, dst = report["model"], report["dst"]
    if report["status"] != "staged" or dst != mhw_roster.entry(em)["dst"]:
        raise ValueError(work)
    source = next((work/"bosses/MHW").glob("*/boss.json")).parent
    folder = OUT/"bosses/MHW"/source.name
    ai = read(source/"ai.json")
    clips = {c["id"]: c for c in read(source/"animations.json")["animations"]}
    requests = [c["request"] for c in clips.values()]
    assert min(requests) > 0 and len(set(requests)) == len(clips)
    assert report["physics"] == "fitted-capsules"
    errors = validate_roster.controller_errors(source, read(source/"boss.json"))
    if errors:
        raise ValueError(errors)
    # Rebuilds must not undo the newer live NPC balance and capsule rows.
    spec = read(work/"spec.json")
    current = read(ROOT/f"extracted/sekiro/roster_specs/{dst}.json")
    fixed = {(r["param"], r["id"]): r for r in current["rows"] if r["param"] in {"NpcParam", "NpcThinkParam"}}
    assert fixed and len({(r["param"], r["id"]) for r in spec["rows"]}) == len(spec["rows"])
    assert set(fixed) == {(r["param"], r["id"]) for r in spec["rows"] if r["param"] in {"NpcParam", "NpcThinkParam"}}
    spec["rows"] = [fixed.get((r["param"], r["id"]), r) for r in spec["rows"]]
    path = OUT/f"roster_specs/{dst}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(spec, indent=1))
    death_mist.nr("param-check", path)
    shutil.copytree(source, folder, dirs_exist_ok=True)
    package = OUT/"package"
    shutil.copytree(work/"package", package, dirs_exist_ok=True)
    # Use only staged binders, never death_mist.main() or the installed CHR.
    chr_dir = package/"chr"
    deaths = {ai["death"]}
    for phase in ai.get("phases", []):
        deaths.add(read(folder/phase["config"])["death"])
    entries = {}
    for cid in deaths:
        length = max(.5, clips[cid]["duration"])
        end = length-.04
        fade = max(end-death_mist.FADE, length*.55)
        entries[str(cid)] = {"mist": round(max(.1, fade-death_mist.LEAD), 3),
                             "fade": [round(fade, 3), round(end, 3)]}
    config = work/"mist.json"
    config.write_text(json.dumps({"entries": entries}))
    death_mist.nr("flver-death-dummies", chr_dir/f"{dst}.chrbnd.dcx", 16, work/"mist_dummy.json")
    death_mist.nr("tae-death-mist", chr_dir/f"{dst}.anibnd.dcx", death_mist.TEMPLATE, config, work/"mist_tae.json")
    cache = ROOT/f"extracted/mhw/audio/{em}"
    audio = read(cache/f"{dst}_audio.json")
    dest = package/"audio"/dst
    dest.mkdir(parents=True, exist_ok=True)
    for file in {name for events in audio["clips"].values() for e in events for name in e["files"]}:
        shutil.copy2(cache/"wav"/file, dest/file)
    (dest/"audio.json").write_text(json.dumps(audio, indent=1))
    checks = {}
    if (OUT/f"{em}_trees.json").exists():
        for aid, rec in read(OUT/f"{em}_trees.json")["actions"].items():
            action = ai["mhw"]["actions"][aid]
            assert action["kind"] == "chain" and action["name"] == rec["name"], action
            ids = [10000+s["bank"]*1000+s["motion"] for s in rec["sequence"]]
            found = [ai["attacks"][str(action["attack"]+i)] for i in range(len(ids))]
            assert [a["animation"] for a in found] == ids and all(a["source"].removeprefix("AIR ") == rec["name"] for a in found)
            checks[rec["name"]] = {"clips": ids, "air": action["air"],
                                    "hits": [h for h in report["hits"] if h["clip"] in ids]}
    (OUT/f"{em}_audit.json").write_text(json.dumps({"build": work.name, "clips": len(clips), "actions": checks}, indent=1))
    print(em, len(clips), {n: len(c["hits"]) for n,c in checks.items()})


def simulate():
    results = []
    for p in sorted((ROOT/"bosses/MHW").glob("*/boss.json")):
        em = read(p)["source"]["em"]
        base = OUT if (OUT/"bosses/MHW"/p.parent.name/"ai.json").exists() else ROOT
        result = subprocess.check_output([sys.executable, "-B", str(ROOT/"tools/mhw/mhw_think_sim.py"),
                                          em, "--actions", "1500", "--registry", str(base/"bosses")], text=True)
        (OUT/f"{em}_sim.txt").write_text(result)
        results.append(f"{em} {p.parent.name} " + next(l for l in result.splitlines() if "halts" in l))
    (OUT/"after.txt").write_text("\n".join(results)+"\n")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        if arg == "sim":
            simulate()
        else:
            stage(ROOT/"extracted/mhw/build"/arg)
