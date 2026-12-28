#!/usr/bin/env bash
# Reinstall every imported weapon when the ELDEN RING grab receivers were installed after the last weapon build.
# er_weapons.py refuses archives it did not write. The grab installer kept the exact weapon output, so: put that back,
# install the weapons, append the grabs again with their own installer, refresh award events and the regulation.
# Any failure restores the archives as they were. Game must be closed.
# usage: reinstall_all.sh [<finished build under extracted/weapons/build>]   (a build skips the ~25 minute staging)
set -euo pipefail
cd "$(dirname "$0")/../.."
export PYTHONUTF8=1
PY=tools/.venv/Scripts/python.exe
FILES="c0000.anibnd.dcx c0000.behbnd.dcx c0000_a00_hi.anibnd.dcx c0000_a5x.anibnd.dcx c0000_a6x.anibnd.dcx c0000_a9x.anibnd.dcx"
if tasklist | grep -qi "nightreign.exe"; then echo "Close Nightreign first"; exit 1; fi
KEEP="backups/weapons_reinstall/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$KEEP/state"
for f in $FILES; do cp -p "mod/chr/$f" "$KEEP/$f"; done
cp -p data/er_grabs.json extracted/weapons/installed.json extracted/sekiro/roster_specs/cEldenRing.json "$KEEP/state/" 2>/dev/null || true
undo() { echo "FAILED - restoring player archives from $KEEP"; for f in $FILES; do cp -p "$KEEP/$f" "mod/chr/$f"; done
         cp -p "$KEEP/state/cEldenRing.json" extracted/sekiro/roster_specs/cEldenRing.json
         cp -p "$KEEP/state/er_grabs.json" data/er_grabs.json; cp -p "$KEEP/state/installed.json" extracted/weapons/installed.json; }
trap undo ERR
"$PY" - <<'P'
import hashlib, json, shutil
from pathlib import Path
want = json.loads(Path("extracted/weapons/installed.json").read_text())["files"]
backup = Path(json.loads(Path("data/er_grabs.json").read_text())["backup"])
for name in ("c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000_a00_hi.anibnd.dcx"):
    if hashlib.sha256((backup/name).read_bytes()).hexdigest() != want[name]:
        raise SystemExit(f"{backup/name} is not the weapon installer's output; stop")
    shutil.copy2(backup/name, Path("mod/chr")/name)
print("weapon output restored from", backup)
P
if [ -n "${1:-}" ]; then
  "$PY" - "$1" <<'P'
import hashlib, json, shutil, sys
from datetime import datetime
from pathlib import Path
build, receipt = Path(sys.argv[1]), Path("extracted/weapons/installed.json")
old = json.loads(receipt.read_text())
digest = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
staged = sorted(build.glob("c0000*.dcx"))
if {p.name for p in staged} != {n for n in old["files"] if n.startswith("c0000")}:
    raise SystemExit(f"{build}: incomplete player archives")
for p in staged:
    shutil.copy2(p, Path("mod/chr")/p.name)
files = {n: digest(Path("mod/chr")/n if n.startswith("c0000") else Path("mod")/n) for n in old["files"]
         if (Path("mod/chr")/n if n.startswith("c0000") else Path("mod")/n).exists()}
receipt.write_text(json.dumps({"installed": datetime.now().isoformat(timespec="seconds"), "backup": old.get("backup"),
                               "files": files, "report": json.loads((build/"report.json").read_text())}, indent=1) + "\n")
print("installed player archives of", build)
P
else
  "$PY" tools/weapons/er_weapons.py --install
fi
# the grab installer reads SOURCE receiver ids from the ER spec and writes its own: hand it the source ids again
"$PY" - "$KEEP/state/er_grabs.json" <<'P'
import json, sys
from pathlib import Path
rows = json.loads(Path(sys.argv[1]).read_text())["throw_rows"]
path = Path("extracted/sekiro/roster_specs/cEldenRing.json")
spec = json.loads(path.read_text())
n = 0
for row in spec["rows"]:
    hit = rows.get(str(row["id"])) if row["param"] == "ThrowParam" else None
    if hit and row["set"]["defAnimId"] == hit["to"]:
        row["set"]["defAnimId"] = hit["from"]
        n += 1
path.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8", newline="\n")
print(n, "grab receiver ids back to their source")
P
"$PY" tools/eldenring/build_er_grabs.py --install
"$PY" - "$KEEP/state/er_grabs.json" <<'P'
import json, sys
from pathlib import Path
a, b = (json.loads(Path(p).read_text())["throw_rows"] for p in (sys.argv[1], "data/er_grabs.json"))
if a != b:
    raise SystemExit("grab receivers got different ids than before")
print("grab receivers: same ids as before")
P
"$PY" tools/lab/install_lab_warps.py --install
trap - ERR
bash tools/ror2/reinstall_regulation.sh
echo "ALL DONE (previous archives: $KEEP)"
