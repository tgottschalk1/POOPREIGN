#!/usr/bin/env bash
# 2026-12-14 install round A (game closed): MHW pass (.agent-reports/mhw.md, mhw2.md, Codex mhw-elements), RoR2 phase 1
# (.agent-reports/ror2.md, 18 non-heavy units; the 4 heavy bosses are still being reworked), Codex DS leftovers, then a
# full native roll with the plan values from the 12-13 install.
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/tools/pyshim:$PATH"
PY=tools/.venv/Scripts/python.exe
if tasklist | grep -qi nightreign.exe; then echo "nightreign.exe is running: close the game first" >&2; exit 1; fi
fail=()
mkdir -p logs/round_a

echo "== 1/7 DLL"
cmd //c "tools\\build.bat" > logs/round_a/dll.txt 2>&1; tail -2 logs/round_a/dll.txt
grep -q "\[build\] OK" logs/round_a/dll.txt || { echo "DLL build failed - stopping"; exit 1; }

echo "== 2/7 MHW 19 monsters"
for em in em002 em007 em013 em023 em027 em042 em043 em100 em101 em103 em105 em108 em109 em110 em114 em115 em116 em118 em121; do
  "$PY" tools/mhw/build_mhw_enemy.py "$em" --install > logs/round_a/mhw_$em.txt 2>&1 || fail+=("mhw:$em")
done
"$PY" tools/mhw/owner_effects_20261214.py --deploy > logs/round_a/mhw_effects.txt 2>&1 || fail+=("mhw:effects")
"$PY" tools/poopreign/build_music.py --install > logs/round_a/music.txt 2>&1 || fail+=("music")

echo "== 3/7 RoR2 phase 1 (18 units)"
keys=$("$PY" -c "import json;r=json.load(open('data/ror2_roster.json'))['models'];h={'magmaworm','voidraidcrab','falsesonboss','brother','brotherhurt'};print(' '.join(k for k,v in r.items() if v.get('dst') and not v.get('skip') and k not in h))")
bash tools/ror2/rebuild_all.sh $keys > logs/round_a/ror2.txt 2>&1 || fail+=("ror2 (see logs/round_a/ror2.txt)")
grep -E "^(OK|FAILED)" logs/round_a/ror2.txt | tr '\n' ' '; echo

echo "== 4/7 DS leftovers"
"$PY" tools/ds3/install_owner_leftovers.py --install > logs/round_a/ds.txt 2>&1 || fail+=("ds-leftovers")

echo "== 5/7 full native roll"
"$PY" tools/poopreign/native_encounters.py --uninstall > logs/round_a/native.txt 2>&1
"$PY" tools/convert/build_sekiro_regulation.py --install >> logs/round_a/native.txt 2>&1 || fail+=("sekiro-regulation")
"$PY" tools/poopreign/native_encounters.py --mode universal --seed 201030 \
  --force-night1 universal.native.encounter.d42a769aa84b --force-night2 universal.ror2.brother \
  --force-nightlord custom.nightlord.the_dlc_final_exam --install >> logs/round_a/native.txt 2>&1 || fail+=("native-roll")
tail -3 logs/round_a/native.txt

echo "== 6/7 checks"
"$PY" tools/validate_roster.py 2>&1 | tail -1
build/RelWithDebInfo/BossControllerTests.exe --registry bosses 2>&1 | tail -1
"$PY" tools/poopreign/validate_native_package.py 2>&1 | tail -2
echo "== 7/7 FAILED: ${fail[*]:-none}"
