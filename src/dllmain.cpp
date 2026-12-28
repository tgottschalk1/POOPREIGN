// NightreignBossLab.dll entry point. Loaded by me3 (profile `natives`). DllMain only starts the bootstrap thread;
// all work happens outside the loader lock.
#include <windows.h>

namespace nbl::app {
void Bootstrap(void* module);
}

namespace {
DWORD WINAPI BootstrapThread(LPVOID module) {
    nbl::app::Bootstrap(module);
    return 0;
}
}  // namespace

BOOL APIENTRY DllMain(HMODULE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) {
        DisableThreadLibraryCalls(module);
        if (HANDLE t = CreateThread(nullptr, 0, &BootstrapThread, module, 0, nullptr)) CloseHandle(t);
    }
    return TRUE;
}
