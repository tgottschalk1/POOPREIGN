"""Round-trip every complete-contract Nightlord into extracted-only previews.

Never installs, writes mod/bin, builds regulation/DLLs, or controls the game.
Experimental PARTIAL imports remain available only through the Boss Lab tab.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]


def stage(seed):
    entries = json.loads((ROOT / "data/poopreign/nightlord_lab.json").read_text(encoding="utf8"))["entries"]
    out = ROOT / "extracted/poopreign/nightlord_batch_preview"
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for index, entry in enumerate(entries):
        if not entry["ready"] or entry.get("experimental_actors") or entry.get("placement", "custom_nightlord") != "custom_nightlord":
            continue
        selected_seed = seed + index
        process = subprocess.run([sys.executable, str(ROOT / "tools/poopreign/native_encounters.py"),
                                  "--mode", "universal", "--seed", str(selected_seed), "--force-nightlord", entry["id"],
                                  "--final-preview"], cwd=ROOT, capture_output=True, text=True)
        log = process.stdout + process.stderr
        (out / (entry["id"] + ".log")).write_text(log, encoding="utf8")
        preview = ROOT / "extracted/poopreign/custom_nightlord_preview" / str(selected_seed)
        row = dict(id=entry["id"], seed=selected_seed, success=process.returncode == 0,
                   preview=preview.relative_to(ROOT).as_posix())
        if row["success"]:
            receipt = json.loads((preview / "plan.json").read_text(encoding="utf8"))["custom_nightlord"]
            row.update(reserved_actors=receipt["reserved_actors"], hud_rounds=len(receipt["rounds"]))
        else:
            row["error"] = log[-2000:]
        results.append(row)
        print(("PASS " if row["success"] else "FAIL ") + entry["name"], flush=True)
    receipt = dict(installed=False, preview_only=True, source="data/poopreign/nightlord_lab.json", entries=results)
    (out / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf8")
    print("Native final previews:", sum(e["success"] for e in results), "/", len(results), flush=True)
    return all(e["success"] for e in results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=201030)
    sys.exit(0 if stage(parser.parse_args().seed) else 1)
