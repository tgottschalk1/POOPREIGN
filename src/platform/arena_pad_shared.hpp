#pragma once
#include <windows.h>
#include <Xinput.h>
#include <array>
#include <string>

namespace nbl::platform {
struct ArenaPads {
    ULONGLONG timestamp=0;
    std::array<DWORD,XUSER_MAX_COUNT> results{};
    std::array<XINPUT_STATE,XUSER_MAX_COUNT> states{};
};
inline std::wstring ArenaPadName(DWORD pid) { return L"Local\\BossLabArenaPad_"+std::to_wstring(pid); }
}
