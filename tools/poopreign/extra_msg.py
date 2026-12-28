"""Extra English item text (imported weapons' names, captions, skill names) for the native package's msg bundle.

Nightreign has no base item.msgbnd: every item text is in msg/engus/item_dlc01.msgbnd.dcx, which the POOPREIGN native
package owns (it adds NPC names and records the file's hash). Importers write their text into
data/msg_extra/engus.json as {"sources": {"<importer>": {"<FMG name>": {"<id>": "text"}}}}; apply() writes every
source into a staged package's item_dlc01 (NrTool msg-set: add or replace by id, idempotent) BEFORE the package is
hashed and installed. Called by the native package builders and tools/scaling/reinstall_current.py.
"""
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
DATA = ROOT / "data/msg_extra/engus.json"
RELATIVE = "msg/engus/item_dlc01.msgbnd.dcx"


def entries():
    if not DATA.exists():
        return {}
    merged = {}
    for fmgs in json.loads(DATA.read_text(encoding="utf-8"))["sources"].values():
        for fmg, rows in fmgs.items():
            merged.setdefault(fmg, {}).update(rows)
    return merged


def apply(mod_dir):
    """Write the extra text into <mod_dir>/msg/engus/item_dlc01.msgbnd.dcx (staging), in place."""
    target = Path(mod_dir) / RELATIVE
    rows = entries()
    if not rows or not target.exists():
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        spec = Path(tmp) / "msg.json"
        spec.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
        out = Path(tmp) / "item_dlc01.msgbnd.dcx"
        subprocess.run([str(TOOL), "msg-set", str(target), str(out), str(spec)], check=True, capture_output=True, text=True)
        target.write_bytes(out.read_bytes())
    return sum(len(v) for v in rows.values())
