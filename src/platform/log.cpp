#include "platform/log.hpp"

#include <windows.h>

#include <cstdio>
#include <mutex>
#include <share.h>

namespace nbl::platform::log {

namespace {
std::mutex g_mutex;
FILE* g_file = nullptr;
}  // namespace

void Init(const std::wstring& path) {
    std::lock_guard lock(g_mutex);
    if (g_file) return;
    g_file = _wfsopen(path.c_str(), L"a", _SH_DENYNO);  // shared: readable while the game runs
}

void Write(std::string_view level, std::string_view message) {
    SYSTEMTIME t;
    GetLocalTime(&t);
    const auto line = std::format("{:04}-{:02}-{:02} {:02}:{:02}:{:02}.{:03} [{}] [tid {}] {}\n", t.wYear, t.wMonth,
                                  t.wDay, t.wHour, t.wMinute, t.wSecond, t.wMilliseconds, level,
                                  GetCurrentThreadId(), message);
    std::lock_guard lock(g_mutex);
    if (g_file) {
        std::fwrite(line.data(), 1, line.size(), g_file);
        std::fflush(g_file);
    }
    OutputDebugStringA(line.c_str());
}

}  // namespace nbl::platform::log
