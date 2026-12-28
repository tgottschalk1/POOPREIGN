"""Run an offline Boss Lab in a private Win32 desktop. Never activate it."""
import os
from pathlib import Path
import re
import subprocess
import time
import uuid

from PIL import Image
import win32api
import win32job as job
import win32process as proc
import win32service as service

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "logs/bosslab.log"
CMD = LOG.with_name("lab_cmd.txt")


def wait_for(check, seconds=15):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        result = check()
        if result:
            return result
        time.sleep(.25)
    raise TimeoutError(check)


def log():
    return LOG.read_text(errors="replace") if LOG.exists() else ""


def audio(pid, action):
    return subprocess.check_output(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
        "-File", str(ROOT/"tools/game_window.ps1"), action, "-AudioPid", str(pid)],
        creationflags=subprocess.CREATE_NO_WINDOW).strip()


class Lab:
    def __init__(self):
        self.name = "BossLab" + uuid.uuid4().hex
        self.run = ROOT / "logs" / self.name
        self.run.mkdir()
        print(self.run, flush=True)
        self.pid = None
        self.job = job.CreateJobObject(None, self.name + "Job")
        kind = job.JobObjectExtendedLimitInformation
        limits = job.QueryInformationJobObject(self.job, kind)
        limits["BasicLimitInformation"]["LimitFlags"] |= job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        job.SetInformationJobObject(self.job, kind, limits)
        self.desktop = service.CreateDesktop(self.name, 0, 0x1ff, None)

    def launch(self):
        if b"nightreign.exe" in subprocess.check_output(["tasklist", "/fi", "imagename eq nightreign.exe"]).lower() or CMD.exists():
            raise RuntimeError("Existing game or pending command")
        if LOG.exists():
            LOG.rename(self.run/"previous.log")
        info = proc.STARTUPINFO()
        info.lpDesktop = "WinSta0\\" + self.name
        info.dwFlags = 1
        info.wShowWindow = 0
        command = 'cmd.exe /d /c tools\\launch_bosslab.bat > logs\\' + self.name + '\\launch.log 2>&1'
        ph, th, _, _ = proc.CreateProcess(None, command, None, None, False,
            4 | subprocess.CREATE_NO_WINDOW, dict(os.environ, NBL_CAPTURE_DIR=str(self.run)), str(ROOT), info)
        try:
            job.AssignProcessToJobObject(self.job, ph)
        except Exception:
            win32api.TerminateProcess(ph, 1)
            raise
        proc.ResumeThread(th)
        match = wait_for(lambda: re.search(r"ImGui initialised .*hwnd 0x([0-9a-fA-F]+)", log()), 80)
        self.hwnd = int(match[1], 16)
        self.pid = self.check()
        print("Private desktop verified", self.pid, flush=True)
        wait_for(lambda: int(audio(self.pid, "mute")) > 0, 12)

    def check(self):
        if self.hwnd not in [int(h) for h in self.desktop.EnumDesktopWindows()]:
            raise RuntimeError("Game window outside isolated desktop")
        pid = proc.GetWindowThreadProcessId(self.hwnd)[1]
        handle = win32api.OpenProcess(0x1000, False, pid)
        if not job.IsProcessInJob(handle, self.job) or self.pid not in (None, pid):
            raise RuntimeError("Unowned game window")
        return pid

    def shot(self, name):
        self.check()
        frame = self.run/"frame.rgba"
        frame.unlink(missing_ok=True)
        (self.run/"capture").touch()
        wait_for(frame.exists, 8)
        with frame.open("rb") as f:
            size = tuple(map(int, f.readline().split()))
            im = Image.frombytes("RGBA", size, f.read()).convert("RGB")
        im.save(self.run/(name+".png"))
        frame.unlink()
        print(name, size, flush=True)

    def enter(self):
        self.check()
        (self.run/"confirm").touch()
        wait_for(lambda: not (self.run/"confirm").exists(), 4)

    def close(self):
        try:
            if self.pid:
                self.check()
                audio(self.pid, "unmute")
        finally:
            self.job.Close()
            if LOG.exists():
                (self.run/"session.log").write_bytes(LOG.read_bytes())


if __name__ == "__main__":
    lab = Lab()
    try:
        lab.launch()
        time.sleep(6)
        lab.shot("title")
        for i in range(5):
            lab.enter()
            time.sleep(4)
            lab.shot("menu"+str(i))
            if "discovery: COMPLETE" in log():
                break
    finally:
        lab.close()

