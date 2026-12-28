#include <algorithm>
#include <cstring>
#include "poopreign/coop.hpp"

namespace nbl::poopreign::coop {
bool Leads(const Run& a, uint64_t idA, const Run& b, uint64_t idB) {
    if (a.adopted != b.adopted) return !a.adopted;
    if (a.loop != b.loop) return a.loop > b.loop;
    return idA < idB;
}
bool Adopt(const Run& mine, const Run& theirs) {
    const bool sameSeed = mine.seed == theirs.seed;
    if (sameSeed && mine.loop == theirs.loop && mine.nightlord == theirs.nightlord) return false;
    if (theirs.stage == 2) return false;                                            // they won: their next loop follows in a moment
    return !(sameSeed && theirs.loop < mine.loop && theirs.stage != 0);             // still on the loop this game has already left
}
bool SameWorld(const Run& a, const Run& b) { return a.stage && b.stage && a.seed == b.seed && a.loop == b.loop; }
bool Shared(uint64_t handle) {  // the debug creator's sets 15 and 17 (game/chars.cpp) are filled by each game on its own
    const int set = int(uint32_t(handle) >> 20) - 0x100;
    return handle && handle != UINT64_MAX && set != 15 && set != 17;
}
uint64_t PuppetKey(const std::string& group, const std::string& id, int ordinal, uint64_t fight) {
    uint64_t h = 1469598103934665603ull ^ (fight * 0x9E3779B97F4A7C15ull);
    const auto add = [&](const std::string& s) { for (const unsigned char c : s) h = (h ^ c) * 1099511628211ull; h = (h ^ 255) * 1099511628211ull; };
    const auto dot = group.find('.');
    add(dot == std::string::npos ? group : group.substr(dot));
    add(id), add(std::to_string(ordinal));
    return h;
}

namespace {
constexpr uint32_t kMagic = 0x33434F50;  // "POC3"
constexpr size_t kMaxHits = 60;
template <class T> void Put(std::vector<uint8_t>& out, const T& v) { const auto* p = reinterpret_cast<const uint8_t*>(&v); out.insert(out.end(), p, p + sizeof(T)); }
struct Reader {
    const uint8_t* at; size_t left; bool ok = true;
    template <class T> T Get() {
        T v{};
        if (left < sizeof(T)) { ok = false; return v; }
        std::memcpy(&v, at, sizeof(T)), at += sizeof(T), left -= sizeof(T);
        return v;
    }
};
}  // namespace

std::vector<uint8_t> Encode(const Packet& p) {
    std::vector<uint8_t> out;
    Put(out, kMagic), Put(out, p.build), Put(out, p.run.seed), Put(out, p.run.loop), Put(out, p.run.nightlord), Put(out, p.run.previous), Put(out, p.run.stage), Put(out, p.run.seconds), Put(out, p.run.off), Put(out, p.run.adopted);
    Put(out, p.raid);
    const auto n = uint8_t(std::min<size_t>(p.raidId.size(), 60));
    Put(out, n), out.insert(out.end(), p.raidId.begin(), p.raidId.begin() + n);
    const auto hits = uint8_t(std::min(p.hits.size(), kMaxHits));
    Put(out, hits);
    for (size_t i = 0; i < hits; ++i) Put(out, p.hits[i].key), Put(out, p.hits[i].amount), Put(out, p.hits[i].puppet), Put(out, p.hits[i].npc);
    return out;
}
std::optional<Packet> Decode(const uint8_t* data, size_t size) {
    Reader r{data, size};
    if (r.Get<uint32_t>() != kMagic) return {};
    Packet p;
    p.build = r.Get<uint64_t>(), p.run.seed = r.Get<uint64_t>(), p.run.loop = r.Get<int32_t>(), p.run.nightlord = r.Get<int32_t>();
    p.run.previous = r.Get<int32_t>(), p.run.stage = r.Get<int32_t>(), p.run.seconds = r.Get<double>(), p.run.off = r.Get<uint64_t>(), p.run.adopted = r.Get<int32_t>(), p.raid = r.Get<uint32_t>();
    const auto n = r.Get<uint8_t>();
    if (!r.ok || r.left < n) return {};
    p.raidId.assign(reinterpret_cast<const char*>(r.at), n), r.at += n, r.left -= n;
    const auto hits = r.Get<uint8_t>();
    if (!r.ok || hits > kMaxHits) return {};
    for (int i = 0; i < hits; ++i) {
        Hit h;
        h.key = r.Get<uint64_t>(), h.amount = r.Get<int32_t>(), h.puppet = r.Get<uint8_t>(), h.npc = r.Get<int32_t>();
        if (h.amount < -10'000'000 || h.amount > 10'000'000) return {};
        p.hits.push_back(h);
    }
    if (!r.ok || r.left || p.run.loop < 1 || p.run.loop > 10000 || !(p.run.seconds >= 0 && p.run.seconds < 1e7)) return {};
    return p;
}

namespace {
int* Find(std::vector<std::pair<uint64_t, int>>& v, uint64_t key) {
    const auto it = std::find_if(v.begin(), v.end(), [&](const auto& x) { return x.first == key; });
    return it == v.end() ? nullptr : &it->second;
}
}  // namespace
std::vector<Hit> Health::Report(const std::vector<Puppet>& now) {
    std::vector<Hit> out;
    for (const auto& p : now) {
        int* last = Find(last_, p.key);
        if (!last) { last_.push_back({p.key, p.hp}); continue; }
        if (p.hp < *last) out.push_back({p.key, *last - p.hp, 1});
        *last = p.hp;
    }
    return out;
}
void Health::Receive(const Hit& h) {
    if (h.amount <= 0) return;
    if (int* w = Find(waiting_, h.key)) *w += h.amount;
    else waiting_.push_back({h.key, h.amount});
}
std::vector<std::pair<uintptr_t, int>> Health::Apply(const std::vector<Puppet>& now) {
    std::vector<std::pair<uintptr_t, int>> out;
    for (const auto& p : now) {
        int* w = Find(waiting_, p.key);
        int* last = Find(last_, p.key);
        if (!w || !*w || !last || p.hp <= 0) continue;
        const int left = std::max(0, p.hp - *w);
        *w = 0;
        *last = left;  // what came from the others is not reported back
        out.push_back({p.chr, left});
    }
    return out;
}
}  // namespace nbl::poopreign::coop
