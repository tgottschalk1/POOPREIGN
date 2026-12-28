#include "game/chr.hpp"

#include <cmath>
#include <algorithm>

#include "game/layout.hpp"
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "game/singleton.hpp"

namespace nbl::game {

namespace {
template <typename T>
bool Write(uintptr_t addr, const T& v) {
    return IsPlausiblePointer(addr) && SafeCopy(reinterpret_cast<void*>(addr), &v, sizeof(T));
}
uintptr_t Module(uintptr_t chr, int index, const char* cls) {
    if (!chr || L().chrModules < 0 || index < 0) return 0;
    const auto container = ReadPtr(chr + static_cast<size_t>(L().chrModules));
    if (!container) return 0;
    const auto m = ReadPtr(*container + static_cast<size_t>(index));
    if (!m || !rtti::Is(*m, cls)) return 0;
    if (Read<uintptr_t>(*m + 0x08).value_or(0) != chr) return 0;  // owner back-pointer
    return *m;
}
}  // namespace

uintptr_t WorldChrMan() { return singletons::Instance("WorldChrMan"); }

uintptr_t MainPlayer() {
    const uintptr_t w = WorldChrMan();
    if (!w || L().wcmPlayer < 0) return 0;
    const uintptr_t p = Read<uintptr_t>(w + static_cast<size_t>(L().wcmPlayer)).value_or(0);
    return rtti::Is(p, "PlayerIns@CS") ? p : 0;
}

uintptr_t DebugCreator() {
    const uintptr_t w = WorldChrMan();
    if (!w || L().wcmCreator < 0) return 0;
    const uintptr_t c = Read<uintptr_t>(w + static_cast<size_t>(L().wcmCreator)).value_or(0);
    return rtti::Is(c, "CSDebugChrCreator@CS") ? c : 0;
}

uint64_t Handle(uintptr_t chr) { return chr ? Read<uint64_t>(chr + static_cast<size_t>(L().chrHandle)).value_or(0) : 0; }
uint64_t LockedOn(uintptr_t player) {
    if (!player || L().playerLockedOn < 0) return 0;
    const auto h = Read<uint64_t>(player + size_t(L().playerLockedOn)).value_or(0);
    return uint32_t(h) == 0xFFFFFFFFu ? 0 : h;
}
std::optional<Vec3> LockPoint(uintptr_t chr) {
    if (!chr || L().chrLockPoint < 0) return std::nullopt;
    const auto p = Read<Vec3>(chr + size_t(L().chrLockPoint));
    return p && std::isfinite(p->x) && std::isfinite(p->y) && std::isfinite(p->z) ? p : std::nullopt;
}
int32_t NpcParam(uintptr_t chr) { return chr ? Read<int32_t>(chr + static_cast<size_t>(L().chrNpcParam)).value_or(-1) : -1; }
uintptr_t DataModule(uintptr_t chr) { return Module(chr, L().modData, "CSChrDataModule@CS"); }
uintptr_t PhysicsModule(uintptr_t chr) { return Module(chr, L().modPhysics, "CSChrPhysicsModule@CS"); }

uintptr_t TimeActModule(uintptr_t chr) { return Module(chr, L().modTimeAct, "CSChrTimeActModule@CS"); }
uintptr_t EventModule(uintptr_t chr) { return Module(chr, L().modEvent, "CSChrEventModule@CS"); }
uintptr_t BehaviorModule(uintptr_t chr) { return Module(chr, L().modBehavior, "CSChrBehaviorModule@CS"); }
bool SetAnimationSpeed(uintptr_t chr, float speed, float expected) {
    if (L().behaviorAnimSpeed < 0 || !(speed >= .25f && speed <= 3.f)) return false;
    const uintptr_t m = BehaviorModule(chr);
    if (!m) return false;
    const uintptr_t at = m + static_cast<size_t>(L().behaviorAnimSpeed);
    const float now = Read<float>(at).value_or(-1);
    if (!(std::abs(now - expected) < 1e-4f || std::abs(now - 1.f) < 1e-4f)) return false;
    return now == speed || Write(at, speed);
}

bool NativeMenuOpen() {
    const uintptr_t man = ReadPtr(Rva(0x3C149D8)).value_or(0);
    return man && Read<uint32_t>(man + 0x48).value_or(0) != 0;
}

std::optional<AnimState> CurrentAnimation(uintptr_t chr) {
    const uintptr_t t = TimeActModule(chr);
    if (!t) return std::nullopt;
    const auto w = Read<uint32_t>(t + static_cast<size_t>(L().timeActWriteIdx));
    if (!w || *w >= 10) return std::nullopt;
    // Entries: {i32 TAE id of the active graph state, f32 previous time, f32 time, f32 length, u32 base-layer flag}.
    // Each frame writes the base layer (flag 1) and additive layers (flag 0): report the newest base-layer entry.
    std::optional<AnimState> newest;
    for (uint32_t back = 1; back <= 4; ++back) {
        const uintptr_t e = t + static_cast<size_t>(L().timeActQueue) + ((*w + 10 - back) % 10) * static_cast<size_t>(L().timeActEntrySize);
        const auto id = Read<int32_t>(e);
        if (!id) continue;
        AnimState a{*id, Read<float>(e + 8).value_or(0), Read<float>(e + 0xC).value_or(0)};
        if (!newest) newest = a;
        if (Read<uint32_t>(e + 0x10).value_or(0) == 1) return a;
    }
    return newest;
}

std::vector<AnimState> RecentAnimationSamples(uintptr_t chr) {
    std::vector<AnimState> result;
    const auto t=TimeActModule(chr);
    if(!t)return result;
    const auto index=Read<uint32_t>(t+static_cast<size_t>(L().timeActWriteIdx));
    if(!index || *index>=10)return result;
    for(uint32_t back=1;back<=10;++back) {
        const auto entry=t+static_cast<size_t>(L().timeActQueue)+((*index+10-back)%10)*static_cast<size_t>(L().timeActEntrySize);
        const auto id=Read<int32_t>(entry);
        if(!id || *id<0)continue;
        const auto time=Read<float>(entry+8),length=Read<float>(entry+12);
        if(!time || !length || !std::isfinite(*time) || !std::isfinite(*length) || *time<0 || *length<0 || *time>*length+.2f)continue;
        if(std::none_of(result.begin(),result.end(),[&](const auto& sample){return sample.id==*id;}))
            result.push_back({*id,*time,*length,Read<float>(entry+4).value_or(-1)});
    }
    return result;
}

bool RequestAnimation(uintptr_t chr, int32_t id) {
    const uintptr_t ev = EventModule(chr);
    return ev && Write<int32_t>(ev + static_cast<size_t>(L().eventRequestAnim), id);
}

std::optional<std::array<int32_t, 2>> Hp(uintptr_t chr) {
    const uintptr_t d = DataModule(chr);
    if (!d || L().dataHp < 0 || L().dataMaxHp < 0) return std::nullopt;
    const auto hp = Read<int32_t>(d + static_cast<size_t>(L().dataHp));
    const auto mx = Read<int32_t>(d + static_cast<size_t>(L().dataMaxHp));
    if (!hp || !mx) return std::nullopt;
    return std::array<int32_t, 2>{*hp, *mx};
}

bool SetHp(uintptr_t chr, int32_t hp) {
    const uintptr_t d = DataModule(chr);
    return d && L().dataHp >= 0 && Write<int32_t>(d + static_cast<size_t>(L().dataHp), hp);
}

std::optional<std::array<int32_t, 2>> Stamina(uintptr_t chr) {
    const uintptr_t d = DataModule(chr);
    if (!d || L().dataHp < 0) return std::nullopt;
    const auto v = Read<std::array<int32_t, 2>>(d + static_cast<size_t>(L().dataHp) + 0x1C);
    if (!v || (*v)[1] < 40 || (*v)[1] > 1000 || (*v)[0] < -200 || (*v)[0] > (*v)[1]) return std::nullopt;
    return v;
}

bool SetStamina(uintptr_t chr, int32_t value) {
    return Stamina(chr) && Write<int32_t>(DataModule(chr) + static_cast<size_t>(L().dataHp) + 0x1C, value);
}

std::optional<Vec3> Position(uintptr_t chr) {
    const uintptr_t p = PhysicsModule(chr);
    if (!p) return std::nullopt;
    const auto v = Read<Vec3>(p + static_cast<size_t>(L().physPosition));
    if (!v || !std::isfinite(v->x) || !std::isfinite(v->y) || !std::isfinite(v->z)) return std::nullopt;
    return v;
}

bool SetPosition(uintptr_t chr, const Vec3& pos) {
    const uintptr_t p = PhysicsModule(chr);
    return p && Write<Vec3>(p + static_cast<size_t>(L().physPosition), pos);
}

std::optional<float> Yaw(uintptr_t chr) {
    const uintptr_t p = PhysicsModule(chr);
    if (!p) return std::nullopt;
    const auto q = Read<std::array<float, 4>>(p + static_cast<size_t>(L().physOrientation));
    if (!q || !std::isfinite((*q)[1]) || !std::isfinite((*q)[3])) return std::nullopt;
    return 2.0f * std::atan2((*q)[1], (*q)[3]);
}

bool SetYaw(uintptr_t chr, float yaw) {
    const uintptr_t p = PhysicsModule(chr);
    const std::array<float, 4> q{0.0f, std::sin(yaw * 0.5f), 0.0f, std::cos(yaw * 0.5f)};
    return p && Write(p + static_cast<size_t>(L().physOrientation), q);
}

std::optional<uint32_t> DebugFlags(uintptr_t chr) {
    if (!chr || L().chrDebugFlags < 0) return std::nullopt;
    return Read<uint32_t>(chr + static_cast<size_t>(L().chrDebugFlags));
}

std::optional<bool> HasSpEffect(uintptr_t chr, int32_t effect) {
    // EcTestHasSpEffectId -> 0x602A00 -> 0x3D2100 -> 0x509150.
    // Verified against both the executable and live native effect lists.
    constexpr std::array<uint8_t,7> getter={0x48,0x8b,0x89,0x90,0x01,0x00,0x00};
    constexpr std::array<uint8_t,4> list={0x48,0x8b,0x49,0x08};
    if (Read<std::array<uint8_t,7>>(Rva(0x3D2100)) != getter ||
        Read<std::array<uint8_t,4>>(Rva(0x509150)) != list) return std::nullopt;
    const auto spe=ReadPtr(chr+0x190);
    if (!spe || !rtti::Is(*spe,"SpecialEffect@CS")) return std::nullopt;
    auto node=Read<uintptr_t>(*spe+8);
    for(int n=0;node && *node && n<1024;++n) {
        const auto id=Read<int32_t>(*node+8);
        if(!id)return std::nullopt;
        if(*id==effect)return true;
        node=Read<uintptr_t>(*node+0x38);
    }
    return node && !*node ? std::optional<bool>(false) : std::nullopt;
}

std::optional<std::vector<int32_t>> ActiveSpEffects(uintptr_t chr) {
    // Same verified layout as HasSpEffect, walked once instead of once per candidate effect.
    constexpr std::array<uint8_t,7> getter={0x48,0x8b,0x89,0x90,0x01,0x00,0x00};
    constexpr std::array<uint8_t,4> list={0x48,0x8b,0x49,0x08};
    if (!chr || Read<std::array<uint8_t,7>>(Rva(0x3D2100)) != getter ||
        Read<std::array<uint8_t,4>>(Rva(0x509150)) != list) return std::nullopt;
    const auto spe=ReadPtr(chr+0x190);
    if (!spe || !rtti::Is(*spe,"SpecialEffect@CS")) return std::nullopt;
    auto node=Read<uintptr_t>(*spe+8);
    std::vector<int32_t> ids;
    for (int n=0; node && *node && n<1024; ++n) {
        const auto id=Read<int32_t>(*node+8);
        if (!id) return std::nullopt;
        ids.push_back(*id);
        node=Read<uintptr_t>(*node+0x38);
    }
    if (!node || *node) return std::nullopt;
    return ids;
}

// NR 1.3.3: 0x1FC4E2.. toggles effects with `flag ? 0x3C7FD0(chr, id, false) : 0x3CDD40(chr, id)` (the same
// ChrIns::ApplySpEffect(chr, id, dontSync) / RemoveSpEffect(chr, id) pair as ELDEN RING). Verified from the live,
// decrypted executable on 2026-10-22; the prologue bytes below are checked before every call.
bool ApplySpEffect(uintptr_t chr, int32_t effect) {
    constexpr std::array<uint8_t, 19> prologue = {0x48, 0x8b, 0xc4, 0x48, 0x89, 0x58, 0x08, 0x48, 0x89, 0x70,
                                                  0x10, 0x57, 0x48, 0x81, 0xec, 0xe0, 0x00, 0x00, 0x00};
    if (!chr || effect <= 0 || Read<std::array<uint8_t, 19>>(Rva(0x3C7FD0)) != prologue) return false;
    const auto spe = ReadPtr(chr + 0x190);
    if (!spe || !rtti::Is(*spe, "SpecialEffect@CS")) return false;
    using ApplyFn = void (*)(uintptr_t, int32_t, bool);
    reinterpret_cast<ApplyFn>(Rva(0x3C7FD0))(chr, effect, false);
    return true;
}

bool RemoveSpEffect(uintptr_t chr, int32_t effect) {
    constexpr std::array<uint8_t, 7> prologue = {0x48, 0x8b, 0x89, 0x90, 0x01, 0x00, 0x00};
    if (!chr || effect <= 0 || Read<std::array<uint8_t, 7>>(Rva(0x3CDD40)) != prologue) return false;
    const auto spe = ReadPtr(chr + 0x190);
    if (!spe || !rtti::Is(*spe, "SpecialEffect@CS")) return false;
    using RemoveFn = void (*)(uintptr_t, int32_t);
    reinterpret_cast<RemoveFn>(Rva(0x3CDD40))(chr, effect);
    return true;
}

bool SetDebugFlags(uintptr_t chr, uint32_t set, uint32_t clear) {
    if (!L().chrDebugFlagsVerified) return false;  // never write an unproven offset
    const auto f = DebugFlags(chr);
    if (!f) return false;
    const uint32_t want = (*f | set) & ~clear;
    return want == *f || Write<uint32_t>(chr + static_cast<size_t>(L().chrDebugFlags), want);
}

bool Tracked::valid() const {
    if (!chr || !IsPlausiblePointer(chr)) return false;
    return Read<uintptr_t>(chr).value_or(0) == vtable && Handle(chr) == handle;
}

Tracked Track(uintptr_t chr) {
    if (!chr) return {};
    return {chr, Handle(chr), Read<uintptr_t>(chr).value_or(0)};
}

}  // namespace nbl::game
