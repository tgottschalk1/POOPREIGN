"""Read-only paired animation/HP timeline; never writes game state or certifies success."""
import argparse
import ctypes
import json
from pathlib import Path
import re
import struct
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--out', required=True)
    parser.add_argument('--motion', action='store_true', help='Include 50Hz position/yaw samples for movement diagnostics')
    args = parser.parse_args()
    if not 0 < args.seconds <= 60:
        parser.error('Probe duration must be between0 and60 seconds')
    log = (ROOT/'logs/bosslab.log').read_text()
    log = log[log.rfind('==== Nightreign Boss Lab'):]
    pid = int(re.search(r' pid (\d+) \|', log)[1])
    boss = int(re.findall(r'spawn #\d+: character (0x[0-9A-F]+)', log)[-1],16)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.OpenProcess.argtypes = [ctypes.c_uint32,ctypes.c_bool,ctypes.c_uint32]
    kernel.ReadProcessMemory.argtypes = [ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.POINTER(ctypes.c_size_t)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x410,False,pid)
    if not handle: raise ctypes.WinError(ctypes.get_last_error())
    samples=[]
    started=time.monotonic()
    def read(address,fmt):
        buffer=ctypes.create_string_buffer(struct.calcsize(fmt)); count=ctypes.c_size_t()
        if not kernel.ReadProcessMemory(handle,address,buffer,len(buffer),ctypes.byref(count)) or count.value != len(buffer):
            raise ctypes.WinError(ctypes.get_last_error())
        return struct.unpack(fmt,buffer.raw)
    try:
        modules=(ctypes.c_void_p*1024)(); count=ctypes.c_uint32()
        ps=ctypes.WinDLL('psapi',use_last_error=True)
        ps.EnumProcessModules.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(ctypes.c_uint32)]
        if not ps.EnumProcessModules(handle,modules,ctypes.sizeof(modules),ctypes.byref(count)):
            raise ctypes.WinError(ctypes.get_last_error())
        wcm=read(modules[0]+0x3C0F0A8,'<Q')[0]
        player=read(wcm+0x174E8,'<Q')[0]
        last=None
        while time.monotonic()-started<args.seconds:
            sample={'elapsed':round(time.monotonic()-started,3)}
            for name,actor in (('player',player),('boss',boss)):
                container=read(actor+0x1B8,'<Q')[0]
                data=read(container,'<Q')[0]; tae=read(container+0x18,'<Q')[0]; physics=read(container+0x68,'<Q')[0]
                index=read(tae+0xE8,'<I')[0]
                clip=-1; clip_time=0
                if index<10:
                    for back in range(1,11):
                        entry=read(tae+0x20+((index+10-back)%10)*0x14,'<ifffI')
                        # Match game::CurrentAnimation's newest-entry fallback.
                        # Expedition players can have no flag1 base-layer record.
                        if back==1:clip,clip_time=entry[0],entry[2]
                        if entry[4]==1:clip,clip_time=entry[0],entry[2];break
                sample[name]={'animation':clip,'time':round(clip_time,3),'hp':read(data+0x140,'<ii'),
                              'position':read(physics+0x70,'<3f'), 'quaternion':read(physics+0x50,'<4f')}
            key=tuple((sample[n]['animation'],sample[n]['hp'][0]) for n in ('player','boss'))
            if args.motion or key!=last:samples.append(sample);last=key
            time.sleep(.02)
    finally:
        kernel.CloseHandle(handle)
        Path(args.out).write_text(json.dumps({'status':'OBSERVATION_ONLY','pid':pid,'samples':samples},indent=2))
    for sample in samples if not args.motion else samples[::50]:print(sample)


if __name__=='__main__':main()
