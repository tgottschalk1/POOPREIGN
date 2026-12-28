"""Read-only executable evidence for original event/AI compatibility work.

No process writes or calls. Optional live mode reads only executable sections.
A string cross-reference is
only a lead; callers must prove signatures and ownership before using an API.
"""
import argparse
from pathlib import Path
import struct

import capstone
import pefile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--exe', type=Path, default=Path('C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game/nightreign.exe'))
    parser.add_argument('--find', action='append', default=[])
    parser.add_argument('--dump', type=Path, help='Use decrypted executable sections from an existing local crash dump')
    parser.add_argument('--live', action='store_true', help='Read decrypted sections from the already-open agent-owned test process')
    parser.add_argument('--rva', type=lambda s: int(s, 0))
    parser.add_argument('--calls', type=lambda s: int(s, 0), help='Find relative calls and their .pdata function boundaries')
    parser.add_argument('--size', type=lambda s: int(s, 0), default=0x180)
    args = parser.parse_args()
    pe = pefile.PE(str(args.exe), fast_load=True)
    raw = args.exe.read_bytes()
    if args.live:
        import ctypes as c
        from ctypes import wintypes as w
        import subprocess
        root = Path(__file__).resolve().parents[2]
        pid = int((root / 'logs/agent_session.txt').read_text())
        log = (root / 'logs/bosslab.log').read_text()
        session = log[log.rfind('==== POOPREIGN'):]
        if f'pid {pid} |' not in session or 'version guard: OK' not in session:
            raise RuntimeError('No verified agent-owned session')
        loaded_base = int(subprocess.check_output(['powershell','-NoProfile','-Command',
            f'(Get-Process -Id {pid}).MainModule.BaseAddress.ToInt64()'], text=True).strip())
        kernel = c.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.argtypes = [w.DWORD,w.BOOL,w.DWORD]
        kernel.OpenProcess.restype = w.HANDLE
        kernel.ReadProcessMemory.argtypes = [w.HANDLE,c.c_void_p,c.c_void_p,c.c_size_t,c.POINTER(c.c_size_t)]
        kernel.CloseHandle.argtypes = [w.HANDLE]
        process = kernel.OpenProcess(0x1010,False,pid)
        if not process:
            raise c.WinError(c.get_last_error())
        decrypted = bytearray(raw)
        try:
            for section in pe.sections:
                if section.Name.rstrip(b'\0') not in (b'.text',b'.rdata',b'.data',b'.pdata'):
                    continue
                for offset in range(0,section.SizeOfRawData,4096):
                    size = min(4096,section.SizeOfRawData-offset)
                    buffer, done = c.create_string_buffer(size),c.c_size_t()
                    if kernel.ReadProcessMemory(process,loaded_base+section.VirtualAddress+offset,buffer,size,c.byref(done)) and done.value==size:
                        start=section.PointerToRawData+offset
                        decrypted[start:start+size]=buffer.raw
        finally:
            kernel.CloseHandle(process)
        raw=bytes(decrypted)
        pe=pefile.PE(data=raw,fast_load=True)
    elif args.dump:
        from minidump.minidumpfile import MinidumpFile
        dump = MinidumpFile.parse(str(args.dump))
        module = next(m for m in dump.modules.modules if m.name.lower().endswith('nightreign.exe'))
        reader = dump.get_reader()
        decrypted = bytearray(raw)
        for section in pe.sections:
            if section.Name.rstrip(b'\0') not in (b'.text', b'.rdata', b'.data', b'.pdata'):
                continue
            start, size = section.PointerToRawData, section.SizeOfRawData
            decrypted[start:start+size] = reader.read(module.baseaddress + section.VirtualAddress, size)
        raw = bytes(decrypted)
        pe = pefile.PE(data=raw, fast_load=True)
    code = next(s for s in pe.sections if s.Name.rstrip(b'\0') == b'.text')
    text = code.get_data()
    base = pe.OPTIONAL_HEADER.ImageBase
    dis = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    dis.detail = True
    if args.rva is not None:
        for ins in dis.disasm(pe.get_data(args.rva, args.size), base + args.rva):
            print(f'{ins.address-base:08x} {ins.bytes.hex():24} {ins.mnemonic:9} {ins.op_str}')
    if args.calls is not None:
        import bisect
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXCEPTION']])
        functions = sorted(e.struct.BeginAddress for e in pe.DIRECTORY_ENTRY_EXCEPTION)
        at = 0
        while (at := text.find(b'\xe8', at)) >= 0:
            if at+5 <= len(text) and code.VirtualAddress+at+5+struct.unpack_from('<i',text,at+1)[0] == args.calls:
                site=code.VirtualAddress+at
                print(f'call RVA {site:#x} function {functions[bisect.bisect_right(functions,site)-1]:#x}')
            at+=1
    for term in args.find:
        for encoding in ('ascii', 'utf-16-le'):
            value = term.encode(encoding)
            start = 0
            while (at := raw.find(value, start)) >= 0:
                start = at + len(value)
                rva = pe.get_rva_from_offset(at)
                print(f'{term!r} ({encoding}) string RVA {rva:#x}')
                # The normal MSVC address form is LEA reg,[RIP+disp32]. Decode
                # every candidate instead of treating raw displacement hits as code.
                for i in range(len(text)-7):
                    if text[i] not in (0x48, 0x4c) or text[i+1] != 0x8d or text[i+2] & 0xc7 != 5:
                        continue
                    if code.VirtualAddress+i+7+struct.unpack_from('<i', text, i+3)[0] != rva:
                        continue
                    print(f'  address xref RVA {code.VirtualAddress+i:#x}')
                    for ins in dis.disasm(text[max(0,i-16):i+48], base+code.VirtualAddress+max(0,i-16)):
                        print(f'    {ins.address-base:08x} {ins.mnemonic:8} {ins.op_str}')


if __name__ == '__main__':
    main()
