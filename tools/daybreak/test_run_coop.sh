#!/usr/bin/env bash
# Agent test of the Daybreak addon in C:/GameMashups/PoopreignTest (own save): launch muted, into the hold, commence a solo expedition.
#   tools/daybreak/test_run.sh [hold]      "hold" stops in the Roundtable Hold. Close with: cd PoopreignTest && bash tools/kill_test_game.sh
set -u
cd C:/GameMashups/PoopreignTest
source tools/game_window.sh; source tools/game_guard.sh
umr() { for t in 1 2 3; do um "$@" >/dev/null 2>&1 && return 0; sleep 1; done; return 1; }
key() { umr win drive --proc nightreign "focus" "scanmode on" "hold $1 ${2:-150}"; }
click() { umr win drive --proc nightreign "focus" "move $1 $2" "click $1 $2"; }
shot() { umr win shot --exe nightreign.exe "logs/$1.png"; }
require_no_game || exit 1
guard_launch_start
[ -f logs/bosslab.log ] && mv logs/bosslab.log "logs/bosslab_$(date +%H%M%S).log"
(MSYS_NO_PATHCONV=1 cmd /c "C:\GameMashups\PoopreignTest\launch_coop_test.bat" > logs/me3_last.txt 2>&1 &)
for i in $(seq 1 60); do grep -q "ImGui initialised" logs/bosslab.log 2>/dev/null && break; sleep 2; done
abort_if_no_game_started || exit 1
record_launched_pid
ps_script tools/game_window.ps1 mute >/dev/null 2>&1; ps_script tools/game_window.ps1 quarter >/dev/null 2>&1
sleep 5; quarter_window; key 0x0D 300; sleep 4; click $(sx 957) $(sy 711); sleep 4
for i in $(seq 1 80); do   # the "previous session" box has its OK at y 711, Continue sits at y 808; Enter answers the rest
  grep -aq "loop: Hold reset\|player position jumped\|gunner: .* in hand" logs/bosslab.log && break   # (the first line only comes when the loop changes; the others: a character is there)
                                                          # Continue was accepted, the Hold is loading
  # the game can go back to full size while it loads: clicks scaled for the small window then miss (12-24, two rounds lost)
  game_size
  click $(sx 957) $(sy 711); key 0x0D 150; sleep 1; game_size; click $(sx 960) $(sy 808); sleep 2
done
sleep 9; quarter_window; sleep 3; game_size; shot hold
[ "${1:-}" = hold ] && exit 0
n=$(wc -l < logs/bosslab.log)
for try in 1 2 3 4; do   # the Hold may still be fading in: try again until the expedition really starts
  key 0x4D; sleep 3; key 0x46; sleep 4; shot exp_menu; key 0x46; sleep 3; key 0x46
  for i in $(seq 1 10); do tail -n +"$n" logs/bosslab.log | grep -q "loop: expedition reset" && break 2; sleep 2; done
  key 0x51; sleep 1; key 0x51; sleep 1
done
for i in $(seq 1 45); do tail -n +"$n" logs/bosslab.log | grep -q "native clocks" && break; sleep 2; done
tail -n +"$n" logs/bosslab.log | grep -q "native clocks" || { echo "NO EXPEDITION"; shot landed; exit 1; }
sleep 15; printf 'invincible\n' > logs/lab_cmd.txt; sleep 2; shot landed
tail -5 logs/bosslab.log | cut -c1-200
