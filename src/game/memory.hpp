#pragma once
// Guarded reads of game memory. Layouts are ported from another project and verified at runtime, so every
// read of a game structure goes through these: a wrong offset yields std::nullopt instead of a crash.
#include <cstdint>
#include <optional>

namespace nbl::game {

uintptr_t ModuleBase();                       // eldenring.exe image base
inline uintptr_t Rva(uint32_t rva) { return ModuleBase() + rva; }

bool IsPlausiblePointer(uintptr_t p);         // canonical user-mode address, not tiny
bool SafeCopy(void* dst, const void* src, size_t n);  // SEH-protected memcpy

template <typename T>
std::optional<T> Read(uintptr_t addr) {
    if (!IsPlausiblePointer(addr)) return std::nullopt;
    T value;
    if (!SafeCopy(&value, reinterpret_cast<const void*>(addr), sizeof(T))) return std::nullopt;
    return value;
}

// Reads a pointer field and checks it is plausible.
inline std::optional<uintptr_t> ReadPtr(uintptr_t addr) {
    auto p = Read<uintptr_t>(addr);
    if (!p || !IsPlausiblePointer(*p)) return std::nullopt;
    return p;
}

// Calls `fn(ctx)` under SEH. Returns false (and the exception code) if it faulted.
bool GuardedCall(void (*fn)(void*), void* ctx, uint32_t* exceptionCode = nullptr, uintptr_t* faultAddress = nullptr);

}  // namespace nbl::game
