"""One-shot player warp beside an active native actor in an agent test session.

Requires a fresh `poopreign census`, its explicit main_player sample, and the
PID marker recorded by the agent launcher. Does not move encounter actors or
write any encounter/progression flag. Uses the runtime discovery's layout log.
"""
import argparse
import ctypes as c
from ctypes import wintypes as w
import json
import math
from pathlib import Path
import re
import struct
import time

ROOT = Path(__file__).resolve().parents[2]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("registry")
    parser.add_argument("--inspect-inactive", action="store_true", help="Visit a loaded inactive actor to diagnose native activation")
    parser.add_argument("--slot", help="Require an exact native encounter slot for a day-alternative regression")
    parser.add_argument("--distance",type=float,default=8,help="Player-only offset in metres (5 to 40)")
    args = parser.parse_args()
    if not 5<=args.distance<=40:parser.error("--distance must be between 5 and 40")
    census = ROOT/"logs/poopreign_census.json"
    if time.time()-census.stat().st_mtime > 10:
        raise RuntimeError("Take a fresh census before the one-shot test warp")
    actors = json.loads(census.read_text())["chars"]
    player = next(a for a in actors if a.get("main_player"))
    manifest = json.loads((ROOT/"data/poopreign/native_manifest.json").read_text())
    npcs = {a["npc"] for e in manifest["encounters"] for a in e["members"] if a["registry"]==args.registry}
    targets = [a for a in actors if (a.get("native_drive") or args.inspect_inactive) and a["npc"] in npcs and a["hp"]>0
               and (not args.slot or a.get("native_slot")==args.slot)]
    if not targets:
        raise RuntimeError("No active native actor matches the requested registry entry")
    target = min(targets,key=lambda a:math.dist(a["pos"],player["pos"]))
    pid = int((ROOT/"logs/agent_session.txt").read_text())
    k = c.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = [w.DWORD,w.BOOL,w.DWORD]
    k.OpenProcess.restype = w.HANDLE
    k.ReadProcessMemory.argtypes = [w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)]
    k.WriteProcessMemory.argtypes = [w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)]
    k.QueryFullProcessImageNameW.argtypes = [w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)]
    k.CloseHandle.argtypes = [w.HANDLE]
    process = k.OpenProcess(0x1038,False,pid)
    if not process:
        raise c.WinError(c.get_last_error())
    try:
        name, length = c.create_unicode_buffer(1024),w.DWORD(1024)
        if not k.QueryFullProcessImageNameW(process,0,name,c.byref(length)) or Path(name.value).name.lower()!="nightreign.exe":
            raise RuntimeError("Agent PID does not identify Nightreign")
        def read(address,fmt):
            size=struct.calcsize(fmt);data=c.create_string_buffer(size);done=c.c_size_t()
            if not k.ReadProcessMemory(process,address,data,size,c.byref(done)) or done.value!=size:
                raise c.WinError(c.get_last_error())
            return struct.unpack(fmt,data.raw)
        log=(ROOT/"logs/bosslab.log").read_text(encoding="utf8")
        discovered=re.findall(r"discovery: layout ([^\r\n]+)",log)
        if not discovered or f"pid {pid}" not in log:
            raise RuntimeError("No verified layout from this agent's live game session")
        offsets=dict(item.split("=",1) for item in discovered[-1].split())
        def offset(key):
            v=offsets[key]
            return int(v,0) if isinstance(v,str) else int(v)
        def position(actor):
            address=int(actor["chr"],0)
            if read(address+offset("chr_npc_param"),"<i")[0]!=actor["npc"]:
                raise RuntimeError("Census identity no longer matches the live actor")
            modules=read(address+offset("chr_modules"),"<Q")[0]
            data=read(modules+offset("mod_data"),"<Q")[0]
            hp,maxhp=read(data+offset("data_hp"),"<ii")
            if hp<=0 or maxhp!=actor["max_hp"]:
                raise RuntimeError("Census actor is dead or has been replaced")
            physics=read(modules+offset("mod_physics"),"<Q")[0]
            address=physics+offset("phys_position")
            return address,read(address,"<fff")
        address,before=position(player)
        _,at=position(target)
        after=(at[0]+args.distance,at[1]+.5,at[2])
        if not all(math.isfinite(v) for v in (*before,*after)):
            raise RuntimeError("Invalid physics position")
        value=c.create_string_buffer(struct.pack("<fff",*after));done=c.c_size_t()
        if not k.WriteProcessMemory(process,address,value,12,c.byref(done)) or done.value!=12:
            raise c.WinError(c.get_last_error())
        print(f"Agent {pid}: player {tuple(round(v,1) for v in before)} -> {tuple(round(v,1) for v in after)} beside {args.registry}; one position write")
    finally:
        k.CloseHandle(process)


if __name__ == "__main__":
    main()
