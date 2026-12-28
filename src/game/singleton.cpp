#include "game/singleton.hpp"

#include <windows.h>

#include <chrono>
#include <cstring>
#include <span>
#include <thread>
#include <unordered_map>

#include "game/memory.hpp"
#include "game/rva.hpp"
#include "game/singleton_scan.hpp"
#include "platform/log.hpp"

namespace nbl::game::singletons {

namespace log = nbl::platform::log;

namespace {
std::unordered_map<std::string, uintptr_t> g_map;  // name -> address of static pointer
size_t g_derived = 0, g_fd4 = 0;

struct SectionRange {
    uint32_t va = 0, size = 0;
};
bool FindSection(const char* name, SectionRange& out) {
    const uintptr_t base = ModuleBase();
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(base + dos->e_lfanew);
    const IMAGE_SECTION_HEADER* sec = IMAGE_FIRST_SECTION(nt);
    for (WORD i = 0; i < nt->FileHeader.NumberOfSections; ++i) {
        if (std::strncmp(reinterpret_cast<const char*>(sec[i].Name), name, 8) == 0) {
            out = {sec[i].VirtualAddress, sec[i].Misc.VirtualSize};
            return true;
        }
    }
    return false;
}

struct GetNameCtx {
    uintptr_t fn, reflection;
    const char* result;
};
void CallGetName(void* p) {
    auto* c = static_cast<GetNameCtx*>(p);
    using Fn = const char* (*)(const void*);
    c->result = reinterpret_cast<Fn>(c->fn)(reinterpret_cast<const void*>(c->reflection));
}

std::string SafeCString(uintptr_t p) {
    std::string s;
    for (size_t i = 0; i < 128; ++i) {
        const auto ch = Read<char>(p + i);
        if (!ch || *ch == '\0') break;
        s.push_back(*ch);
    }
    return s;
}

bool Elapsed(std::chrono::steady_clock::time_point start, uint32_t ms) {
    return std::chrono::steady_clock::now() - start > std::chrono::milliseconds(ms);
}
}  // namespace

bool Initialize(uint32_t timeoutMs) {
    const auto start = std::chrono::steady_clock::now();
    const uintptr_t base = ModuleBase();

    // 1. Nightreign: no known "system init" global yet - the scan below works on the static image, and the FD4 names
    //    are only taken once the game has created its first singleton (step 3), which is the same guarantee.
    // 2. Scan .text for singleton accessor patterns.
    SectionRange text, data;
    if (!FindSection(".text", text) || !FindSection(".data", data)) {
        log::Error("singletons: .text/.data section not found");
        return false;
    }
    const auto r = scan::ScanSingletons(
        std::span<const uint8_t>(reinterpret_cast<const uint8_t*>(base + text.va), text.size), text.va, data.va,
        data.size);
    log::Info("singletons: scan found {} derived, {} FD4, get_name RVA 0x{:X}", r.derived.size(), r.fd4.size(),
              r.getNameRva);
    if (r.fd4.empty() || r.getNameRva == 0) return false;

    for (const auto& d : r.derived) g_map[SafeCString(base + d.nameRva)] = base + d.staticRva;
    g_derived = r.derived.size();

    // 3. FD4 names come from reflection; only valid once the game has created at least one singleton.
    auto anyNonNull = [&] {
        for (const auto& f : r.fd4)
            if (Read<uintptr_t>(base + f.staticRva).value_or(0) != 0) return true;
        return false;
    };
    while (!anyNonNull()) {
        if (Elapsed(start, timeoutMs)) {
            log::Error("singletons: timed out waiting for the first FD4 singleton");
            return false;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
    size_t named = 0, faulted = 0;
    for (const auto& f : r.fd4) {
        GetNameCtx ctx{base + r.getNameRva, base + f.reflectionRva, nullptr};
        if (!GuardedCall(&CallGetName, &ctx)) {
            ++faulted;
            continue;
        }
        if (!ctx.result) continue;
        const std::string name = SafeCString(reinterpret_cast<uintptr_t>(ctx.result));
        if (name.empty()) continue;
        g_map[name] = base + f.staticRva;
        ++named;
    }
    g_fd4 = named;
    log::Info("singletons: named {} of {} FD4 singletons ({} getter faults)", named, r.fd4.size(), faulted);
    for (const char* key : {"CSTask", "WorldChrMan", "SoloParamRepository", "CSFeMan", "CSCamera", "CSHavokMan",
                             "CSEventFlagMan", "GameDataMan", "CSMenuMan"}) {
        log::Info("singletons:   {:<20} static {}", key,
                  g_map.contains(key) ? std::format("RVA 0x{:X}", g_map[key] - base) : std::string("NOT FOUND"));
    }
    return named > 0;
}

uintptr_t StaticAddress(const std::string& name) {
    const auto it = g_map.find(name);
    return it == g_map.end() ? 0 : it->second;
}

uintptr_t Instance(const std::string& name) {
    const uintptr_t s = StaticAddress(name);
    return s ? Read<uintptr_t>(s).value_or(0) : 0;
}

size_t Count() { return g_map.size(); }
size_t DerivedCount() { return g_derived; }
size_t Fd4Count() { return g_fd4; }

}  // namespace nbl::game::singletons
