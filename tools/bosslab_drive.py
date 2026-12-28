"""Small adapter for the existing universal-modder Windows input/capture tools.

    python tools/bosslab_drive.py "hold 0x78 120" --shot logs/check.png

Requires the locally installed universal-modder plugin used by lab_session.sh.
"""
import argparse
import os
from pathlib import Path
import sys
import ctypes
import math
import re
import struct
import time

plugin = Path(os.environ.get("UM_PLUGIN", str(Path.home() / ".claude/plugins/cache/universal-modder/universal-modder/0.2.0")))
sys.path.insert(0, str(plugin))
from um.win import Drive, shot

p = argparse.ArgumentParser()
p.add_argument("commands", nargs="*")
p.add_argument("--shot")
p.add_argument("--probe", action="store_true", help="read live player/boss position and yaw (no writes)")
a = p.parse_args()
if a.probe:
    log = (Path(__file__).resolve().parent.parent / "logs/bosslab.log").read_text()
    # The log appends across restarts; only the newest session owns live pointers.
    log = log[log.rfind("==== Nightreign Boss Lab"):]
    pid = int(re.search(r" pid (\d+) \|", log)[1])
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_bool, ctypes.c_uint32]
    k.ReadProcessMemory.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x410, False, pid)
    if not h: raise ctypes.WinError(ctypes.get_last_error())
    def read(address, fmt):
        b = ctypes.create_string_buffer(struct.calcsize(fmt)); count = ctypes.c_size_t()
        if not k.ReadProcessMemory(h, ctypes.c_void_p(address), b, len(b), ctypes.byref(count)) or count.value != len(b):
            raise ctypes.WinError(ctypes.get_last_error())
        return struct.unpack(fmt, b.raw)
    try:
        mods = (ctypes.c_void_p * 1024)(); count = ctypes.c_uint32()
        ps = ctypes.WinDLL("psapi", use_last_error=True)
        ps.EnumProcessModules.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
        if not ps.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(count)): raise ctypes.WinError(ctypes.get_last_error())
        wcm = read(mods[0] + 0x3C0F0A8, "<Q")[0]
        player = read(wcm + 0x174E8, "<Q")[0]
        bosses = re.findall(r"spawn #\d+: character (0x[0-9A-F]+)", log)
        for label, chr_ptr in [("player", player)] + ([("boss", int(bosses[-1], 16))] if bosses else []):
            container = read(chr_ptr + 0x1B8, "<Q")[0]
            ph = read(container + 0x68, "<Q")[0]
            q = read(ph + 0x50, "<4f")
            print(label, hex(chr_ptr), "position", read(ph + 0x70, "<3f"), "quaternion", q, "yaw", math.degrees(2 * math.atan2(q[1], q[3])))
            time_act = read(container + 0x18, "<Q")[0]
            write_index = read(time_act + 0xE8, "<I")[0]
            if write_index < 10:
                for back in range(1, 5):
                    entry = read(time_act + 0x20 + ((write_index + 10 - back) % 10) * 0x14, "<ifffI")
                    if entry[4] == 1:
                        print(label, "animation", entry[0], "time", entry[2], "length", entry[3])
                        break
    finally: k.CloseHandle(h)
if a.commands:
    d = Drive("nightreign")
    print(d.ready)
    d.cmd("focus")
    d.cmd("scanmode on")
    try:
        for command in a.commands:
            if command.startswith("wait "):
                seconds = float(command.split()[1]) / 1000
                if not 0 <= seconds <= 30:
                    raise ValueError("wait must be between 0 and 30000 ms")
                time.sleep(seconds)
                print(command, "ok")
            elif command in ("right", "rdown", "rup"):
                if command != "rup": ctypes.windll.user32.mouse_event(0x8, 0, 0, 0, 0)
                if command == "right": time.sleep(0.12)
                if command != "rdown": ctypes.windll.user32.mouse_event(0x10, 0, 0, 0, 0)
                print(command, "ok")
            elif command == "middle":
                # Nightreign's default lock-on input; the adapter protocol only
                # exposes left/right clicks, so send this mouse button directly.
                ctypes.windll.user32.mouse_event(0x20, 0, 0, 0, 0)
                time.sleep(0.1)
                ctypes.windll.user32.mouse_event(0x40, 0, 0, 0, 0)
                print(command, "ok")
            elif command.startswith("look "):
                parts = command.split()
                if len(parts) != 3:
                    raise ValueError("look requires relative mouse dx dy")
                dx, dy = map(int, parts[1:])
                if abs(dx) > 2000 or abs(dy) > 1000:
                    raise ValueError("look exceeds bounded camera input")
                for step in range(10):
                    sx = round(dx * (step+1)/10) - round(dx * step/10)
                    sy = round(dy * (step+1)/10) - round(dy * step/10)
                    ctypes.windll.user32.mouse_event(1, sx, sy, 0, 0)
                    time.sleep(.02)
                print(command, "ok")
            elif command.startswith("click "):
                # A down/up pair in one render frame can be missed by ImGui
                # and the game's menus. Hold the click through several frames.
                parts = command.split()
                if len(parts) not in (3, 4):
                    raise ValueError("click requires client x y and optional right")
                d.cmd("mdown " + " ".join(parts[1:]))
                time.sleep(0.12)
                d.cmd("mup" + (" right" if len(parts) == 4 else ""))
                print(command, "ok")
            elif command.startswith("wheel "):
                clicks = int(command.split()[1])
                if not -20 <= clicks <= 20:
                    raise ValueError("wheel must be between -20 and 20 clicks")
                ctypes.windll.user32.mouse_event(0x800, 0, 0, ctypes.c_ulong(clicks * 120).value, 0)
                print(command, "ok")
            else:
                print(command, d.cmd(command))
            # Let the render and game command queues consume each action before
            # changing cursor position or sending the next selection/spawn.
            time.sleep(0.25)
    finally:
        d.p.stdin.close()
        d.p.wait(timeout=10)
if a.shot:
    print(shot(str(Path(a.shot).resolve()), exe="nightreign.exe"))
