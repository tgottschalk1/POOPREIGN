"""Resolve Addressables GUID strings in extracted entity-state configs (extracted/ror2/<key>/gameplay.json) to
{"object": asset name, "type": "GameObject", "guid": ...}, as ror2_extract.py now does at extraction. RoR2's 2025+
builds store many state prefabs as GUIDs (Beetle Queen FireSpit projectilePrefab, Grandparent GroundSwipe effects):
without this the builder saw no projectile / effect for those states.
    tools/.venv/Scripts/python.exe tools/ror2/resolve_config_guids.py [key...]"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ror2"))
import ror2_catalog  # noqa: E402


def main(keys):
    keys = keys or [p.parent.name for p in (ROOT / "extracted/ror2").glob("*/gameplay.json")]
    for key in keys:
        path = ROOT / "extracted/ror2" / key / "gameplay.json"
        if not path.exists():
            continue
        g = json.loads(path.read_text())
        n = 0
        for fields in g.get("configs", {}).values():
            for k, v in list(fields.items()):
                if isinstance(v, str) and re.fullmatch(r"[0-9a-f]{32}", v):
                    name = ror2_catalog.asset_name(v)
                    if name:
                        fields[k] = {"object": name, "type": "GameObject", "guid": v}
                        n += 1
        if n:
            path.write_text(json.dumps(g))
        print(key, n, "GUID fields resolved")


if __name__ == "__main__":
    main(sys.argv[1:])
