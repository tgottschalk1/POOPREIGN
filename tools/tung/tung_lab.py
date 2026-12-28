"""TUNG reference lab: dump the engine's property mappings (.usmap) from a copy of the game.

    tools/.venv/Scripts/python.exe tools/tung/tung_lab.py mappings

Runs only the copy in C:\\GameMashups\\TungRefLab\\TUNG (never the Steam folder), steam_appid.txt next to the exe (TUNG has no
Steam Cloud files), sound off, windowed. Dumper-7 (built from C:\\GameMashups\\TungRefLab\\src,
patched: mappings only, output C:\\GameMashups\\TungRefLab\\dump, unloads itself) is loaded with LoadLibraryW in a
remote thread once the engine is up. TUNG's %LOCALAPPDATA%\\TUNG\\Saved is restored from the lab backup afterwards.
"""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

LAB = Path(r"C:\GameMashups\TungRefLab")
GAME = LAB / "TUNG"
EXE = GAME / "TUNG/Binaries/Win64/TUNG-Win64-Shipping.exe"
DUMPER = LAB / "src/Dumper-7/x64/Release/Dumper-7.dll"
DUMP = LAB / "dump"
SAVED = Path(os.environ["LOCALAPPDATA"]) / "TUNG/Saved"
SAVED_BACKUP = LAB / "save_backup/Saved"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.OpenProcess.restype = wintypes.HANDLE
k32.VirtualAllocEx.restype = ctypes.c_void_p
k32.VirtualAllocEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, wintypes.DWORD, wintypes.DWORD]
k32.WriteProcessMemory.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
k32.GetModuleHandleW.restype = wintypes.HMODULE
k32.GetProcAddress.restype = ctypes.c_void_p
k32.GetProcAddress.argtypes = [wintypes.HMODULE, ctypes.c_char_p]
k32.CreateRemoteThread.restype = wintypes.HANDLE
k32.CreateRemoteThread.argtypes = [wintypes.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p,
                                   wintypes.DWORD, ctypes.c_void_p]


def guard():
    if "steamapps" in str(EXE).lower() or not EXE.exists():
        sys.exit(f"refusing: {EXE} is not the lab copy")
    # TUNG's own code uses the Steam interfaces unchecked (a "no Steam" stub crashes it), so the real DLL stays and
    # steam_appid.txt stops SteamAPI_RestartAppIfNecessary relaunching the Steam install. TUNG keeps no Steam Cloud
    # files (no userdata/<id>/4341400); its local saves are restored after every run.
    (EXE.parent / "steam_appid.txt").write_text("4341400")


def load_library(pid, dll):
    h = k32.OpenProcess(0x1F0FFF, False, pid)
    if not h:
        raise OSError(ctypes.get_last_error(), "OpenProcess")
    path = str(dll).encode("utf-16-le") + b"\0\0"
    mem = k32.VirtualAllocEx(h, None, len(path), 0x3000, 0x04)
    k32.WriteProcessMemory(h, mem, path, len(path), None)
    fn = k32.GetProcAddress(k32.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW")
    t = k32.CreateRemoteThread(h, None, 0, fn, mem, 0, None)
    if not t:
        raise OSError(ctypes.get_last_error(), "CreateRemoteThread")
    k32.WaitForSingleObject(t, 30000)
    k32.CloseHandle(t)
    k32.CloseHandle(h)


def restore_saved():
    log = SAVED / "Logs/TUNG.log"
    if log.exists():
        shutil.copy2(log, LAB / "last_run.log")
    if (SAVED / "Crashes").exists():
        shutil.copytree(SAVED / "Crashes", LAB / "crashes", dirs_exist_ok=True)
    if SAVED_BACKUP.exists():
        if SAVED.exists():
            shutil.rmtree(SAVED)
        shutil.copytree(SAVED_BACKUP, SAVED)


def mappings(boot_s=25, timeout_s=240):
    guard()
    DUMP.mkdir(exist_ok=True)
    before = {p: p.stat().st_mtime for p in DUMP.rglob("*.usmap")}
    proc = subprocess.Popen([str(EXE), "-windowed", "-ResX=960", "-ResY=540", "-nosound", "-nosplash"], cwd=EXE.parent)
    try:
        time.sleep(boot_s)
        if proc.poll() is not None:
            raise RuntimeError(f"TUNG exited during boot ({proc.returncode})")
        load_library(proc.pid, DUMPER)
        end = time.time() + timeout_s
        while time.time() < end:
            new = [p for p in DUMP.rglob("*.usmap") if before.get(p) != p.stat().st_mtime]
            if new and time.time() - max(p.stat().st_mtime for p in new) > 5:
                for p in new:
                    print(p, p.stat().st_size)
                return new
            if proc.poll() is not None:
                raise RuntimeError(f"TUNG exited ({proc.returncode})")
            time.sleep(2)
        raise TimeoutError("no .usmap written")
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
        restore_saved()


if __name__ == "__main__":
    if sys.argv[1:] == ["mappings"]:
        mappings()
    else:
        sys.exit(__doc__)
