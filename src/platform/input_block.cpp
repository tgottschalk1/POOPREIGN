#define DIRECTINPUT_VERSION 0x0800
#include "platform/input_block.hpp"

#include <atomic>
#include <cstring>
#include <windows.h>
#include <dinput.h>
#include <MinHook.h>
#include "platform/log.hpp"

namespace nbl::platform::input_block {
namespace {
using StateFn = HRESULT(WINAPI*)(IDirectInputDevice8W*, DWORD, LPVOID);
using DataFn = HRESULT(WINAPI*)(IDirectInputDevice8W*, DWORD, LPDIDEVICEOBJECTDATA, LPDWORD, DWORD);
std::atomic<bool> g_on{false}, g_tail{false};
std::atomic<ULONGLONG> g_until{0};
std::atomic<unsigned> g_held{0};
std::atomic<unsigned> g_interact{0};
StateFn g_state[2]{};
DataFn g_data[2]{};

template <int N> HRESULT WINAPI HkState(IDirectInputDevice8W* d, DWORD size, LPVOID out) {
    const HRESULT r = g_state[N](d, size, out);
    if (SUCCEEDED(r) && out && On()) std::memset(out, 0, size), ++g_held;
    else if (SUCCEEDED(r) && out && size == 256 && g_interact.load()) static_cast<BYTE*>(out)[DIK_F] = 0;
    return r;
}
template <int N> HRESULT WINAPI HkData(IDirectInputDevice8W* d, DWORD size, LPDIDEVICEOBJECTDATA out, LPDWORD count, DWORD flags) {
    const HRESULT r = g_data[N](d, size, out, count, flags);
    if (SUCCEEDED(r) && count && out && On()) *count = 0, ++g_held;
    else if (SUCCEEDED(r) && count && out && size >= sizeof(DIDEVICEOBJECTDATA_DX3) && g_interact.load()) {  // presses only: a release must get through
        auto* bytes = reinterpret_cast<BYTE*>(out);
        DWORD kept = 0;
        for (DWORD i = 0; i < *count; ++i) {
            const auto* e = reinterpret_cast<const DIDEVICEOBJECTDATA*>(bytes + i * size);
            if (e->dwOfs == DIK_F && (e->dwData & 0x80)) continue;
            if (kept != i) std::memmove(bytes + kept * size, bytes + i * size, size);
            ++kept;
        }
        *count = kept;
    }
    return r;
}
void Install() {
    static bool done = false;
    if (std::exchange(done, true)) return;
    IDirectInput8W* input = nullptr;
    if (FAILED(DirectInput8Create(GetModuleHandleW(nullptr), DIRECTINPUT_VERSION, IID_IDirectInput8W, reinterpret_cast<void**>(&input), nullptr)) || !input) {
        log::Warn("input block: no DirectInput");
        return;
    }
    const GUID ids[]{GUID_SysKeyboard, GUID_SysMouse};
    void* seen = nullptr;
    void* const state[]{reinterpret_cast<void*>(&HkState<0>), reinterpret_cast<void*>(&HkState<1>)};
    void* const data[]{reinterpret_cast<void*>(&HkData<0>), reinterpret_cast<void*>(&HkData<1>)};
    for (int n = 0; n < 2; ++n) {
        IDirectInputDevice8W* device = nullptr;
        if (FAILED(input->CreateDevice(ids[n], &device, nullptr)) || !device) continue;
        void** table = *reinterpret_cast<void***>(device);
        if (table[9] != seen) {  // both kinds may share their functions
            seen = table[9];
            const bool ok = MH_CreateHook(table[9], state[n], reinterpret_cast<void**>(&g_state[n])) == MH_OK && MH_EnableHook(table[9]) == MH_OK;
            const bool too = MH_CreateHook(table[10], data[n], reinterpret_cast<void**>(&g_data[n])) == MH_OK && MH_EnableHook(table[10]) == MH_OK;
            log::Info("input block: device {} hooks {} {}", n, ok, too);
        }
        device->Release();
    }
    input->Release();
}
}  // namespace

// After closing it stays on until the keys that closed the menu are let go: a held Esc opened the game's menu and put the gun away.
bool On() {
    if (g_on.load() || GetTickCount64() < g_until.load()) return true;
    if (!g_tail.load()) return false;
    for (const int key : {VK_ESCAPE, VK_F1, VK_RETURN, VK_SPACE, VK_LBUTTON, VK_RBUTTON}) if (GetAsyncKeyState(key) & 0x8000) return true;
    g_tail = false;
    return false;
}
void HoldInteract(bool on, unsigned who) {
    if (on) Install(), g_interact |= who;
    else g_interact &= ~who;
}
bool HoldingInteract() { return g_interact.load() != 0; }
void Set(bool on) {
    if (on) Install();
    if (g_on.load() == on) return;
    if (!on) {
        g_tail = true;
        g_until = GetTickCount64() + 350;
        log::Info("input block: off, {} reads were held back", g_held.exchange(0));
    }
    g_on = on;
}
}  // namespace nbl::platform::input_block
