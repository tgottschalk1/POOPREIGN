#!/usr/bin/env bash
# Source me (harness scripts): the game window's real client size and sx() to scale clicks written for 1920x1080;
# quarter_window puts the game in the bottom-right quarter of the screen (the owner works beside it); lab_test.sh mutes agent sessions.
# `powershell -File` is blocked by the machine's execution policy, so size / quarter / mute all failed silently:
# clicks fell back to the 1920 default and the test window was never placed or muted. Per-call bypass, pwsh first.
ps_script() {
  local script=$1; shift
  if command -v pwsh >/dev/null 2>&1; then pwsh -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"
  else powershell -NoProfile -ExecutionPolicy Bypass -File "$script" "$@"; fi
}
game_size() {
  read -r GAME_W GAME_H < <(ps_script tools/game_window.ps1 size 2>/dev/null | tr -d '\r')
  GAME_W=${GAME_W:-1920}
  GAME_H=${GAME_H:-1080}
}
sy() { echo $(( $1 * GAME_H / 1080 )); }
sx() { echo $(( $1 * GAME_W / 1920 )); }
quarter_window() {
  ps_script tools/game_window.ps1 quarter >/dev/null 2>&1
  sleep 1; game_size
}
game_mute() { ps_script tools/game_window.ps1 mute >/dev/null 2>&1; }
# `um` (universal-modder) runs `python3`; on this machine that is the Microsoft Store alias stub (no uv either), so
# every screenshot / key / click silently failed (2026-12-08: menus never advanced). Use the project's venv Python.
case ":$PATH:" in *":$PWD/tools/pyshim:"*) ;; *) export PATH="$PWD/tools/pyshim:$PATH" ;; esac
GAME_W=1920; GAME_H=1080
tasklist 2>/dev/null | grep -qi nightreign && game_size
