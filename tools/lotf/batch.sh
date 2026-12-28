#!/usr/bin/env bash
# lotf_auto + lotf_extract + build_lotf_enemy for each key, one after the other (the extractor uses four processes itself).
#   tools/lotf/batch.sh [-b] key ...      -b: the clips did not change, roster entry + package only
cd C:/GameMashups/NightreignBossMashup || exit 1; export PYTHONUTF8=1; P=tools/.venv/Scripts/python.exe; quick=0; [ "$1" = -b ] && { quick=1; shift; }; bad=0
for k in "$@"; do s=$(date +%s); l=logs/lotf_$k.log
  { case $k in bellman) ;; *) $P tools/lotf/lotf_auto.py $k;; esac && { [ $quick = 1 ] || $P -u tools/lotf/lotf_extract.py $k; } && $P -u tools/lotf/build_lotf_enemy.py $k; } > $l 2>&1 && r=ok || { r=FAILED; bad=1; }
  echo "$k $r $(( $(date +%s)-s )) s"; [ $r = ok ] || tail -3 $l; done; exit $bad
