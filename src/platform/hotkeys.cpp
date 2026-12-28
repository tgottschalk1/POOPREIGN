#include "platform/hotkeys.hpp"

#include <windows.h>

#include <array>

namespace nbl::platform::hotkeys {

namespace {
std::array<bool, 256> g_now{}, g_prev{};
}

bool GameIsForeground() {
    HWND fg = GetForegroundWindow();
    if (!fg) return false;
    DWORD pid = 0;
    GetWindowThreadProcessId(fg, &pid);
    return pid == GetCurrentProcessId();
}

void Poll() {
    g_prev = g_now;
    const bool fg = GameIsForeground();
    for (int vk = 0; vk < 256; ++vk) g_now[vk] = fg && (GetAsyncKeyState(vk) & 0x8000) != 0;
}

bool Pressed(int vk) { return g_now[vk & 0xFF] && !g_prev[vk & 0xFF]; }
bool Held(int vk) { return g_now[vk & 0xFF]; }

}  // namespace nbl::platform::hotkeys
