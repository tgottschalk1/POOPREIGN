#!/usr/bin/env bash
# 2026-12-14 install round B (game closed): RoR2 heavy bosses (.agent-reports/ror2-heavy.md), Valheim (valheim.md),
# ER leftovers (er.md), Sekiro (sekiro.md, sekiro2.md, Codex sekiro-effects), HD2 leftovers (hd2b.md), TUNG lab dedupe,
# Codex polish (if staged), then one full native roll (Sekiro clone companion + Way of Tomoe body need it).
# NOTE: do not rebuild the Sekiro roster here - it would restore the old Way of Tomoe c7110 files (sekiro2.md).
set -uo pipefail
cd "$(dirname "$0")/.."
export PATH="$PWD/tools/pyshim:$PATH"
PY=tools/.venv/Scripts/python.exe
if tasklist | grep -qi nightreign.exe; then echo "nightreign.exe is running: close the game first" >&2; exit 1; fi
fail=()
L=logs/round_b; mkdir -p $L
run() { local name=$1; shift; "$@" > $L/$name.txt 2>&1 || fail+=("$name"); }

echo "== 1/8 DLL"
cmd //c "tools\\build.bat" > $L/dll.txt 2>&1; tail -1 $L/dll.txt
grep -q "\[build\] OK" $L/dll.txt || { echo "DLL build failed - stopping"; exit 1; }

echo "== 2/8 RoR2 heavy bosses + music"
run ror2 bash tools/ror2/rebuild_all.sh brother brotherhurt falsesonboss voidraidcrab magmaworm voidjailer
grep -E "^(OK|FAILED)" $L/ror2.txt | tr '\n' ' '; echo
run music "$PY" tools/poopreign/build_music.py --install

echo "== 3/8 Valheim"
run vh_bonemass "$PY" tools/valheim/build_valheim_enemy.py bonemass --install

echo "== 4/8 HD2 leftovers"
run hd2_fs "$PY" tools/hd2/build_hd2_enemy.py factory_strider --install
for k in annihilator_tank shredder_tank barrager_tank; do run hd2_$k "$PY" tools/hd2/build_hd2_enemy.py $k --install --extract; done

echo "== 5/8 ER leftovers"
run er_grabs "$PY" tools/eldenring/build_er_grabs.py --install
run er_archers powershell -NoProfile -File extracted/ds3/build/c6325-20261213-191523/archer_release_patch/install.ps1

echo "== 6/8 Sekiro"
run sk_ogre "$PY" tools/convert/append_ogre_receivers.py --install extracted/sekiro/build/ogre-receivers-20261214-183902
run sk_effects "$PY" tools/convert/sekiro_owner_effects.py --install extracted/sekiro/owner_effects/stage-20261214-184444/manifest.json
run sk_aim "$PY" tools/convert/refresh_sekiro_bullet_aim.py
[ -x tools/install_polish_20261214.sh ] && run polish bash tools/install_polish_20261214.sh

echo "== 7/8 full native roll"
"$PY" tools/poopreign/native_encounters.py --uninstall > $L/native.txt 2>&1
"$PY" tools/convert/build_sekiro_regulation.py --install >> $L/native.txt 2>&1 || fail+=("sekiro-regulation")
"$PY" tools/poopreign/native_encounters.py --mode universal --seed 201030 \
  --force-night1 universal.native.encounter.d42a769aa84b --force-night2 universal.ror2.brother \
  --force-nightlord custom.nightlord.the_dlc_final_exam --install >> $L/native.txt 2>&1 || fail+=("native-roll")
tail -2 $L/native.txt

echo "== 8/8 checks"
"$PY" tools/validate_roster.py 2>&1 | tail -1
build/RelWithDebInfo/BossControllerTests.exe --registry bosses 2>&1 | tail -1
"$PY" tools/poopreign/validate_native_package.py 2>&1 | tail -2
echo "FAILED: ${fail[*]:-none}"
