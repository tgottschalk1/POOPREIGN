#!/usr/bin/env bash
# Install the 2026-12-13 DS1 / DS2 / DS3 owner-note fixes (docs/OWNER_NOTES_DS_STATUS.md, "2026-12-13") in one pass.
# Game must be closed. Steps:
#   1. DLL (tools\build.bat): AI effect kind "speffect" (Friede's camouflage) and boss.json "lab_hidden" (Artorias).
#   2. Combined regulation + native package reinstall, plan preserved (tools/ror2/reinstall_regulation.sh): DS1 bullet
#      aim (roster specs c9524-c9540), data/poopreign/ds3_owner_fixes_amendments.json (Friede camouflage rows 66316100,
#      Lycanthrope Hunter backstab cone). The reinstall also refreshes the native package's digests of the edited
#      ai.json / boss.json files - until it runs, launch_bosslab.bat refuses to start (validate_native_package.py).
#   3. Offline checks: registry, roster assets, CTest, launch preflight.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/tools/pyshim:$PATH"
PY=tools/.venv/Scripts/python.exe
if tasklist | grep -qi nightreign.exe; then echo "nightreign.exe is running: close the game first" >&2; exit 1; fi

echo "== 1/3 DLL"
cmd //c "tools\\build.bat" 2>&1 | tail -5

echo "== 2/3 regulation + native package (plan preserved)"
bash tools/ror2/reinstall_regulation.sh

echo "== 3/3 checks"
build/RelWithDebInfo/BossControllerTests.exe --registry bosses 2>&1 | tail -2
"$PY" tools/validate_roster.py --assets 2>&1 | tail -2
CTEST="/c/Program Files/Microsoft Visual Studio/18/Community/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/ctest.exe"
[ -x "$CTEST" ] && "$CTEST" --test-dir build -C RelWithDebInfo 2>&1 | tail -3
"$PY" tools/poopreign/validate_native_package.py 2>&1 | tail -3
echo "== done"
