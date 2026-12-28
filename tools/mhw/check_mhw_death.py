"""Death State events of staged MHW builds: only the configured death clips may carry one (the engine kills the actor there).

    tools/.venv/Scripts/python.exe tools/mhw/check_mhw_death.py <build folder> [...]   # folders under extracted/mhw/build
"""
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def check(work):
    report = json.loads((work / "build_report.json").read_text(encoding="utf8"))
    source = next((work / "bosses/MHW").glob("*/ai.json")).parent
    ai = json.loads((source / "ai.json").read_text(encoding="utf8"))
    deaths = {ai["death"]}
    for p in ai.get("phases", []):
        deaths.add(json.loads((source / p["config"]).read_text(encoding="utf8"))["death"])
    out = subprocess.run([str(ROOT / "tools/NrTool/bin/out/NrTool.exe"), "tae-dump", str(work / f"package/chr/{report['dst']}.anibnd.dcx"), "NR"],
                         capture_output=True, text=True, encoding="utf8", errors="replace").stdout
    clip, clips, dead = None, 0, set()
    for line in out.splitlines():
        if line.startswith("anim"):
            clip, clips = int(line.split()[1]), clips + 1
        elif clip is not None and "(Death State)" in line:
            dead.add(clip)
    if not clips:
        return f"{report['model']}: NO CLIPS READ", True
    wrong = sorted(dead - deaths)
    return f"{report['model']} {work.name}: {clips} clips, deaths {sorted(deaths)}, Death State in {len(dead)}, wrong {wrong}", bool(wrong)


if __name__ == "__main__":
    bad = 0
    for name in sys.argv[1:]:
        text, wrong = check(ROOT / "extracted/mhw/build" / name)
        print(text)
        bad += wrong
    sys.exit(bool(bad))
