#include "game/chars.hpp"

#include <algorithm>
#include <array>
#include <format>
#include <unordered_set>
#include "game/memory.hpp"
#include "game/rtti.hpp"
#include "platform/log.hpp"

namespace nbl::game::chars {
namespace {
struct Array {
    uintptr_t set = 0;  // RTTI-validated ChrSet / OpenFieldChrSet
    uint32_t offset = 0;
};
std::vector<Array> g_arrays;
uintptr_t g_wcm = 0;
constexpr uint32_t kMaxSlots = 16384;
struct Ref { uintptr_t chr=0; uint64_t metadata=0; };
static_assert(sizeof(Ref)==16);

bool IsChr(uintptr_t p, bool* player) {
    if (rtti::Is(p, "EnemyIns@CS")) { if (player) *player = false; return true; }
    if (rtti::Is(p, "PlayerIns@CS")) { if (player) *player = true; return true; }
    return false;
}
// The creator files its characters in set 15 in the game's own maps and in set 17 (76 slots) in Limveld expeditions.
// A handle names its set: (0x100 + set) << 20 | index. Seen 2026-12-24: no slot of set 17 was ever released, and
// after 76 spawns nothing appeared any more (raids, 2D night bosses).
constexpr int32_t kCreatorSets[]={15,17};
uintptr_t DebugSet(int32_t id=15) {
    if(g_wcm!=WorldChrMan() || g_arrays.empty())Discover();
    for(const auto& a:g_arrays)
        if(Read<int32_t>(a.set+8)==id && rtti::Is(a.set,"ChrSet@CS"))return a.set;
    return 0;
}
bool PoolCodeMatches() {
    // ChrSet::remove_by_index; entry initializer; allocator lookup. Matched
    // against the owner's NR executable, not offsets copied from Elden Ring.
    constexpr std::array<uint8_t,15> remove={0x48,0x89,0x5c,0x24,0x10,0x48,0x89,0x74,0x24,0x18,0x57,0x48,0x83,0xec,0x20};
    constexpr std::array<uint8_t,10> entry={0x80,0x61,0x0a,0xf8,0x48,0x8b,0xc1,0x48,0x89,0x11};
    constexpr std::array<uint8_t,7> allocator={0x4c,0x63,0x05,0x19,0xc7,0xcc,0x02};
    return Read<std::array<uint8_t,15>>(Rva(0x4adc80))==remove &&
           Read<std::array<uint8_t,10>>(Rva(0x397bd0))==entry &&
           Read<std::array<uint8_t,7>>(Rva(0xf61390))==allocator;
}
void EngineFree(uintptr_t pointer) {
    using Allocator=uintptr_t(*)(uintptr_t);
    const auto allocator=reinterpret_cast<Allocator>(Rva(0xf61390))(pointer);
    const auto vt=Read<uintptr_t>(allocator).value_or(0);
    using Free=void(*)(uintptr_t,uintptr_t);
    reinterpret_cast<Free>(Read<uintptr_t>(vt+0x68).value_or(0))(allocator,pointer);
}
}  // namespace

uint32_t DebugRoom() {
    const auto set=DebugSet();
    if(!set)return 0;
    const auto count=Read<uint32_t>(set+0x10);
    const auto entries=ReadPtr(set+0x18);
    if(!count || !entries || !*count || *count>kMaxSlots)return 0;
    uint32_t room=0;
    for(uint32_t n=0;n<*count;++n)room+=Read<uintptr_t>(*entries+16*n).value_or(1)==0;
    return room;
}
bool EnsureDebugCapacity(uint32_t capacity,std::string* why) {
    const auto fail=[&](const char* message){if(why)*why=message;return false;};
    const auto set=DebugSet();
    if(!set || !PoolCodeMatches())return fail("debug pool layout/code guard did not match");
    const auto count=Read<uint32_t>(set+0x10);
    const auto entries=ReadPtr(set+0x18);
    if(!count || !entries || !*count || *count>kMaxSlots || capacity>1024)return fail("invalid debug pool storage");
    if(*count>=capacity)return true;
    for(uint32_t n=0;n<*count;++n)
        if(Read<uintptr_t>(*entries+16*n).value_or(1)!=0)return fail("debug pool can grow only while empty; clear the test or reload the arena");
    if(Read<uint64_t>(set+0x38).value_or(1)!=0 || Read<uint64_t>(set+0x50).value_or(1)!=0)
        return fail("debug pool has entity/group mappings; growth refused");
    struct Context {uintptr_t set,oldEntries,newEntries=0;uint32_t capacity;} c{set,*entries,0,capacity};
    const bool ok=GuardedCall([](void* raw){
        auto& c=*static_cast<Context*>(raw);
        const auto allocator=ReadPtr(Rva(0x3c2d9c0)).value_or(0);
        const auto vt=Read<uintptr_t>(allocator).value_or(0);
        using Allocate=uintptr_t(*)(uintptr_t,size_t,size_t);
        c.newEntries=reinterpret_cast<Allocate>(Read<uintptr_t>(vt+0x50).value_or(0))(allocator,size_t(c.capacity)*16,8);
        if(!c.newEntries)return;
        const std::array<Ref,1024> empty{};
        SafeCopy(reinterpret_cast<void*>(c.newEntries),empty.data(),size_t(c.capacity)*16);
        using Init=uintptr_t(*)(uintptr_t,uintptr_t);
        for(uint32_t n=0;n<c.capacity;++n)
            reinterpret_cast<Init>(Rva(0x397bd0))(c.newEntries+16*n,0);
        // No live ChrIns back-pointers or native map pointers exist here.
        SafeCopy(reinterpret_cast<void*>(c.set+0x18),&c.newEntries,sizeof(c.newEntries));
        SafeCopy(reinterpret_cast<void*>(c.set+0x10),&c.capacity,sizeof(c.capacity));
        EngineFree(c.oldEntries);
    },&c);
    if(!ok || !c.newEntries || Read<uint32_t>(set+0x10)!=capacity || Read<uintptr_t>(set+0x18)!=c.newEntries)
        return fail("native debug pool allocation failed");
    platform::log::Info("lab: debug character pool expanded {} -> {} slots with the native allocator",*count,capacity);
    return true;
}

bool ReleaseDebugActor(const Tracked& actor) {
    if(!actor.valid() || !PoolCodeMatches() || !rtti::Is(actor.chr,"EnemyIns@CS"))return false;
    const int32_t id=int32_t(uint32_t(actor.handle)>>20)-0x100;
    if(std::find(std::begin(kCreatorSets),std::end(kCreatorSets),id)==std::end(kCreatorSets))return false;
    const auto hp=Hp(actor.chr);
    if(!hp || (*hp)[0]>0)return false;
    const auto set=DebugSet(id);
    const auto count=Read<uint32_t>(set+0x10);
    const auto entries=ReadPtr(set+0x18);
    const auto index=uint32_t(actor.handle)&0xfffffu;
    if(!set || !count || !entries || index>=*count || Read<uintptr_t>(*entries+16*index)!=actor.chr)return false;
    struct Context {uintptr_t set,chr;uint32_t index;bool released=false;} c{set,actor.chr,index};
    const bool ok=GuardedCall([](void* raw){
        auto& c=*static_cast<Context*>(raw);
        using Remove=uintptr_t(*)(uintptr_t,int32_t);
        const auto removed=reinterpret_cast<Remove>(Rva(0x4adc80))(c.set,int32_t(c.index));
        if(removed!=c.chr)return;
        const auto vt=Read<uintptr_t>(removed).value_or(0);
        using Destroy=void(*)(uintptr_t,uint32_t);
        // Exact per-body destruction/free sequence from native 0x4ae6f0.
        reinterpret_cast<Destroy>(Read<uintptr_t>(vt+8).value_or(0))(removed,0);
        EngineFree(removed);
        c.released=true;
    },&c);
    return ok && c.released && Read<uintptr_t>(*entries+16*index)==0;
}

int Discover(std::string* report) {
    g_arrays.clear();
    g_wcm = WorldChrMan();
    if (!g_wcm || !rtti::Vtable("EnemyIns@CS")) {
        if (report) *report = "WorldChrMan / EnemyIns not available";
        return 0;
    }
    // NR's native sets expose slot count at +0x10 and {ChrIns*, metadata}
    // storage at +0x18. Live validation found 1,600 open-field slots, including
    // 521 occupied slots after index 1,024. The old heuristic stopped at 1,024
    // or 48 empty entries and also mistook unrelated heap pointers for arrays.
    const auto setVt=rtti::Vtable("ChrSet@CS"), fieldVt=rtti::Vtable("OpenFieldChrSet@CS");
    uint32_t slots=0;
    for (uint32_t off = 0; off < 0x30000; off += 8) {
        const auto vt=Read<uintptr_t>(g_wcm+off).value_or(0);
        if(!vt || (vt!=setVt && vt!=fieldVt))continue;
        const auto count=Read<uint32_t>(g_wcm+off+0x10);
        if(!count || *count>kMaxSlots)continue;
        // Empty sets stay registered: streaming can populate them later.
        g_arrays.push_back({g_wcm+off,off});slots+=*count;
    }
    if (report) {
        std::string list;
        for (const auto& a : g_arrays) list += std::format(" +{:X}", a.offset);
        *report = std::format("{} typed native character sets ({} slots, no gap cutoff):{}", g_arrays.size(), slots, list);
    }
    return int(g_arrays.size());
}

void Forget() {
    g_arrays.clear();
    g_wcm = 0;
}

std::vector<Info> All() {
    std::vector<Info> out;
    if (g_wcm != WorldChrMan()) Forget();
    std::unordered_set<uintptr_t> seen;
    for (const auto& a : g_arrays) {
        const auto count=Read<uint32_t>(a.set+0x10);
        const auto base = ReadPtr(a.set+0x18);
        if (!base || !count || !*count || *count>kMaxSlots) continue;
        std::vector<Ref> refs(*count);
        if(!SafeCopy(refs.data(),reinterpret_cast<const void*>(*base),refs.size()*sizeof(Ref)))continue;
        for (const auto& ref:refs) {
            const uintptr_t p=ref.chr;
            bool player = false;
            if (!IsPlausiblePointer(p) || !IsChr(p, &player)) continue;
            if (!seen.insert(p).second) continue;
            Info info;
            info.chr = p;
            info.player = player;
            info.npcParam = NpcParam(p);
            info.player = player && info.npcParam <= 0;  // humanoid enemies / NPCs are PlayerIns too: players have no NpcParam
            if (const auto hp = Hp(p)) info.hp = (*hp)[0], info.maxHp = (*hp)[1];
            if (const auto pos = Position(p)) info.pos = *pos;
            out.push_back(info);
        }
    }
    return out;
}

}  // namespace nbl::game::chars
