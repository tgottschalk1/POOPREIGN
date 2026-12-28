"""Client for the RoR2 reference lab (RefLab BepInEx plugin, see docs/REFERENCE_LAB.md).

    python tools/reflab/ror2/reflab.py launch            start the lab copy (windowed), sign in, start an offline run
    python tools/reflab/ror2/reflab.py send status       one raw command
    python tools/reflab/ror2/reflab.py capture beetle golem wisp worm mithrix   scripted behaviour captures
    python tools/reflab/ror2/reflab.py quit              close the lab game

Captures land in <lab>/recordings/<key>_<scenario>.jsonl; analyse them with tools/reflab/ror2/analyze.py.
"""
import argparse
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

LAB = Path(os.environ.get("REFLAB_ROOT", r"C:\GameMashups\RoR2RefLab"))
EXE = LAB / "game" / "Risk of Rain 2.exe"
PORT = int(os.environ.get("REFLAB_PORT", "47420"))
SCENE = "golemplains"

REPO = Path(__file__).resolve().parents[3]
# Scenario geometry per character (spawn distance, radius / speed of the player's orbit); anything not listed uses
# DEFAULT. Keys are the extraction keys (extracted/ror2/<key>, boss id ror2.<key>); the master comes from boss.json.
DEFAULT = {"dist": 20, "orbit": 8, "speed": 6}
SCENARIO = {
    "beetle": {"dist": 18, "orbit": 6, "speed": 5},
    "golem": {"dist": 30, "orbit": 12, "speed": 6},
    "wisp": {"dist": 25, "orbit": 10, "speed": 6},
    "magmaworm": {"dist": 40, "orbit": 18, "speed": 7},
    "brother": {"dist": 25, "orbit": 10, "speed": 7},
    "titan": {"dist": 40, "orbit": 16, "speed": 7},
    "beetlequeen": {"dist": 35, "orbit": 14, "speed": 7},
    "vagrant": {"dist": 35, "orbit": 14, "speed": 7},
    "grandparent": {"dist": 45, "orbit": 18, "speed": 7},
    "voidraidcrab": {"dist": 60, "orbit": 25, "speed": 8},
}


def characters():
    """Roster: extraction key -> RoR2 master (bosses/RiskOfRain2/*/boss.json)."""
    out = {}
    for path in (REPO / "bosses" / "RiskOfRain2").glob("*/boss.json"):
        boss = json.loads(path.read_text(encoding="utf-8"))
        key = boss["id"].split(".", 1)[1]
        out[key] = {"master": boss["source"]["master"], "roster": path.parent.name, "boss": boss.get("kind") == "boss",
                    **DEFAULT, **SCENARIO.get(key, {})}
    roster = json.loads((REPO / "data" / "ror2_roster.json").read_text(encoding="utf-8"))["models"]
    for key, m in roster.items():  # roster entries not built yet (no boss.json)
        out.setdefault(key, {"master": m["master"], "roster": m["folder"], "boss": m.get("kind") == "boss", **DEFAULT, **SCENARIO.get(key, {})})
    return out


class Lab:
    def __init__(self, timeout=5.0):
        self.sock = socket.create_connection(("127.0.0.1", PORT), timeout=timeout)
        self.sock.settimeout(90)
        self.buf = b""

    def __call__(self, line):
        self.sock.sendall(line.encode("utf-8") + b"\n")
        while b"\n" not in self.buf:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise ConnectionError("lab closed the connection")
            self.buf += chunk
        raw, self.buf = self.buf.split(b"\n", 1)
        reply = json.loads(raw)
        if not reply.get("ok"):
            raise RuntimeError(f"{line!r}: {reply.get('error')}")
        return reply


def running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Risk of Rain 2.exe", "/FO", "CSV", "/NH"],
                         capture_output=True, text=True).stdout
    return "Risk of Rain 2.exe" in out


def connect(wait=0.0):
    deadline = time.time() + wait
    while True:
        try:
            return Lab()
        except OSError:
            if time.time() >= deadline:
                raise
            time.sleep(2)


