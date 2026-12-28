"""Keep the Bloodborne roster visible in the catalog (data/enemies.json) with an honest status.

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_register.py [--check]

Entries without an installed build are PLANNED and not spawnable (not BLOCKED: in the DLL registry and its
--registry test, BLOCKED means a controller failed to load), with the missing source files from
extracted/bloodborne/catalog.json (bb_source.py catalog) in their notes. Unspawnable entries are excluded from
POOPREIGN encounters and the roster-wide night bosses automatically (tools/poopreign/build_encounters.py needs a
spawnable entry with a usable status). Entries written by build_bb_enemy.py --install are never touched here.
--check reports what would change and exits 1 if the catalog is out of date.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import OUT, ROOT, read_json, roster  # noqa: E402

CATALOG = ROOT / "data/enemies.json"


def record(m, catalog):
    info = catalog.get("models", {}).get(m["key"], {}) if catalog else {}
    missing = info.get("missing_required")
    reason = ("owner's Bloodborne dump not available: " + (f"{len(missing)} required files missing (extracted/bloodborne/REQUIRED_FILES.md)"
              if missing else "run tools/bloodborne/bb_source.py catalog")) if missing or not info else "source present: run the build"
    return {"id": m["id"], "display_name": m["name"], "source_game": "Bloodborne", "model": m["dst"], "kind": m["kind"],
            "origin": "import", "status": "PLANNED", "spawnable": False, "source_chr": m["source"]["chr"],
            "identity_review": m["source"]["evidence"],
            "evidence": [f"Smithbox BB alias {m['source']['chr']}", "data/bloodborne_roster.json"],
            "notes": f"Bloodborne import pipeline ready (tools/bloodborne); {reason}. Nothing of this boss is installed."}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    data = json.loads(CATALOG.read_text(encoding="utf-8"))
    by_id = {e["id"]: e for e in data["entries"]}
    catalog_file = OUT / "catalog.json"
    catalog = read_json(catalog_file) if catalog_file.exists() else None
    changes = []
    for m in roster()["models"]:
        new = record(m, catalog)
        old = by_id.get(m["id"])
        if old and (old.get("spawnable") or old.get("status") not in ("PLANNED", "BLOCKED") or old.get("definition")):
            continue  # a real build owns this entry
        if old != new:
            changes.append(m["id"])
            if old:
                old.clear()
                old.update(new)
            else:
                data["entries"].append(new)
    if a.check:
        print(f"{len(changes)} Bloodborne catalog entries out of date: {changes}")
        return 1 if changes else 0
    if changes:
        CATALOG.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"catalog: {len(changes)} Bloodborne entries written {changes}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
