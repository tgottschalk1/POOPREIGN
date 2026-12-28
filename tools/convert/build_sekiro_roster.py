"""Build/install every model in data/sekiro_roster.json (or the given ones), then audio and the roster regulation.

    tools/.venv/Scripts/python.exe tools/convert/build_sekiro_roster.py [--stage-only] [c1010 c5100 ...]

Failures are recorded in logs/sekiro_roster_build.json and do not stop the remaining models.
"""
import json
from pathlib import Path
import subprocess
import sys
import traceback

sys.path.insert(0, str(Path(__file__).parent))
import build_sekiro_enemy  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]


def main(models, install=True):
    roster = build_sekiro_enemy.roster()
    models = models or list(roster)
    log = ROOT / "logs/sekiro_roster_build.json"
    results = json.loads(log.read_text()) if log.exists() else {}
    for chr_id in models:
        print(f"===== {chr_id}", flush=True)
        try:
            work = build_sekiro_enemy.build(chr_id, install=install, skip_tool_build=True)
            audio = subprocess.run([sys.executable, str(ROOT / "tools/audio/build_sekiro_audio.py"), "--chr", roster[chr_id].get("source", chr_id),
                                    "--dst", roster[chr_id]["dst"], "--fx-work", str(work / "vfx"),
                                    *(["--install"] if install else [])], capture_output=True, text=True)
            results[chr_id] = {"status": "installed" if install else "staged", "work": str(work), "audio": (audio.stdout + audio.stderr).strip()[-400:]}
        except Exception as error:
            results[chr_id] = {"status": "failed", "error": str(error)[-1500:], "trace": traceback.format_exc()[-1500:]}
            print("FAILED", chr_id, str(error)[-600:], flush=True)
        log.write_text(json.dumps(results, indent=2))
    reg = subprocess.run([sys.executable, str(ROOT / "tools/convert/build_sekiro_regulation.py"), *(["--install"] if install else [])],
                         capture_output=True, text=True)
    results["_regulation"] = (reg.stdout + reg.stderr).strip()[-1500:]
    log.write_text(json.dumps(results, indent=2))
    print(results["_regulation"])


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--stage-only"]
    main(args, install="--stage-only" not in sys.argv)
