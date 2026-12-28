"""Offline client of the Terraria worker: starts it hidden, plays a scripted player, records a fight.
usage: bridge_client.py <boss npc id> [--seconds 40] [--dps 60] [--out file.jsonl] [--difficulty 0]"""
import argparse, collections, ctypes, json, math, mmap, os, struct, subprocess, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
TML = Path(r"C:/Program Files (x86)/Steam/steamapps/common/tModLoader")
SAVE = ROOT / "extracted/terraria/worker"
INPUT, STRIKES, HURT, SOUND, FRAMES, STRIDE = 256, 512, 2048, 4096, 16384, 131072
SIZE = FRAMES + STRIDE * 3
STATE = ["loading", "idle", "running", "won", "gone", "error"]
NPC = struct.Struct("<8iI5i11fi"); PROJ = struct.Struct("<10i8fi"); HEAD = struct.Struct("<10I3f")
NPC_KEYS = "slot type w h fx fy dir alpha color life lifeMax realLife flags damage x y vx vy rot scale ai0 ai1 ai2 ai3 drawY frames".split()
PROJ_KEYS = "slot type w h frame dir alpha damage identity timeLeft x y vx vy rot scale ai0 ai1 frames".split()

class Worker:
    def __init__(self):
        name = f"Local\\NightreignTerraria_{os.getpid()}"
        self.m = mmap.mmap(-1, SIZE, tagname=name)
        world = SAVE / "Worlds/NightreignArena.wld"
        args = [str(TML / "dotnet/dotnet.exe"), "tModLoader.dll", "-server", "-nosteam", "-noupnp", "-ip", "127.0.0.1", "-port", "17977",
                "-players", "1", "-savedirectory", str(SAVE), "-tmlsavedirectory", str(SAVE), "-world", str(world),
                "-autocreate", "1", "-worldname", "NightreignArena", "-difficulty", "0"]
        env = dict(os.environ, NR_BRIDGE_NAME=name, NR_PARENT_PID=str(os.getpid()), DOTNET_ROLL_FORWARD="Disable")
        self.log = open(SAVE / "worker_console.log", "w")
        self.p = subprocess.Popen(args, cwd=TML, env=env, stdin=subprocess.PIPE, stdout=self.log, stderr=subprocess.STDOUT, creationflags=0x08000000)
        self.cmd = self.strikes = self.hurts = self.sounds = 0
    def head(self): return HEAD.unpack_from(self.m, 0)
    def wait(self, state, limit):
        t = time.time()
        while time.time() - t < limit:
            if self.p.poll() is not None: raise SystemExit(f"worker exited {self.p.returncode}, see worker_console.log")
            if self.head()[3] == state: return time.time() - t
            time.sleep(.05)
        raise SystemExit(f"worker not {STATE[state]} after {limit}s (state {self.head()[3]})")
    def player(self, x, y, vx, vy, facing, hp=400, hpmax=400, flags=0, immune=0):
        struct.pack_into("<I4f4i", self.m, INPUT, 1, x, y, vx, vy, facing, hp, hpmax, flags)
        struct.pack_into("<i", self.m, INPUT + 56, immune)
    def command(self, cmd, boss=0, difficulty=0):
        self.cmd += 1
        struct.pack_into("<3i", self.m, INPUT + 40, cmd, boss, difficulty)
        struct.pack_into("<I", self.m, INPUT + 36, self.cmd)
    def strike(self, slot, kind, damage, direction):
        struct.pack_into("<4i", self.m, STRIKES + 16 * (self.strikes % 64), slot, kind, damage, direction)
        self.strikes += 1; struct.pack_into("<I", self.m, INPUT + 52, self.strikes)
    def frame(self):
        for _ in range(8):
            at = FRAMES + STRIDE * self.head()[4]
            a, tick, nc, pc, day, b, _, _ = struct.unpack_from("<2I3iI2i", self.m, at)
            raw = self.m[at + 32:at + 32 + 200 * NPC.size + pc * PROJ.size]
            if a == b and struct.unpack_from("<I", self.m, at)[0] == a:
                return tick, day, [dict(zip(NPC_KEYS, NPC.unpack_from(raw, i * NPC.size))) for i in range(nc)], \
                    [dict(zip(PROJ_KEYS, PROJ.unpack_from(raw, 200 * NPC.size + i * PROJ.size))) for i in range(pc)]
        return None
    def events(self):
        h = self.head(); hurt, sound = [], []
        while self.hurts != h[5]:
            hurt.append(struct.unpack_from("<5iI", self.m, HURT + 24 * (self.hurts % 64))); self.hurts += 1
        while self.sounds != h[6]:
            at = SOUND + 128 * (self.sounds % 64); sound.append(self.m[at + 16:at + 128].split(b"\0")[0].decode()); self.sounds += 1
        return hurt, sound
    def close(self):
        struct.pack_into("<i", self.m, INPUT + 32, 2)
        try: self.p.wait(5)
        except subprocess.TimeoutExpired: self.p.kill()