def launch(width, height, scene):
    if not EXE.exists():
        raise SystemExit(f"lab copy missing: run tools/reflab/ror2/setup_reflab.py first ({EXE})")
    if not running():
        env = dict(os.environ, SteamAppId="632360", SteamGameId="632360", REFLAB_ROOT=str(LAB))
        # Never through Steam: Steam would start the vanilla install. The copy has its own doorstop + BepInEx.
        subprocess.Popen([str(EXE), "-screen-fullscreen", "0", "-screen-width", str(width), "-screen-height", str(height),
                          "-window-mode", "windowed"], cwd=str(EXE.parent), env=env,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        print("launched lab copy; waiting for the RefLab guard and command server ...")
        guard(time.time())
    lab = connect(wait=240)
    lab(f"window w={width} h={height}")
    lab(f"boot survivor=CommandoBody scene={scene}")
    deadline = time.time() + 240
    while time.time() < deadline:
        status = lab("status")
        if status["phase"] == "run" and status["scene"] == scene and "player" in status:
            time.sleep(3)  # let the stage settle
            home = lab("home")["pos"]
            time.sleep(2)
            print(f"lab ready: scene {scene}, arena centre {home}")
            return lab
        time.sleep(2)
    raise SystemExit(f"lab did not reach the run: {lab('status')}")


def guard(started):
    """Fail closed: the lab must show the preloader guard and the RefLab plugin before the game reaches profile
    loading; otherwise it is killed (a lab copy without them would behave like the normal game)."""
    log = EXE.parent / "BepInEx" / "LogOutput.log"
    deadline = time.time() + 120
    while time.time() < deadline:
        time.sleep(1)
        if not log.exists() or log.stat().st_mtime < started:
            continue
        text = log.read_text(encoding="utf-8", errors="replace")
        if "RefLab ready" in text and "RefLabGuard active" in text:
            return
        if "Chainloader startup complete" in text or "Error loading [RefLab" in text:
            break
    subprocess.run(["taskkill", "/IM", "Risk of Rain 2.exe", "/F"], check=False)
    raise SystemExit(f"lab stopped: RefLab guard / plugin did not load (see {log})")


def wait(lab, seconds):
    end = time.time() + seconds
    while time.time() < end:
        time.sleep(min(1.0, end - time.time()))
        if not lab("status")["tracked"]:
            return False
    return True


def capture(lab, key, home):
    if "=" in key:  # key=MasterName for a character outside the roster
        key, master = key.split("=", 1)
        c = {"master": master, "boss": False, **DEFAULT, **SCENARIO.get(key, {})}
    else:
        c = characters()[key]
    hx, hy, hz = home
    results = []
    # Scenario 1 - approach: spawn at a distance, the target stands still. Measures travel speed, stop distance,
    # attack choice / timing, facing during attacks, effects and projectiles.
    # Scenario 2 - orbit: the target circles the enemy. Measures turning, attack orientation against a moving target.
    # Scenario 3 - kite: the target walks away and back along a line. Measures chase / keep-distance behaviour.
    long_ = 2.2 if c.get("boss") else 1.0  # bosses: long cooldowns (30 s specials, summons, phases)
    for scenario, seconds in (("approach", round(22 * long_)), ("orbit", round(18 * long_)), ("kite", round(18 * long_))):
        lab("clear")
        time.sleep(1.0)
        lab(f"player x={hx} z={hz} path=hold")
        time.sleep(0.6)
        spawned = lab(f"spawn master={c['master']} dist={c['dist']} angle=0 label={key}")
        lab(f"face id={spawned['id']}")
        name = f"{key}_{scenario}"
        lab(f"record name={name} seconds={seconds}")
        if scenario == "orbit":
            time.sleep(3)
            lab(f"player path=circle cx={spawned['pos'][0]} cz={spawned['pos'][2]} radius={c['orbit']} speed={c['speed']}")
        elif scenario == "kite":
            time.sleep(3)
            lab(f"player path=line ax={hx} az={hz} bx={hx - (spawned['pos'][0] - hx)} bz={hz - (spawned['pos'][2] - hz)} speed={c['speed']}")
        alive = wait(lab, seconds + 0.5)
        lab("stop")
        lab("player path=hold")
        results.append((name, alive))
        print(f"  {name}: {'ok' if alive else 'enemy died / despawned early'}")
    lab("clear")
    return results


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("launch"); p.add_argument("--width", type=int, default=1280); p.add_argument("--height", type=int, default=720)
    p.add_argument("--scene", default=SCENE)
    p = sub.add_parser("send"); p.add_argument("line", nargs="+")
    p = sub.add_parser("capture"); p.add_argument("keys", nargs="+"); p.add_argument("--scene", default=SCENE)
    sub.add_parser("quit")
    args = parser.parse_args()
    if args.cmd == "launch":
        launch(args.width, args.height, args.scene)
    elif args.cmd == "send":
        print(json.dumps(connect()(" ".join(args.line)), indent=1))
    elif args.cmd == "capture":
        lab = launch(1280, 720, args.scene) if not running() else connect()
        home = lab("home")["pos"]
        time.sleep(2)
        print(f"home {home}")
        for key in args.keys:
            print(key)
            try:
                capture(lab, key, home)
            except Exception as error:  # one broken spawn must not end the batch
                print(f"  {key}: FAILED {error}")
                try:
                    lab("stop"); lab("clear")
                except Exception:
                    pass
    elif args.cmd == "quit":
        subprocess.run(["taskkill", "/IM", "Risk of Rain 2.exe", "/F"], check=False)


if __name__ == "__main__":
    sys.exit(main())
