"""One player reset per probe, preserving a verified local test position.

The stationary reference camera confirms coordinate rebases. Never moves NPCs,
writes progression, touches saves or runs against an unowned game session.
"""
import ctypes as c
from ctypes import wintypes as w
import json
import math
from pathlib import Path
import re
import struct
import subprocess

ROOT = Path(__file__).resolve().parents[2]


class Anchor:
    def __init__(self, pid, inspect=False):
        self.pid = pid
        log = (ROOT / "logs/bosslab.log").read_text(encoding="utf-8")
        session = log[log.rfind("==== POOPREIGN"):]
        if f"pid {pid} |" not in session or "version guard: OK" not in session:
            raise RuntimeError("No verified agent-owned 1.3.3 session")
        if int((ROOT / "logs/agent_session.txt").read_text()) != pid:
            raise RuntimeError("Agent PID marker changed")
        self.base = int(subprocess.check_output(["powershell", "-NoProfile", "-Command",
            f"(Get-Process -Id {pid}).MainModule.BaseAddress.ToInt64()"], text=True).strip())
        self.layout = {k: int(v, 0) for k, v in (part.split("=") for part in
            re.findall(r"discovery: layout ([^\r\n]+)", session)[-1].split())}
        self.statics = {name: int(rva, 16) for name, rva in
            re.findall(r"singletons:\s+(\w+)\s+static RVA 0x([0-9A-Fa-f]+)", session)}
        self.k = c.WinDLL("kernel32", use_last_error=True)
        self.k.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        self.k.OpenProcess.restype = w.HANDLE
        self.k.ReadProcessMemory.argtypes = [w.HANDLE, c.c_void_p, c.c_void_p, c.c_size_t, c.POINTER(c.c_size_t)]
        self.k.WriteProcessMemory.argtypes = self.k.ReadProcessMemory.argtypes
        self.k.CloseHandle.argtypes = [w.HANDLE]
        self.handle = self.k.OpenProcess(0x1038, False, pid)
        if not self.handle:
            raise c.WinError(c.get_last_error())
        self.player = self.main_player()
        self.vtable, self.chr_handle = self.read(self.player, "Q")[0], self.read(self.player + self.layout["chr_handle"], "Q")[0]
        if inspect:
            self.saved = None
            return
        # This exact source lane was visually checked and produced stable,
        # damaging Maliketh combat in this agent session. Stored in ignored
        # evidence, not baked into the mod or another gameplay session.
        path = ROOT / "extracted/eldenring/full_repair/runtime_anchor.json"
        self.saved = json.loads(path.read_text())
        if self.saved["pid"] != pid or self.saved["player_handle"] != self.chr_handle:
            raise RuntimeError("Saved probe lane belongs to another player/session")

    def close(self):
        self.k.CloseHandle(self.handle)

    def read(self, address, fmt):
        size = struct.calcsize("<" + fmt)
        data, done = c.create_string_buffer(size), c.c_size_t()
        if not self.k.ReadProcessMemory(self.handle, address, data, size, c.byref(done)) or done.value != size:
            raise c.WinError(c.get_last_error())
        return struct.unpack("<" + fmt, data.raw)

    def main_player(self):
        world = self.read(self.base + self.statics["WorldChrMan"], "Q")[0]
        return self.read(world + self.layout["wcm_player"], "Q")[0]

    def origin(self):
        manager = self.read(self.base + self.statics["CSCamera"], "Q")[0]
        reference = self.read(manager + 0x10, "Q")[0]  # camera.cpp slot 1
        matrix = self.read(reference + 0x10, "20f")
        identity = (1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0)
        if any(abs(matrix[i] - value) > .001 for i, value in enumerate(identity)) or abs(matrix[16] - .75) > .001:
            raise RuntimeError("Stationary reference-camera identity changed")
        return matrix[12:15]

    def restore(self):
        if self.main_player() != self.player or self.read(self.player, "Q")[0] != self.vtable or self.read(self.player + self.layout["chr_handle"], "Q")[0] != self.chr_handle:
            raise RuntimeError("Player identity changed; no position written")
        modules = self.read(self.player + self.layout["chr_modules"], "Q")[0]
        data = self.read(modules + self.layout["mod_data"], "Q")[0]
        if self.read(data + self.layout["data_hp"], "i")[0] <= 0:
            raise RuntimeError("Player is dead; no reset performed")
        physics = self.read(modules + self.layout["mod_physics"], "Q")[0]
        address = physics + self.layout["phys_position"]
        before, origin = self.read(address, "3f"), self.origin()
        shift = [a - b for a, b in zip(origin, self.saved["origin"])]
        if abs(shift[1]) > .1 or any(abs(v / 8 - round(v / 8)) > .01 for v in (shift[0], shift[2])):
            raise RuntimeError("Reference-camera change is not a horizontal stream-grid rebase")
        after = [a + b for a, b in zip(self.saved["position"], shift)]
        if not all(math.isfinite(v) for v in (*before, *after)) or math.dist(before, after) > 100 or not 8 <= before[1] <= 13:
            raise RuntimeError("Player left the verified probe area")
        value, done = c.create_string_buffer(struct.pack("<3f", *after)), c.c_size_t()
        if not self.k.WriteProcessMemory(self.handle, address, value, 12, c.byref(done)) or done.value != 12:
            raise c.WinError(c.get_last_error())
        return dict(before=before, after=after, origin=origin)

    def actor(self, address, npc):
        if self.read(address + self.layout["chr_npc_param"], "i")[0] != npc:
            raise RuntimeError("Observed actor changed")
        modules = self.read(address + self.layout["chr_modules"], "Q")[0]
        physics = self.read(modules + self.layout["mod_physics"], "Q")[0]
        time_act = self.read(modules + self.layout["mod_time_act"], "Q")[0]
        index = self.read(time_act + self.layout["time_act_write_idx"], "I")[0]
        if index >= 10:
            return None
        entries = [self.read(time_act + self.layout["time_act_queue"] +
                   ((index + 10 - back) % 10) * self.layout["time_act_entry_size"], "ifffI")
                   for back in range(1, 11)]
        return dict(position=self.read(physics + self.layout["phys_position"], "3f"), recent_tae_entries=entries)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', action='store_true', help='Save the current visually verified lane, without moving anything')
    args = parser.parse_args()
    probe = Anchor(int((ROOT / 'logs/agent_session.txt').read_text()), inspect=True)
    try:
        modules = probe.read(probe.player + probe.layout['chr_modules'], 'Q')[0]
        physics = probe.read(modules + probe.layout['mod_physics'], 'Q')[0]
        snapshot = dict(pid=probe.pid, player_handle=probe.chr_handle,
                        position=probe.read(physics + probe.layout['phys_position'], '3f'), origin=probe.origin())
        print(json.dumps(snapshot, indent=2))
        if args.capture:
            path = ROOT / 'extracted/eldenring/full_repair/runtime_anchor.json'
            if path.exists():
                from datetime import datetime
                backup = path.with_name('runtime_anchor_' + datetime.now().strftime('%Y%m%d-%H%M%S') + '.json')
                backup.write_bytes(path.read_bytes())
            path.write_text(json.dumps(snapshot, indent=2) + '\n')
    finally:
        probe.close()
