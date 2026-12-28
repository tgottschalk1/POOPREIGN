#include "game/memory.hpp"

#include <windows.h>

#include <cstring>

namespace nbl::game {

uintptr_t ModuleBase() {
    static const uintptr_t base = reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
    return base;
}

bool IsPlausiblePointer(uintptr_t p) { return p >= 0x10000 && p < 0x00007FFF'FFFF0000ull; }

bool SafeCopy(void* dst, const void* src, size_t n) {
    __try {
        std::memcpy(dst, src, n);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

namespace {
int Filter(EXCEPTION_POINTERS* ep, uint32_t* code, uintptr_t* addr) {
    if (code) *code = ep->ExceptionRecord->ExceptionCode;
    if (addr) *addr = reinterpret_cast<uintptr_t>(ep->ExceptionRecord->ExceptionAddress);
    return EXCEPTION_EXECUTE_HANDLER;
}
}  // namespace

bool GuardedCall(void (*fn)(void*), void* ctx, uint32_t* exceptionCode, uintptr_t* faultAddress) {
    __try {
        fn(ctx);
        return true;
    } __except (Filter(GetExceptionInformation(), exceptionCode, faultAddress)) {
        return false;
    }
}

}  // namespace nbl::game
