#!/usr/bin/env bash
# Install the 2026-12-14 batch: Minecraft + Granny owner-note fixes (.agent-reports/mc.md) and the HD2 pass
# (.agent-reports/hd2.md). Game must be closed. Order: DLL, units, roster check, regulation + native reinstall
# (refreshes the native package digests), preflight.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/tools/pyshim:$PATH"
PY=tools/.venv/Scripts/python.exe
if tasklist | grep -qi nightreign.exe; then echo "nightreign.exe is running: close the game first" >&2; exit 1; fi
fail=()

echo "== 1/5 DLL"
cmd //c "tools\\build.bat" 2>&1 | tail -4

echo "== 2/5 Minecraft + Granny"
for k in ravager iron_golem vindicator pillager skeleton wither ender_dragon end_crystal enderman; do
  "$PY" tools/minecraft/build_minecraft_enemy.py "$k" --install >/dev/null 2>logs/install_mc_$k.err || fail+=("mc:$k")
done
"$PY" tools/granny/build_granny.py --install >/dev/null 2>logs/install_granny.err || fail+=("granny")

echo "== 3/5 HD2 (35 units)"
for k in annihilator_tank shredder_tank barrager_tank; do
  "$PY" tools/hd2/build_hd2_enemy.py "$k" --install --extract >/dev/null 2>logs/install_hd2_$k.err || fail+=("hd2:$k")
done
for k in $("$PY" -c "import json;print(' '.join(k for k in json.load(open('data/hd2_roster.json'))['units'] if not k.endswith('_tank')))"); do
  "$PY" tools/hd2/build_hd2_enemy.py "$k" --install >/dev/null 2>logs/install_hd2_$k.err || fail+=("hd2:$k")
done

echo "== 4/5 roster + regulation/native reinstall"
"$PY" tools/validate_roster.py 2>&1 | tail -2
bash tools/ror2/reinstall_regulation.sh 2>&1 | tail -5

echo "== 5/5 checks"
build/RelWithDebInfo/BossControllerTests.exe --registry bosses 2>&1 | tail -2
"$PY" tools/poopreign/validate_native_package.py 2>&1 | tail -3
echo "FAILED UNITS: ${fail[*]:-none}"
echo "== done"
