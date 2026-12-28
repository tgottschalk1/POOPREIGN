"""Stream `chr` of the Daybreak addon (docs/DAYBREAK_ADDON_CONTRACT.md): renumbered characters and merged shared files.

    tools/.venv/Scripts/python.exe tools/daybreak/chr_stream.py [rows|files|shared|verify ...]      (default: all)

Reads Daybreak, the game and our installed mod/; writes only extracted/daybreak/chr/. Run `shared` again after stream
encounters (names.json) or weapons (rows.json, action name lists) changed."""
import json, sys
import chr_common, chr_rows, chr_files, chr_shared
from chr_common import OUT


def main(parts):
    parts = parts or ["rows", "files", "shared", "verify"]; bad = []; rep = OUT/"report.json"
    report = json.loads(rep.read_text(encoding="utf8")) if rep.exists() else {}
    if "rows" in parts: chr_rows.main()
    remap = json.loads((OUT/"remap.json").read_text(encoding="utf8"))
    if "files" in parts: chr_files.build(remap["models"])
    if "shared" in parts:
        b, report["shared"] = chr_shared.build(); bad += b
        for k, v in report["shared"].items(): print(k, str(v)[:600])
    if "verify" in parts:
        b, report["character_notes"] = chr_files.verify(remap["models"]); bad += b
        r = json.loads((OUT/"remap.json").read_text(encoding="utf8")); r["npc"] = {int(k): v for k, v in r["npc"].items()}
        b, report["rows"] = chr_rows.verify(r, json.loads((OUT/"rows.json").read_text(encoding="utf8"))); bad += b; print("rows followed", report["rows"])
        print("characters re-read:", len(remap["models"]), "notes", report["character_notes"][:20])
    report["problems"] = bad; chr_rows.write_json(rep, report)
    print("PROBLEMS" if bad else "all checks passed", bad[:20])
    return bool(bad)


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
