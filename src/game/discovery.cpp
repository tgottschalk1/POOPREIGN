#include "game/discovery.hpp"

#include <cmath>
#include <cstring>
#include <format>
#include <vector>

#include "game/chr.hpp"
#include "game/layout.hpp"
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "platform/log.hpp"

namespace nbl::game::discovery {

namespace log = platform::log;

namespace {
bool g_complete = false;

// offsets in [0, span) of `obj` holding a pointer to an object of class `cls`
std::vector<int> FindMembers(uintptr_t obj, size_t span, const char* cls) {
    std::vector<int> out;
    for (size_t o = 0; o + 8 <= span; o += 8) {
        const uintptr_t p = Read<uintptr_t>(obj + o).value_or(0);
        if (p && rtti::Is(p, cls)) out.push_back(static_cast<int>(o));
    }
    return out;
}

std::string Hex(const std::vector<int>& v) {
    std::string s;
    for (int x : v) s += std::format("0x{:X} ", x);
    return s.empty() ? "none" : s;
}
}  // namespace

bool Complete() { return g_complete; }

bool Run(std::string* report) {
    Layout& l = L();
    std::string r;
    const uintptr_t w = WorldChrMan();
    if (!w) {
        if (report) *report = "WorldChrMan not created yet";
        return false;
    }
    // PlayerIns also represents sparring dummies and other NPCs. During loading
    // the verified main-player slot is temporarily empty; an RTTI scan cannot
    // distinguish those NPCs from the controlled player. Wait for this slot.
    if (!MainPlayer()) {
        if (report) *report = std::format("waiting for main player at WorldChrMan+0x{:X}", l.wcmPlayer);
        return false;
    }
    const uintptr_t player = MainPlayer();
    if (!player) {
        if (report) *report = r + "no player loaded";
        return false;
    }
    r += std::format("player @ WCM+0x{:X} | ", l.wcmPlayer);
    if (l.wcmCreator < 0 || !DebugCreator()) {
        const auto hits = FindMembers(w, 0x30000, "CSDebugChrCreator@CS");
        r += std::format("CSDebugChrCreator* at {}| ", Hex(hits));
        if (!hits.empty()) l.wcmCreator = hits.front();
    }
    // module container: the ChrIns member pointing at an array whose slot 0 is our own CSChrDataModule
    if (l.chrModules < 0 || !DataModule(player)) {
        for (size_t o = 0x100; o < 0x800; o += 8) {
            const auto c = ReadPtr(player + o);
            if (!c) continue;
            const auto m0 = ReadPtr(*c);
            if (m0 && rtti::Is(*m0, "CSChrDataModule@CS") && Read<uintptr_t>(*m0 + 8).value_or(0) == player) {
                l.chrModules = static_cast<int>(o);
                l.modData = 0;
                break;
            }
        }
        r += std::format("modules @ ChrIns+{} | ", l.chrModules < 0 ? "?" : std::format("0x{:X}", l.chrModules));
    }
    if (l.chrModules >= 0 && (l.modPhysics < 0 || !PhysicsModule(player))) {
        const auto c = ReadPtr(player + static_cast<size_t>(l.chrModules));
        if (c) {
            const auto hits = FindMembers(*c, 0x300, "CSChrPhysicsModule@CS");
            if (!hits.empty()) l.modPhysics = hits.front();
            r += std::format("physics module @ container+{} | ", Hex(hits));
        }
    }
    if (l.chrModules >= 0) {
        const auto c = ReadPtr(player + static_cast<size_t>(l.chrModules));
        if (c && (l.modTimeAct < 0 || !TimeActModule(player))) {
            const auto hits = FindMembers(*c, 0x300, "CSChrTimeActModule@CS");
            if (!hits.empty()) l.modTimeAct = hits.front();
            r += std::format("time-act module @ container+{} | ", Hex(hits));
        }
        if (c && (l.modEvent < 0 || !EventModule(player))) {
            const auto hits = FindMembers(*c, 0x300, "CSChrEventModule@CS");
            if (!hits.empty()) l.modEvent = hits.front();
            r += std::format("event module @ container+{} | ", Hex(hits));
        }
        if (c && (l.modBehavior < 0 || !BehaviorModule(player))) {
            const auto hits = FindMembers(*c, 0x300, "CSChrBehaviorModule@CS");
            if (!hits.empty()) l.modBehavior = hits.front();
            r += std::format("behavior module @ container+{} | ", Hex(hits));
        }
    }
    // HP: i32 hp, max (ER 0x138/0x13C, base max at +0xC). Accept the first (hp, max) pair with 0 < hp <= max,
    // a plausible max, and the base max following (max == base max for an unbuffed character).
    if (const uintptr_t d = DataModule(player); d && (l.dataHp < 0 || !Hp(player))) {
        for (size_t o = 0x100; o < 0x300; o += 4) {
            const int32_t hp = Read<int32_t>(d + o).value_or(-1), mx = Read<int32_t>(d + o + 4).value_or(-1),
                          base = Read<int32_t>(d + o + 0xC).value_or(-1);
            if (hp > 0 && hp <= mx && mx >= 100 && mx <= 100000 && base >= 100 && base <= mx * 2 && base * 2 >= mx) {
                l.dataHp = static_cast<int>(o);
                l.dataMaxHp = static_cast<int>(o + 4);
                r += std::format("hp @ data+0x{:X} ({} / {}, base {}) | ", o, hp, mx, base);
                break;
            }
        }
    }
    if (const auto p = Position(player)) r += std::format("position ({:.2f}, {:.2f}, {:.2f}) @ physics+0x{:X} | ", p->x, p->y, p->z, l.physPosition);
    if (const auto f = DebugFlags(player)) r += std::format("debug flags @ ChrIns+0x{:X} = 0x{:X} | ", l.chrDebugFlags, *f);
    r += std::format("handle 0x{:016X} npcParam {}", Handle(player), NpcParam(player));
    g_complete = MainPlayer() && DataModule(player) && PhysicsModule(player) && Hp(player) && Position(player);
    if (report) *report = r;
    return g_complete;
}

void DumpObject(const char* label, uintptr_t obj, size_t size) {
    log::Info("dump: {} @ 0x{:X} ({} bytes)", label, obj, size);
    for (size_t o = 0; o < size; o += 0x10) {
        uint8_t b[16]{};
        if (!SafeCopy(b, reinterpret_cast<const void*>(obj + o), 16)) break;
        std::string hex;
        for (int i = 0; i < 16; ++i) hex += std::format("{:02x} ", b[i]);
        int32_t v[4];
        std::memcpy(v, b, 16);
        log::Info("dump: {} +{:03X}  {} i({} {} {} {})", label, o, hex, v[0], v[1], v[2], v[3]);
    }
}

int FindNpcParamOffset(uintptr_t chr, int32_t npcParam) {
    for (size_t o = 0x10; o < 0x400; o += 4)
        if (Read<int32_t>(chr + o).value_or(0) == npcParam) return static_cast<int>(o);
    return -1;
}

void DumpCreator() {
    const uintptr_t c = DebugCreator();
    if (!c) {
        log::Warn("dump: no CSDebugChrCreator (WCM+{})", L().wcmCreator);
        return;
    }
    log::Info("dump: CSDebugChrCreator @ 0x{:X} (WCM+0x{:X}), layout spawn 0x{:X} init 0x{:X} last 0x{:X}", c, L().wcmCreator,
              L().creatorSpawn, L().creatorInit, L().creatorLastCreated);
    for (size_t o = 0; o < 0x260; o += 0x10) {
        uint8_t b[16]{};
        SafeCopy(b, reinterpret_cast<const void*>(c + o), 16);
        std::string hex, txt;
        for (int i = 0; i < 16; ++i) {
            hex += std::format("{:02x} ", b[i]);
            txt += (b[i] >= 0x20 && b[i] < 0x7F) ? static_cast<char>(b[i]) : '.';
        }
        float f[4];
        std::memcpy(f, b, 16);
        log::Info("dump: +{:03X}  {} {}  f({:.3g} {:.3g} {:.3g} {:.3g})", o, hex, txt, f[0], f[1], f[2], f[3]);
    }
}

}  // namespace nbl::game::discovery
