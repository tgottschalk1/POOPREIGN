"""MHW reference lab launcher (agent use). Runs the lab copy C:\\GameMashups\\MHWRefLab (own exe dir with
SharpPluginLoader + the MhwRefLab recorder, hard links to the owner's chunk files), never the Steam folder.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/mhwlab.py start     # back up the save, launch, mute, corner
    tools/.venv/Scripts/python.exe tools/mhw/reflab/mhwlab.py boot 533     # title -> save -> private session -> quest
    tools/.venv/Scripts/python.exe tools/mhw/reflab/mhwlab.py cmd quest 533
    tools/.venv/Scripts/python.exe tools/mhw/reflab/mhwlab.py stop      # unmute, close, restore the save

Save safety: the whole Steam remote folder of app 582010 is copied to backups/mhw_save/<time>/ before launch and put
back after the lab closes (quests autosave on return). The owner's own MHW install and config are never touched.
"""
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
LAB = Path(os.environ.get("MHW_REFLAB", "C:/GameMashups/MHWRefLab"))
STEAM = Path("C:/Program Files (x86)/Steam")
STATE = LAB / "lab_state.json"
EXE = "MonsterHunterWorld.exe"


def running():
    out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {EXE}", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if EXE.lower() in l.lower()]


def save_dirs():
    return sorted(STEAM.glob("userdata/*/582010/remote"))


def window(action):
    subprocess.run(["powershell", "-NoProfile", "-File", str(ROOT / "tools/game_window.ps1"), action, "MonsterHunterWorld"],
                   capture_output=True, text=True)


