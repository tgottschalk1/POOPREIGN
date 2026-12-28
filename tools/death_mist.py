"""Nightreign death mist on every imported character (owner 2026-11-20: "every enemy in the game [should get] the
nightreign mist when something dies to hide the despawn of their model same way elden ring enemies do it").

Vanilla death clips carry the mist as TAE events (Troll c4600 a000_010000): Spawn One Shot FFX 203 (a resident common
effect) on dummy 960 - one dummy per major bone, so it rises from the whole body - then Set Opacity Keyframe 1 -> 0 and
a held 0. Imported bodies had neither and froze in their last death pose (with DLL particles still attached).

Per installed import model (registry bosses/*/*/boss.json, spawn.model):
  * death entries = TAE entries with a Death State jump table (native receivers, RoR2 death clips) + the controller's
    own death clip (ai.json / ror2.json / hd2.json / minecraft.json / valheim.json "death" / "Death" keys)
  * NrTool flver-death-dummies: dummy 960 on up to 16 bones of the skinned body (skipped when 960 exists)
  * NrTool tae-death-mist: the mist + fade on each death entry (skipped where the entry already fades to 0)
Timing per entry (clip length L): the TAE timeline STOPS at the clip's end (checked in game 2026-11-20 on the Elder
Lemurian: a fade placed after L never ran, one inside the clip did), so the fade ends just before L, as in the Troll's
own clip (fade 5.0 - 6.67 of 6.67 s). It lasts FADE s (at most 45 % of a short clip, which then dissolves while it
falls); the mist starts LEAD s before the fade and lingers until the body is gone.

Idempotent; mod/chr files are backed up once per run. Game must be closed.
    tools/.venv/Scripts/python.exe tools/death_mist.py [--only c8250,c8300] [--dry-run]
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
SMITH = ROOT / "tools/smithbox"
TEMPLATE = ROOT / "extracted/bloodborne/fixture/build/c6299-20261025-200726/donor/c4600.anibnd.dcx"  # vanilla NR c4600
CHR = ROOT / "mod/chr"
FADE, LEAD = 1.6, 1.5
SKIP_GAMES = {"vanilla", "Nightreign"}
DEATH_KEYS = {"death", "Death", "die", "Die", "DeathA", "Death1"}


def nr(*args):
    r = subprocess.run([str(TOOL), *map(str, args)], cwd=SMITH, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]} failed: {r.stdout[-400:]} {r.stderr[-400:]}")
    return r.stdout


def controller_deaths(node, out):
    """Clip ids under death-named keys anywhere in a controller json (ints, or {"clip": n} / {"id": n})."""
    if isinstance(node, dict):
        for k, v in node.items():
            if k in DEATH_KEYS:
                if isinstance(v, int) and 0 < v < 1_000_000:
                    out.add(v)
                elif isinstance(v, dict):
                    for kk in ("clip", "id", "anim"):
                        if isinstance(v.get(kk), int) and 0 < v[kk] < 1_000_000:
                            out.add(v[kk])
            controller_deaths(v, out)
    elif isinstance(node, list):
        for v in node:
            controller_deaths(v, out)


def models():
    """{model: {"dirs": [...], "deaths": set, "durations": {id: s}}} for every import in the registry."""
    out = {}
    for bj in sorted(ROOT.glob("bosses/*/*/boss.json")):
        game = bj.parts[-3]
        if game in SKIP_GAMES:
            continue
        try:
            b = json.loads(bj.read_text(encoding="utf-8"))
        except Exception:
            continue
        if (b.get("controller") or {}).get("type") in ("hollow_knight", "silksong"):
            continue
        model = (b.get("spawn") or {}).get("model")
        if not model or not (CHR / f"{model}.anibnd.dcx").exists():
            continue
        m = out.setdefault(model, {"dirs": [], "deaths": set(), "durations": {}})
        m["dirs"].append(str(bj.parent.relative_to(ROOT)))
        for f in bj.parent.glob("*.json"):
            if f.name in ("boss.json", "vfx.json", "animations.json"):
                continue
            try:
                controller_deaths(json.loads(f.read_text(encoding="utf-8")), m["deaths"])
            except Exception:
                pass
        an = bj.parent / "animations.json"
        if an.exists():
            try:
                for a in json.loads(an.read_text(encoding="utf-8")).get("animations", []):
                    if isinstance(a.get("id"), int) and a.get("duration"):
                        m["durations"][a["id"]] = float(a["duration"])
            except Exception:
                pass
    return out


def tae_entries(model):
    """{anim id: (has Death State, imports-from id or None)} from the installed TAE."""
    text = nr("tae-dump", CHR / f"{model}.anibnd.dcx", "NR")
    out, cur = {}, None
    for line in text.splitlines():
        if line.startswith("anim"):
            parts = line.split()
            cur = int(parts[1])
            src = None
            if "importsHKX True from" in line:
                try:
                    src = int(line.split("from")[-1].split()[0])
                except ValueError:
                    src = None
            out[cur] = [False, src]
        elif cur is not None and ("Jump Table ID=12(Death State)" in line or "Jump Table ID=47(Death State)" in line):
            out[cur][0] = True
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="comma-separated models")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    only = {x.strip() for x in a.only.split(",")} if a.only else None
    stamp = time.strftime("%Y%m%d_%H%M%S")
    backup = ROOT / "backups" / f"death_mist_{stamp}"
    tmp = Path(tempfile.mkdtemp(prefix="death_mist_"))
    report = {}
    defaults = []
    for model, m in sorted(models().items()):
        if only and model not in only:
            continue
        try:
            ents = tae_entries(model)
        except RuntimeError as e:
            report[model] = {"error": str(e)[:200]}
            continue
        deaths = {i for i, (ds, _) in ents.items() if ds} | {i for i in m["deaths"] if i in ents}
        if not deaths:
            report[model] = {"skipped": "no death entry", "dirs": m["dirs"]}
            continue
        entries = {}
        for i in sorted(deaths):
            src = ents[i][1]
            L = m["durations"].get(i) or (m["durations"].get(src) if src else None)
            if not L:
                defaults.append(f"{model}:{i}")
                L = 3.0
            L = max(L, 0.5)
            end = L - 0.04
            fade0 = max(end - FADE, L * 0.55)
            entries[str(i)] = {"mist": round(max(0.1, fade0 - LEAD), 3), "fade": [round(fade0, 3), round(end, 3)]}
        report[model] = {"entries": entries}
        if a.dry_run:
            continue
        backup.mkdir(parents=True, exist_ok=True)
        for suffix in (".chrbnd.dcx", ".anibnd.dcx"):
            if not (backup / f"{model}{suffix}").exists():
                shutil.copy2(CHR / f"{model}{suffix}", backup / f"{model}{suffix}")
        cfg = tmp / f"{model}.json"
        cfg.write_text(json.dumps({"entries": entries}))
        try:
            nr("flver-death-dummies", CHR / f"{model}.chrbnd.dcx", 16, tmp / f"{model}_dmy.json")
            nr("tae-death-mist", CHR / f"{model}.anibnd.dcx", TEMPLATE, cfg, tmp / f"{model}_tae.json")
        except RuntimeError as e:
            report[model]["error"] = str(e)[:300]
            continue
        report[model]["dummies"] = json.loads((tmp / f"{model}_dmy.json").read_text())
        report[model]["tae"] = json.loads((tmp / f"{model}_tae.json").read_text())
    report["_default_length"] = defaults
    out = ROOT / "extracted/death_mist_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1))
    done = sum(1 for r in report.values() if isinstance(r, dict) and r.get("tae", {}).get("patched"))
    fixed = sum(len(r.get("tae", {}).get("fixed_ends", [])) for r in report.values() if isinstance(r, dict))
    print(f"{len(report)} models, {done} patched, {fixed} mist ends moved inside their clip, {sum(1 for r in report.values() if isinstance(r, dict) and 'skipped' in r)} without a death entry, "
          f"{sum(1 for r in report.values() if isinstance(r, dict) and 'error' in r)} errors, {len(defaults)} entries of unknown length -> {out}" + (f" (backup {backup})" if backup.exists() else ""))


if __name__ == "__main__":
    main()