def fight(w, boss, seconds, dps, difficulty, out=None):
    h = w.head(); floor, cx = h[10], h[11]; x, y, vy, t0 = cx, floor - 21, 0.0, time.time()
    w.player(x, y, 0, 0, 1); w.command(1, boss, difficulty)
    while w.head()[9] != w.cmd: time.sleep(.005)
    last, ticks, seen, sounds, hurts, projs = 0, [], collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    ai, life, first = [], [], None
    f = open(out, "w") if out else None
    while time.time() - t0 < seconds and w.head()[3] == 2:
        fr = w.frame()
        if not fr or fr[0] == last: time.sleep(.002); continue
        tick, day, npcs, ps = fr; last = tick; ticks.append(time.perf_counter()); t = time.time() - t0
        vx = 4.0 if math.sin(t * .9) > 0 else -4.0
        if y >= floor - 21 and int(t * 60) % 110 == 0: vy = -9.0
        x += vx; y += vy; vy += .4
        if y > floor - 21: y, vy = floor - 21, 0
        w.player(x, y, vx, vy, 1 if vx > 0 else -1)
        for n in npcs: seen[n["type"]] = max(seen[n["type"]], sum(k["type"] == n["type"] for k in npcs))
        for p in ps: projs[p["type"]] += 1
        targets = [n for n in npcs if not n["flags"] & 9]
        if targets and len(ticks) % 12 == 0:
            n = min(targets, key=lambda n: (n["x"] - x) ** 2 + (n["y"] - y) ** 2); w.strike(n["slot"], n["type"], max(1, dps // 5), 1)
        b = next((n for n in npcs if n["type"] == boss), None)
        if b:
            state = (b["ai0"], b["ai1"] if abs(b["ai1"]) < 50 else None)
            if not ai or ai[-1][1] != state: ai.append((round(t, 1), state))
            life.append(b["life"]); first = first or b["lifeMax"]
        hu, so = w.events()
        for k in hu: hurts[("contact" if k[0] == 0 else "projectile", k[2], k[3])] += 1
        for s in so: sounds[s] += 1
        if f: f.write(json.dumps(dict(tick=tick, day=day, player=[x, y], npcs=npcs, projs=ps, hurt=hu, sounds=so)) + "\n")
    end = STATE[w.head()[3]]
    gaps = sorted(b - a for a, b in zip(ticks, ticks[1:]))
    r = dict(boss=boss, end=end, seconds=round(time.time() - t0, 1), ticks=len(ticks), p50ms=round(gaps[len(gaps)//2]*1000, 1) if gaps else None,
             p99ms=round(gaps[int(len(gaps)*.99)]*1000, 1) if gaps else None, lifeMax=first, lifeEnd=life[-1] if life else None,
             npcs=dict(seen), projectiles=dict(projs), hurts={str(k): v for k, v in hurts.items()}, sounds=dict(sounds.most_common(8)), ai=ai[:14], aiChanges=len(ai))
    w.command(2); return r

if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("boss", type=int, nargs="+"); a.add_argument("--seconds", type=float, default=40)
    a.add_argument("--dps", type=int, default=60); a.add_argument("--difficulty", type=int, default=0); a.add_argument("--out")
    a = a.parse_args(); w = Worker()
    try:
        print("ready after %.1fs, pid %d" % (w.wait(1, 100), w.p.pid))
        for b in a.boss: print(json.dumps(fight(w, b, a.seconds, a.dps, a.difficulty, a.out and a.out.replace("{}", str(b)))))
    finally: w.close(); print("worker exit", w.p.returncode)
