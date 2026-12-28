"""Small Windows input/screenshot helper for an already-running offline test.

Does not launch, terminate, patch or rebuild the game. Coordinates use the
1920x1080 client convention of the existing expedition harness.
"""
import argparse
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import time

u = c.WinDLL("user32", use_last_error=True)
u.SetProcessDPIAware()
u.GetForegroundWindow.restype = w.HWND
u.SetForegroundWindow.argtypes = [w.HWND]
u.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, c.c_int]
u.GetClientRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
u.ClientToScreen.argtypes = [w.HWND, c.POINTER(w.POINT)]
u.IsWindowVisible.argtypes = [w.HWND]


class Mouse(c.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD),
                ("flags", w.DWORD), ("time", w.DWORD), ("extra", c.c_size_t)]


class Keyboard(c.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("extra", c.c_size_t)]


class Data(c.Union):
    _fields_ = [("mouse", Mouse), ("keyboard", Keyboard)]


class Input(c.Structure):
    _fields_ = [("type", w.DWORD), ("data", Data)]


u.SendInput.argtypes = [w.UINT, c.POINTER(Input), c.c_int]


def window():
    found = []
    callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    @callback_type
    def callback(hwnd, _):
        title = c.create_unicode_buffer(512)
        u.GetWindowTextW(hwnd, title, len(title))
        if u.IsWindowVisible(hwnd) and title.value.upper() == "ELDEN RING NIGHTREIGN":
            found.append(hwnd)
        return True
    u.EnumWindows(callback, 0)
    if len(found) != 1:
        raise RuntimeError(f"Expected one Nightreign window, found {len(found)}")
    return found[0]


def send(value):
    if u.SendInput(1, c.byref(value), c.sizeof(Input)) != 1:
        raise c.WinError(c.get_last_error())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["key", "click", "shot", "pid"])
    p.add_argument("values", nargs="*")
    args = p.parse_args()
    hwnd = window()
    if args.action == "pid":
        pid = w.DWORD()
        u.GetWindowThreadProcessId(hwnd, c.byref(pid))
        print(pid.value)
        return
    rect, at = w.RECT(), w.POINT()
    u.GetClientRect(hwnd, c.byref(rect))
    u.ClientToScreen(hwnd, c.byref(at))
    if args.action == "shot":
        from PIL import ImageGrab
        dest = Path(args.values[0])
        dest.parent.mkdir(parents=True, exist_ok=True)
        ImageGrab.grab((at.x, at.y, at.x+rect.right, at.y+rect.bottom)).save(dest)
        return
    u.SetForegroundWindow(hwnd)
    time.sleep(.15)
    if u.GetForegroundWindow() != hwnd:
        raise RuntimeError("Game focus could not be acquired; no input sent")
    if args.action == "key":
        vk = int(args.values[0], 0)
        duration = float(args.values[1]) if len(args.values) > 1 else .15
        scan = u.MapVirtualKeyW(vk, 0)
        flags = 8 | (1 if vk in (0x25, 0x26, 0x27, 0x28) else 0)
        send(Input(1, Data(keyboard=Keyboard(0, scan, flags, 0, 0))))
        try:
            time.sleep(min(10, max(.03, duration)))
        finally:
            send(Input(1, Data(keyboard=Keyboard(0, scan, flags | 2, 0, 0))))
    else:
        x, y = map(float, args.values)
        u.SetCursorPos(int(at.x+x*rect.right/1920), int(at.y+y*rect.bottom/1080))
        send(Input(0, Data(mouse=Mouse(0, 0, 0, 2, 0, 0))))
        time.sleep(.08)
        send(Input(0, Data(mouse=Mouse(0, 0, 0, 4, 0, 0))))


if __name__ == "__main__":
    main()
