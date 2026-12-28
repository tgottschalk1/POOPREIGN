"""Death mist that never ends: every Spawn One Shot FFX 203 must stop inside its death clip (the TAE timeline stops with
the clip, an end past it is never reached and the mist hangs there for good; owner 2026-12-24).
    mist_check.py            check the test copy / POOPREIGN_DST
    mist_check.py --fix      also repair the source binders (mod/chr and extracted/daybreak/*/files/chr) by replacing them:
                             staged copies can be hard links, so a file is never written in place
"""
import json, os, re, shutil, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools"))
import death_mist
DST = Path(os.environ.get("POOPREIGN_DST", "C:/GameMashups/PoopreignTest"))


def durations():
    out = {}
    for bj in ROOT.glob("bosses/*/*/boss.json"):
        try: model = (json.loads(bj.read_text(encoding="utf-8")).get("spawn") or {}).get("model")
        except ValueError: continue
        d = out.setdefault(model, {}) if model else {}
        if model and (an := bj.parent/"animations.json").exists():
            for a in json.loads(an.read_text(encoding="utf-8")).get("animations", []):
                if a.get("duration"): d[a["id"]] = float(a["duration"])
    return out


def late(path, dur):
    """[(anim, clip length)] of mist events that outlive their clip, and the anims of unknown length"""
    bad, unknown, cur, src = {}, set(), None, None
    try: dump = death_mist.nr("tae-dump", path, "NR")
    except RuntimeError: return bad, {"unreadable"}
    for line in dump.splitlines():
        if line.startswith("anim"):
            cur = int(line.split()[1]); m = re.search(r"True from (\d+)", line); src = int(m[1]) if m else None
        elif "FFX ID=203 " in line and "Spawn One Shot" in line:
            end = float(re.match(r"\s*[\d.]+-\s*([\d.]+)", line)[1]); length = dur.get(cur) or dur.get(src)
            if length is None: unknown.add(cur)
            elif end > length - .005: bad[cur] = length
    return bad, unknown


def main():
    fix = "--fix" in sys.argv; dur = durations()
    folders = [ROOT/"mod/chr", *ROOT.glob("extracted/daybreak/*/files/chr")] if fix else [DST/"mod/chr"]
    files = [p for f in folders for m in sorted(dur) if (p := f/f"{m}.anibnd.dcx").exists()]
    with ThreadPoolExecutor(8) as ex:
        found = list(ex.map(lambda p: late(p, dur[p.name.split(".")[0]]), files))
    left = 0
    for p, (bad, _) in zip(files, found):
        if not bad: continue
        if fix:
            with tempfile.TemporaryDirectory(dir=p.parent) as t:
                t = Path(t); new = t/p.name; shutil.copy2(p, new)
                keep = ROOT/"backups/fidelity24_20261224/mist"/p.parent.relative_to(ROOT); keep.mkdir(parents=True, exist_ok=True)
                if not (keep/p.name).exists(): shutil.copy2(p, keep/p.name)
                (t/"c.json").write_text(json.dumps({"entries": {str(i): {"mist": min(.1, L*.3), "fade": [round(L*.55, 3), round(L-min(.04, L*.3), 3)]}
                                                                for i, L in bad.items()}}))
                death_mist.nr("tae-death-mist", new, death_mist.TEMPLATE, t/"c.json", t/"r.json")
                bad = late(new, dur[p.name.split(".")[0]])[0]
                if not bad: os.replace(new, p)
        left += len(bad)
        print(p.relative_to(p.parents[3]) if fix else p.name, "still late" if bad else "repaired", sorted(bad)[:6])
    print(f"{len(files)} binders, {left} mists that never end, {sum(len(u - {"unreadable"}) for _, u in found)} of unknown length, "
          f"{sum("unreadable" in u for _, u in found)} binders without a readable TAE (Hollow Knight receivers)")
    return 1 if left else 0


sys.exit(main())
