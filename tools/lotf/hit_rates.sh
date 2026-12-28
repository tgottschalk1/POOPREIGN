# hit_rates.sh <seconds> key...   each creature alone against the still, invincible player on the Sparring Grounds (flat, no storm, nobody else).
# No "home" here: the game re-centres its coordinates and the remembered spot ends up under the floor.
# First: tools/streams/test_run.sh hold, then tools/lotf/sparring.sh
cd C:/GameMashups/PoopreignSoloTest; L=logs/bosslab.log; s=$1; shift
c(){ printf '%s\n' "$1" > logs/lab_cmd.txt; sleep ${2:-2}; }
for k in "$@"; do
  tasklist | grep -qi nightreign.exe || { echo "game gone"; exit 1; }
  n=$(wc -l < $L); c "spawn lotf.$k" 5
  sleep $s
  tail -n +$n $L > logs/hit_$k.log
  echo "$k: $(grep -ac "lotf.$k attacks" logs/hit_$k.log) attacks, $(grep -a "player took" logs/hit_$k.log | wc -l) hits, $(grep -ac 'WARN\|ERROR' logs/hit_$k.log) warnings, $(grep -a "pos: player" $L | tail -1 | grep -o 'player ([^)]*)')"
  c despawn 4
done