def launch_with_loader(env):
    """Start the lab exe suspended, load the lab's winmm.dll (SharpPluginLoader) into it, then resume.

    Steam does the same thing with its overlay DLL when it starts a game; that early load is what makes the loader's
    winmm.dll win over System32 (SPL install docs). Launched directly, the SteamStub-wrapped exe otherwise gets
    System32's winmm and the loader never runs. Returns the pid."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)

    class SI(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("lpReserved", w.LPWSTR), ("lpDesktop", w.LPWSTR), ("lpTitle", w.LPWSTR),
                    ("dwX", w.DWORD), ("dwY", w.DWORD), ("dwXSize", w.DWORD), ("dwYSize", w.DWORD),
                    ("dwXCountChars", w.DWORD), ("dwYCountChars", w.DWORD), ("dwFillAttribute", w.DWORD),
                    ("dwFlags", w.DWORD), ("wShowWindow", w.WORD), ("cbReserved2", w.WORD), ("lpReserved2", ctypes.c_void_p),
                    ("hStdInput", w.HANDLE), ("hStdOutput", w.HANDLE), ("hStdError", w.HANDLE)]

    class PI(ctypes.Structure):
        _fields_ = [("hProcess", w.HANDLE), ("hThread", w.HANDLE), ("dwProcessId", w.DWORD), ("dwThreadId", w.DWORD)]

    k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, w.BOOL, w.DWORD, ctypes.c_void_p,
                                 w.LPCWSTR, ctypes.POINTER(SI), ctypes.POINTER(PI)]
    k.VirtualAllocEx.restype = ctypes.c_void_p
    k.VirtualAllocEx.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, w.DWORD, w.DWORD]
    k.WriteProcessMemory.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p]
    k.GetProcAddress.restype = ctypes.c_void_p
    k.GetProcAddress.argtypes = [w.HMODULE, ctypes.c_char_p]
    k.GetModuleHandleW.restype = w.HMODULE
    k.CreateRemoteThread.restype = w.HANDLE
    k.CreateRemoteThread.argtypes = [w.HANDLE, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    block = "".join(f"{key}={val}\0" for key, val in env.items()) + "\0"
    env_buf = ctypes.create_unicode_buffer(block, len(block))
    si, pi = SI(), PI()
    si.cb = ctypes.sizeof(SI)
    CREATE_SUSPENDED, UNICODE_ENV = 0x4, 0x400
    if not k.CreateProcessW(str(LAB / EXE), None, None, None, False, CREATE_SUSPENDED | UNICODE_ENV, env_buf, str(LAB),
                            ctypes.byref(si), ctypes.byref(pi)):
        raise OSError(ctypes.get_last_error(), "CreateProcessW failed")
    try:
        path = str(LAB / "winmm.dll")
        data = ctypes.create_unicode_buffer(path)
        size = ctypes.sizeof(data)
        remote = k.VirtualAllocEx(pi.hProcess, None, size, 0x3000, 0x04)
        k.WriteProcessMemory(pi.hProcess, remote, data, size, None)
        load = k.GetProcAddress(k.GetModuleHandleW("kernel32.dll"), b"LoadLibraryW")
        thread = k.CreateRemoteThread(pi.hProcess, None, 0, load, remote, 0, None)
        if not thread:
            raise OSError(ctypes.get_last_error(), "CreateRemoteThread failed")
        k.WaitForSingleObject(thread, 30000)
        k.CloseHandle(thread)
    finally:
        k.ResumeThread(pi.hThread)
        k.CloseHandle(pi.hThread)
        k.CloseHandle(pi.hProcess)
    return pi.dwProcessId


def start():
    if running():
        raise SystemExit("Monster Hunter: World is already running - not starting the lab (the owner may be playing).")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backups = []
    for d in save_dirs():
        target = ROOT / "backups/mhw_save" / stamp / d.parent.parent.name
        shutil.copytree(d, target)
        backups.append({"source": str(d), "backup": str(target)})
    if not backups:
        raise SystemExit("No MHW save folder found under Steam userdata - nothing to protect, refusing to guess.")
    env = {**os.environ, "MHW_REFLAB_DIR": str(LAB) + os.sep}
    pid = launch_with_loader(env)
    STATE.write_text(json.dumps({"pid": pid, "started": stamp, "saves": backups}, indent=1))
    for _ in range(90):
        time.sleep(2)
        window("quarter")
        out = subprocess.run(["powershell", "-NoProfile", "-File", str(ROOT / "tools/game_window.ps1"), "mute", "MonsterHunterWorld"],
                             capture_output=True, text=True).stdout
        if "muted" in out and not out.startswith("muted 0"):
            break
    print(f"lab started pid {pid}; save backed up to backups/mhw_save/{stamp}")


def cmd(words):
    (LAB / "reflab_cmd.txt").write_text(" ".join(words) + "\n")
    print("sent:", " ".join(words))


def key(vk, wait=1.0):
    """One key press into the lab window through the universal-modder `um` CLI (a shell script: run via Git Bash)."""
    subprocess.run([shutil.which("bash") or "bash", "-lc",
                    f"um win drive --proc MonsterHunterWorld focus 'scanmode on' 'hold {vk} 150'"], capture_output=True)
    time.sleep(wait)


def last_status(after):
    path = max((LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
    lines = [l for l in path.read_text(encoding="utf8").splitlines()[after:] if '"ev":"status"' in l]
    return json.loads(lines[-1]) if lines else None


def boot(quest):
    """Title -> first save slot -> new private Online Session ("Online Session ID Only": nobody joins) -> Astera ->
    the quest through the recorder. Key presses: F confirm, S down, Esc back."""
    time.sleep(35)                       # boot screens, startup save
    key("0x46", 4); key("0x46", 6)       # press any button, Start Game
    key("0x46", 10)                      # first save slot
    key("0x53"); key("0x46", 3)          # Create an Online Session
    for _ in range(6):
        key("0x53", 0.4)                 # down to "Private Session"
    key("0x46"); key("0x53"); key("0x46")  # open, pick "Online Session ID Only"
    key("0x53"); key("0x46", 3)          # Finish
    key("0x46", 40)                      # Yes -> Astera loads
    if quest == 0:                       # "boot 0": stay in Astera (equipment changes at an item box)
        print("in Astera")
        return
    cmd(["quest", str(quest)])
    for _ in range(30):
        time.sleep(5)
        cmd(["status"])
        time.sleep(1)
        path = max((LAB / "records").glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
        tail = [l for l in path.read_text(encoding="utf8").splitlines() if '"ev":"status"' in l][-1:]
        if tail and json.loads(tail[0]).get("monsters") and json.loads(tail[0]).get("quest") == quest:
            key("0x46", 2)               # dismiss a tutorial popup if one is shown
            print("quest", quest, "loaded")
            return
    raise SystemExit("quest did not load")


def stop():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    window("unmute")
    for pid in running():
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)
    for _ in range(30):
        if not running():
            break
        time.sleep(1)
    for s in state.get("saves", []):
        src, dst = Path(s["backup"]), Path(s["source"])
        for f in src.iterdir():
            shutil.copy2(f, dst / f.name)
        print(f"save restored: {dst}")
    STATE.unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
    elif sys.argv[1] == "start":
        start()
    elif sys.argv[1] == "boot":
        boot(int(sys.argv[2]) if len(sys.argv) > 2 else 533)
    elif sys.argv[1] == "cmd":
        cmd(sys.argv[2:])
    elif sys.argv[1] == "stop":
        stop()
