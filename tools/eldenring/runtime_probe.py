"""Short actor smoke checks in an agent-owned, already-open offline Boss Lab.

Never launches, terminates, builds or installs the game. Results are observations
from real logs/screenshots, not full encounter or multiplayer certification.
"""
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
import game_control
from PIL import ImageGrab


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("actors", nargs="+")
    parser.add_argument("--seconds", type=float, default=16)
    parser.add_argument("--fixed-anchor", action="store_true", help="Use a manually verified clear +Z spawn lane; reset the player once between actors")
    parser.add_argument("--saved-lane", action="store_true", help="Restore the session's visually verified lane once per actor, compensating reference-camera rebases")
    parser.add_argument("--continue-ground", action="store_true", help="Record a boss falling through the verified lane, then continue testing other actors")
    parser.add_argument("--field", action="store_true", help="Observe a visually checked open expedition area, without Sparring Grounds position resets")
    args = parser.parse_args()
    if not 10 <= args.seconds <= 40:
        parser.error("Smoke observation must last 10 to 40 seconds")
    expected = int((ROOT / "logs/agent_session.txt").read_text())
    log_path = ROOT / "logs/bosslab.log"
    log = log_path.read_text(encoding="utf-8")
    session = log[log.rfind("==== POOPREIGN"):]
    if f"pid {expected} |" not in session or "discovery: COMPLETE" not in session:
        raise RuntimeError("This is not a verified agent-owned live session")
    registry = {r["id"]: r for r in json.loads((ROOT / "data/enemies.json").read_text())["entries"]}
    if any(id_ not in registry or not id_.startswith("er.") for id_ in args.actors):
        raise ValueError("Only registered ER actors are supported")
    output = ROOT / "extracted/eldenring/full_repair/runtime" / datetime.now().strftime("%Y%m%d-%H%M%S")
    output.mkdir(parents=True)
    report = dict(pid=expected, started=datetime.now().isoformat(), actors=[],
                  regulation_sha256=hashlib.sha256((ROOT / "mod/regulation.bin").read_bytes()).hexdigest(),
                  limits="Short stationary-player smoke probe. Full phases, model fidelity and multiplayer require further checks.")
    anchor = None
    if args.saved_lane:
        from runtime_anchor import Anchor
        anchor = Anchor(expected)
    reader=anchor
    if args.field:
        if anchor or args.fixed_anchor:
            raise ValueError('Field observation cannot use a Sparring Grounds reset')
        from runtime_anchor import Anchor
        reader=Anchor(expected,inspect=True)
        report['limits']='Open-field stationary-player smoke observation. Other world actors can affect damage totals; sampled actor TAE/positions are isolated. Full fidelity and multiplayer remain unverified.'

    def save():
        (output / "report.json").write_text(json.dumps(report, indent=2) + "\n")

    def live():
        hwnd = game_control.window()
        pid = wintypes.DWORD()
        game_control.u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != expected:
            raise RuntimeError("Game PID changed; no input sent")
        return hwnd

    def command(*lines):
        live()
        p = ROOT / "logs/lab_cmd.txt"
        if p.exists():
            raise RuntimeError("Another command is pending; no overwrite performed")
        p.write_text("\n".join(lines) + "\n")
        deadline = time.monotonic() + 3
        while p.exists():
            if time.monotonic() > deadline:
                raise RuntimeError("Game did not consume probe command")
            time.sleep(.1)

    def shot(path):
        hwnd = live()
        rect, at = wintypes.RECT(), wintypes.POINT()
        game_control.u.GetClientRect(hwnd, ctypes.byref(rect))
        game_control.u.ClientToScreen(hwnd, ctypes.byref(at))
        ImageGrab.grab((at.x, at.y, at.x + rect.right, at.y + rect.bottom)).save(path)

    def reset_player():
        hwnd = live()
        game_control.u.SetForegroundWindow(hwnd)
        time.sleep(.2)
        if game_control.u.GetForegroundWindow() != hwnd:
            raise RuntimeError("Cannot focus verified test window")
        scan = game_control.u.MapVirtualKeyW(0x76, 0)  # Boss Lab F7
        game_control.send(game_control.Input(1, game_control.Data(keyboard=game_control.Keyboard(0, scan, 8, 0, 0))))
        time.sleep(.1)
        game_control.send(game_control.Input(1, game_control.Data(keyboard=game_control.Keyboard(0, scan, 10, 0, 0))))
        time.sleep(.6)

    save()
    try:
        for id_ in args.actors:
            command("despawn")
            time.sleep(1.5)
            if args.fixed_anchor:
                reset_player()
            reset = None
            if anchor:
                reset = anchor.restore()
                time.sleep(1)
                command("arena")
            start = len(log_path.read_text(encoding="utf-8"))
            row = dict(id=id_, start=datetime.now().isoformat(), state="spawning", screenshots=[], player_reset=reset)
            report["actors"].append(row)
            save()
            command(("spawn " if args.fixed_anchor or anchor else "spawnfront ") + id_)
            actor = None
            recent_ids = set()
            positions = []
            if reader:
                time.sleep(.5)
                spawned_log = log_path.read_text(encoding="utf-8")[start:]
                match = re.findall(r"spawn #\d+: character (0x[0-9A-F]+)", spawned_log)
                definition = json.loads((ROOT / registry[id_]["definition"]).read_text())
                for candidate in reversed(match):
                    address=int(candidate,16)
                    if reader.read(address+reader.layout['chr_npc_param'],'i')[0]==definition['spawn']['npc_param']:
                        actor=address
                        break
                if actor is None:
                    raise RuntimeError('No spawn pointer matches the requested NPC; concurrent world spawns are excluded')
            for index, wait in enumerate((4, args.seconds - 4)):
                until = time.monotonic() + wait
                while time.monotonic() < until:
                    if reader and actor:
                        sample = reader.actor(actor, definition["spawn"]["npc_param"])
                        if sample:
                            positions.append(sample["position"])
                            recent_ids.update(e[0] for e in sample["recent_tae_entries"] if e[0] >= 0)
                    time.sleep(.15)
                path = output / (id_ + f"_{index + 1}.png")
                shot(path)
                row["screenshots"].append(str(path.relative_to(ROOT)))
                save()
            observed = log_path.read_text(encoding="utf-8")[start:]
            (output / (id_ + ".log")).write_text(observed)
            row.update(state="observed", spawned=" spawned: NpcParam " in observed,
                animations=sorted(set(map(int, re.findall(r"now playing (\d+)", observed)))),
                damage_events=[int(v) for v in re.findall(r"combat: player took (\d+) damage", observed)],
                music_engaged="audio: source music engaged registry=" + id_ + " encounter=lab" in observed,
                source_fidelity_verified=False, multiplayer_verified=False)
            row["recent_tae_ids"] = sorted(recent_ids)
            row["positions"] = positions
            row['observation_area']='expedition_open_field' if args.field else 'sparring_grounds'
            # Field terrain can legitimately be below Y=0. Flag a large fall
            # relative to spawn for terrain review, without inventing a floor.
            row["invalid_ground"] = (bool(positions) and min(p[1] for p in positions)<positions[0][1]-40) if args.field else (any(p[1] < 0 for p in positions) or bool(re.search(r"boss \([^,]+, -\d", observed)))
            row["arena_origin_changed"] = "arena anchor cleared" in observed
            if row["invalid_ground"]:
                row["state"] = "invalid_ground_retest_required"
            save()
            if (args.fixed_anchor and row["arena_origin_changed"]) or ((args.fixed_anchor or anchor) and row["invalid_ground"] and not args.continue_ground):
                command("despawn")
                raise RuntimeError("Clear spawn lane lost its floor/origin; reposition before further probes")
            print(f"{id_}: animations={row['animations']}; damage events={len(row['damage_events'])}; source music={row['music_engaged']}", flush=True)
            command("kill")
            time.sleep(2)
            death_log = log_path.read_text(encoding="utf-8")[start:]
            row["lab_death_observed"] = "defeated" in death_log.lower() or " died" in death_log.lower()
            (output / (id_ + ".log")).write_text(death_log)
            save()
        command("despawn")
        report["state"] = "finished"
        save()
    except Exception as exc:
        report.update(state="interrupted", error=str(exc))
        try:
            command('despawn')
            report['interruption_cleanup']='owned lab actor despawn requested'
        except Exception as cleanup:
            report['interruption_cleanup']='could not safely send cleanup: '+str(cleanup)
        save()
        raise
    finally:
        if reader:
            reader.close()
    print(output)


if __name__ == "__main__":
    main()
