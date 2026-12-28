#include "game/rtti.hpp"

#include <windows.h>

#include <cstring>
#include <mutex>
#include <unordered_map>

#include "game/memory.hpp"
#include "platform/log.hpp"

namespace nbl::game::rtti {

namespace {
std::mutex g_mutex;
std::unordered_map<std::string, uintptr_t> g_cache;

struct Range {
    uintptr_t begin = 0, end = 0;
};
Range Section(const char* name) {  // first section with that name
    const uintptr_t base = ModuleBase();
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(base + dos->e_lfanew);
    const IMAGE_SECTION_HEADER* sec = IMAGE_FIRST_SECTION(nt);
    for (WORD i = 0; i < nt->FileHeader.NumberOfSections; ++i)
        if (std::strncmp(reinterpret_cast<const char*>(sec[i].Name), name, 8) == 0)
            return {base + sec[i].VirtualAddress, base + sec[i].VirtualAddress + sec[i].Misc.VirtualSize};
    return {};
}

// memmem over a committed module range (the image is fully mapped; no guards needed for .rdata)
uintptr_t Find(const Range& r, const void* needle, size_t n, uintptr_t from) {
    const auto* hay = reinterpret_cast<const uint8_t*>(from ? from : r.begin);
    const auto* end = reinterpret_cast<const uint8_t*>(r.end);
    const auto* nd = static_cast<const uint8_t*>(needle);
    for (const uint8_t* p = hay; p + n <= end; ++p) {
        p = static_cast<const uint8_t*>(std::memchr(p, nd[0], static_cast<size_t>(end - p)));
        if (!p || p + n > end) return 0;
        if (std::memcmp(p, nd, n) == 0) return reinterpret_cast<uintptr_t>(p);
    }
    return 0;
}

uintptr_t Lookup(const std::string& cls) {
    const uintptr_t base = ModuleBase();
    const Range rdata = Section(".rdata"), data = Section(".data");
    if (!rdata.begin) return 0;
    // TypeDescriptors live in .data (writable); the name string follows the 0x10-byte header
    for (const char* prefix : {".?AV", ".?AU"}) {
        const std::string name = std::string(prefix) + cls + "@@";
        uintptr_t s = Find(data, name.c_str(), name.size() + 1, 0);
        if (!s) s = Find(rdata, name.c_str(), name.size() + 1, 0);
        if (!s) continue;
        const uint32_t tdRva = static_cast<uint32_t>(s - 0x10 - base);
        // CompleteObjectLocator (x64): u32 signature=1, offset, cdOffset, pTypeDescriptor (RVA), pClassDescriptor, pSelf
        for (uintptr_t p = Find(rdata, &tdRva, 4, 0); p; p = Find(rdata, &tdRva, 4, p + 1)) {
            const uintptr_t col = p - 0xC;
            uint32_t hdr[6]{};
            if (!SafeCopy(hdr, reinterpret_cast<const void*>(col), sizeof(hdr))) continue;
            if (hdr[0] != 1 || hdr[1] != 0 || hdr[5] != static_cast<uint32_t>(col - base)) continue;
            const uintptr_t colAbs = col;
            if (const uintptr_t ref = Find(rdata, &colAbs, 8, 0)) return ref + 8;  // vtable[-1] = &COL
        }
    }
    return 0;
}
}  // namespace

uintptr_t Vtable(const std::string& cls) {
    std::lock_guard lock(g_mutex);
    if (const auto it = g_cache.find(cls); it != g_cache.end()) return it->second;
    const uintptr_t vt = Lookup(cls);
    g_cache[cls] = vt;
    platform::log::Info("rtti: {:<28} vtable {}", cls, vt ? std::format("RVA 0x{:X}", vt - ModuleBase()) : std::string("NOT FOUND"));
    return vt;
}

bool Is(uintptr_t obj, const std::string& cls) {
    const uintptr_t vt = Vtable(cls);
    return vt && IsPlausiblePointer(obj) && Read<uintptr_t>(obj).value_or(0) == vt;
}

}  // namespace nbl::game::rtti
