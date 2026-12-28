#!/bin/sh
# all fourteen, two jobs at low priority: run2.sh [extra options]
P=/c/GameMashups/NightreignBossMashup/tools/.venv/Scripts/python.exe; cd "$(dirname "$0")"
nice $P build_guns.py "$@" nw_gravebloom ar_dustwarden ar_tollkeeper nw_cinderhail ar_curfew ar_ironvow ar_wasp 2>&1 | grep -v "^   " &
nice $P build_guns.py "$@" ar_palisade ar_threshold nw_longvigil ar_stillwater ar_lastword nw_kilnmouth ar_kingsfall 2>&1 | grep -v "^   " &
wait
