# from the Roundtable Hold (test_run.sh hold) to the Sparring Grounds of the TEST copy, test mode on
cd C:/GameMashups/PoopreignSoloTest; source tools/game_window.sh
umr() { for t in 1 2 3; do um "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-150}"; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2"; }
game_size; key 0x4D 150; sleep 3; umr win shot --exe nightreign.exe logs/spar_map.png; click $(sx 186) $(sy 972); sleep 1; umr win shot --exe nightreign.exe logs/spar_sel.png; key 0x46 150; sleep 14
for x in "test on" invincible; do echo "$x" > logs/lab_cmd.txt; sleep 2; done; sleep 10; umr win shot --exe nightreign.exe logs/spar_there.png; grep -a "pos: player" logs/bosslab.log | tail -1 | cut -c12-120
