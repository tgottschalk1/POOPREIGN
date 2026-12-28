#include "poopreign/loop_tables.hpp"

#include <algorithm>
#include <cmath>
#include <set>
#include <stdexcept>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::loop {
namespace {
// own generator: the same run must give the same tables after a restart, whatever the standard library does
struct Rng {
    uint64_t s;
    uint64_t Next() {
        uint64_t z = (s += 0x9E3779B97F4A7C15ull);
        z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        return z ^ (z >> 31);
    }
    double Roll() { return double(Next() >> 11) * 0x1.0p-53; }
    size_t Below(size_t n) { return size_t(Next() % n); }
};
Rng Stream(uint64_t seed, int loop, uint64_t part) {
    Rng r{seed ^ (uint64_t(loop) * 0xD6E8FEB86659FD93ull) ^ (part * 0xA0761D6478BD642Full)};
    r.Next();
    return r;
}
double At(const std::vector<double>& curve, int loop) { return curve[size_t(std::clamp(loop, 1, int(curve.size())) - 1)]; }
bool Has(const std::vector<int>& v, int x) { return std::find(v.begin(), v.end(), x) != v.end(); }
std::vector<double> Curve(const nlohmann::json& j, double low, double high) {
    auto v = j.get<std::vector<double>>();
    if (v.empty()) throw std::runtime_error("loop tables: empty curve");
    for (size_t i = 0; i < v.size(); ++i)
        if (!(v[i] >= low && v[i] <= high) || (i && v[i] < v[i - 1])) throw std::runtime_error("loop tables: a curve must rise inside its limits");
    return v;
}
}  // namespace

LoopTables LoopTables::FromJson(const nlohmann::json& j) {
    LoopTables t;
    const auto& n = j.at("nights");
    for (const auto& r : n.at("layouts")) t.layouts.push_back({r.at(0), {r.at(1), r.at(2)}, {r.at(3), r.at(4)}});
    for (size_t k = 0; k < 2; ++k) t.rare[k] = n.at("rare").at(k).get<std::vector<int>>();
    for (const auto& p : n.at("apart")) t.apart.emplace_back(p.at(0).get<int>(), p.at(1).get<int>());
    t.nightUpgrade = Curve(n.at("upgrade"), 0, 1);
    for (const auto& s : j.at("sites").at("list")) {
        Site site{s.at("site"), {}, s.at("ours").get<std::vector<int>>(), s.at("rare").get<std::vector<int>>()};
        for (const auto& l : s.at("lots")) site.lots.push_back({l.at(0), l.at(1), l.at(2)});
        t.sites.push_back(std::move(site));
    }
    t.siteUpgrade = Curve(j.at("sites").at("upgrade"), 0, 1);
    const char* kinds[] = {"rare", "legendary", "strike"};
    for (size_t k = 0; k < 3; ++k) t.factor[k] = Curve(j.at("loot").at("factor").at(kinds[k]), 1, 100);
    for (const auto& [table, rows] : j.at("loot").at("weights").items())
        for (const auto& r : rows) {
            const int kind = r.at(3).get<int>();
            if (kind < 0 || kind > 2) throw std::runtime_error("loop tables: unknown kind of roll");
            t.weights.push_back({table, r.at(0), "lotItemBasePoint0" + std::to_string(r.at(1).get<int>()), r.at(2), kind});
        }
    for (const auto& s : j.at("shops")) t.swaps.push_back({s.at(0), {s.at(1), s.at(2), s.at(3), s.at(5)}, s.at(4)});
    if (const auto c = j.find("codex"); c != j.end()) {
        t.enemyGroups = c->at("enemies").get<std::vector<std::string>>(), t.weaponGroups = c->at("weapons").get<std::vector<std::string>>();
        if (t.enemyGroups.size() > 32 || t.weaponGroups.size() > 32) throw std::runtime_error("loop tables: too many games");
        for (const auto& [map, m] : c->at("nights").items()) t.nights.push_back({std::stoi(map), {m.at(0), m.at(1)}});
        for (const auto& [site, vs] : c->at("sites").items())
            for (const auto& [v, mask] : vs.items()) t.places.push_back({{std::stoi(site), std::stoi(v)}, mask.get<uint32_t>()});
        std::sort(t.nights.begin(), t.nights.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
        std::sort(t.places.begin(), t.places.end(), [](const auto& a, const auto& b) { return a.first < b.first; });
        for (const auto& r : c->at("custom")) t.stand.push_back({r.at(0), {"EquipParamCustomWeapon", r.at(1), r.at(2), r.at(4)}, r.at(3)});
        const int strikes = int(std::find(t.weaponGroups.begin(), t.weaponGroups.end(), "strikes") - t.weaponGroups.begin());
        for (const auto& r : c->at("stalls")) t.stand.push_back({strikes, {"ShopLineupParam", r.at(0), r.at(1), r.at(3)}, r.at(2)});
    }
    if (const auto c = j.find("coop"); c != j.end()) {
        t.flat = c->at("nights").get<std::vector<int>>();
        for (const auto& l : c->at("evergaols")) {
            t.gaols.push_back({l.at(0), l.at(1), l.at(2), l.at(3), l.at(4).get<std::vector<int>>()});
            if (t.gaols.back().options.empty()) throw std::runtime_error("loop tables: an evergaol without a 3D fight");
        }
    }
    return t;
}

// the same boss never twice in a run: not next to itself as extra boss, not on both nights
bool LoopTables::Fits(const std::vector<std::array<int, 2>>& now, size_t i, size_t night, int boss) const {
    if (boss == layouts[i].extra[0] || boss == layouts[i].extra[1]) return false;
    const int other = now[i][1 - night];
    for (const auto& [a, b] : apart) {
        const int mine = night ? b : a, theirs = night ? a : b;
        if (mine == boss && (theirs == other || theirs == layouts[i].extra[1 - night])) return false;
    }
    return true;
}

std::vector<std::array<int, 2>> LoopTables::Bosses(uint64_t seed, int loop) const {
    std::vector<std::array<int, 2>> out(layouts.size());
    for (size_t i = 0; i < layouts.size(); ++i) out[i] = layouts[i].boss;
    const auto fits = [&](size_t i, size_t night, int boss) { return Fits(out, i, night, boss); };
    for (size_t night = 0; night < 2; ++night) {
        auto rng = Stream(seed, loop, 1 + night);
        // 1. shuffle: every boss keeps its number of layouts, but can now meet every Nightlord
        for (size_t i = layouts.size(); i > 1; --i) {
            const size_t a = i - 1, b = rng.Below(i);
            const int x = out[a][night], y = out[b][night];
            if (fits(a, night, y) && fits(b, night, x)) out[a][night] = y, out[b][night] = x;
        }
        // 2. some layouts trade an ordinary boss for a rare one
        const double chance = At(nightUpgrade, loop);
        const auto& pool = rare[night];
        for (size_t i = 0; i < layouts.size(); ++i) {
            if (rng.Roll() >= chance || pool.empty() || Has(pool, out[i][night])) continue;
            const int pick = pool[rng.Below(pool.size())];
            if (fits(i, night, pick)) out[i][night] = pick;
        }
    }
    return out;
}

std::vector<std::vector<int>> LoopTables::Variations(uint64_t seed, int loop) const {
    std::vector<std::vector<int>> out;
    const double chance = At(siteUpgrade, loop);
    for (const auto& s : sites) {
        auto rng = Stream(seed, loop, 1000 + uint64_t(s.id));
        auto& now = out.emplace_back();
        std::set<std::pair<int, int>> taken;  // (pattern, variation of ours): its entity numbers exist once
        for (const auto& l : s.lots) {
            now.push_back(l.variation);
            if (Has(s.ours, l.variation)) taken.emplace(l.pattern, l.variation);
        }
        for (size_t i = 0; i < s.lots.size(); ++i) {
            if (rng.Roll() >= chance || s.rare.empty() || Has(s.rare, now[i])) continue;
            const int pick = s.rare[rng.Below(s.rare.size())];
            if (!taken.emplace(s.lots[i].pattern, pick).second) continue;
            taken.erase({s.lots[i].pattern, now[i]});
            now[i] = pick;
        }
    }
    return out;
}

LoopTables::Night LoopTables::NightOf(int map) const {
    const auto it = std::lower_bound(nights.begin(), nights.end(), map, [](const auto& n, int m) { return n.first < m; });
    return it != nights.end() && it->first == map ? it->second : Night{};
}
uint32_t LoopTables::PlaceOf(int site, int variation) const {
    const auto key = std::pair(site, variation);
    const auto it = std::lower_bound(places.begin(), places.end(), key, [](const auto& p, const auto& k) { return p.first < k; });
    return it != places.end() && it->first == key ? it->second : 1u;
}

// A rare boss that cannot come (2D in co-op, or its game is switched off) gives way to a rare one of the same night, an ordinary one
// to an ordinary one. Every row has its own dice. A boss whose opening wave is switched off gives way, too, as long as another fits.
// With everything switched off the base game's bosses stand in.
void LoopTables::Replace(uint64_t seed, int loop, bool coop, uint32_t off, std::vector<std::array<int, 2>>& bosses) const {
    const auto level = [&](int map) {  // 0 = welcome, 1 = only its wave is off, 2 = out
        if (coop && Has(flat, map)) return 3;
        if (!off) return 0;
        const auto n = NightOf(map);
        return n.boss & off ? (n.boss == 1 && !(n.wave & off) ? 2 : 3) : n.wave & off ? 1 : 0;
    };
    for (size_t night = 0; night < 2; ++night) {
        std::set<int> pools[3][2];  // ordered: the same on every PC
        for (const auto& l : layouts)
            if (const int k = level(l.boss[night]); k < 3) pools[k][Has(rare[night], l.boss[night])].insert(l.boss[night]);
        for (size_t i = 0; i < layouts.size(); ++i) {
            const int own = level(bosses[i][night]);
            if (!own) continue;
            const bool wasRare = Has(rare[night], bosses[i][night]);
            std::vector<int> picks;
            for (int k = 0; k < own && picks.empty(); ++k)
                for (const bool kind : {wasRare, !wasRare}) {
                    for (const int boss : pools[k][kind]) if (Fits(bosses, i, night, boss)) picks.push_back(boss);
                    if (!picks.empty()) break;
                }
            if (picks.empty()) continue;  // needs a night with no 3D boss at all: loop_tables.py stops there
            auto rng = Stream(seed, loop, (uint64_t(2 + night) << 32) | uint32_t(layouts[i].row));
            bosses[i][night] = picks[rng.Below(picks.size())];
        }
    }
}

void LoopTables::ReplacePlaces(uint64_t seed, int loop, uint32_t off, std::vector<std::vector<int>>& now) const {
    if (!off) return;
    for (size_t s = 0; s < sites.size(); ++s) {
        const auto& site = sites[s];
        std::set<int> all(site.ours.begin(), site.ours.end());
        std::set<std::pair<int, int>> taken;
        for (size_t i = 0; i < site.lots.size(); ++i) {
            all.insert(site.lots[i].variation);
            if (Has(site.ours, now[s][i])) taken.emplace(site.lots[i].pattern, now[s][i]);
        }
        auto rng = Stream(seed, loop, (uint64_t(5) << 32) | uint32_t(site.id));
        for (size_t i = 0; i < site.lots.size(); ++i) {
            if (!(PlaceOf(site.id, now[s][i]) & off)) continue;
            std::vector<int> picks;
            for (const int v : all)
                if (!(PlaceOf(site.id, v) & off) && !(Has(site.ours, v) && taken.contains({site.lots[i].pattern, v}))) picks.push_back(v);
            if (picks.empty() && Has(site.ours, now[s][i]))  // nothing left that is switched on: as the game itself has it
                for (const int v : all) if (!Has(site.ours, v)) picks.push_back(v);
            if (picks.empty()) continue;
            taken.erase({site.lots[i].pattern, now[s][i]});
            now[s][i] = picks[rng.Below(picks.size())];
            if (Has(site.ours, now[s][i])) taken.emplace(site.lots[i].pattern, now[s][i]);
        }
    }
}

std::vector<Write> LoopTables::GaolsAsBuilt() const {
    std::vector<Write> out;
    for (const auto& g : gaols) out.push_back({"LotResultSmallBaseAndSpot", g.row, "variationId", g.variation});
    return out;
}

std::vector<Write> LoopTables::For(uint64_t seed, int loop, bool coop, uint64_t off) const {
    const auto enemies = uint32_t(off), arms = uint32_t(off >> 32) & ~1u;
    std::vector<Write> out;
    auto bosses = Bosses(seed, loop);
    if (coop || enemies) Replace(seed, loop, coop, enemies, bosses);
    for (size_t i = 0; i < layouts.size(); ++i)
        for (size_t night = 0; night < 2; ++night)
            out.push_back({"LotResultPlayAreaParam", layouts[i].row, night ? "bossId2" : "bossId1", bosses[i][night]});
    auto variations = Variations(seed, loop);
    ReplacePlaces(seed, loop, enemies, variations);
    for (size_t s = 0; s < sites.size(); ++s)
        for (size_t i = 0; i < sites[s].lots.size(); ++i)
            out.push_back({"LotResultSmallBaseAndSpot", sites[s].lots[i].row, "variationId", variations[s][i]});
    const uint32_t strikes = 1u << (std::find(weaponGroups.begin(), weaponGroups.end(), "strikes") - weaponGroups.begin());
    for (const auto& w : weights)
        if (w.kind == 2 && arms & strikes) out.push_back({w.table, w.row, w.field, 0});
        else out.push_back({w.table, w.row, w.field, std::clamp<int64_t>(std::llround(double(w.own) * At(factor[size_t(w.kind)], loop)), w.own, 30000)});
    for (const auto& s : swaps) {
        out.push_back(s.write);
        if (loop < s.from || arms & strikes) out.back().value = s.own;
    }
    if (arms) for (const auto& f : stand) if (arms >> f.group & 1) out.push_back(f.alt);
    if (!coop && !enemies) return out;
    std::set<std::array<int, 3>> taken;  // (site, pattern, variation): the place can stand twice in a layout, its fights only once
    for (const auto& g : gaols) {
        if (!coop && !(PlaceOf(g.site, g.variation) & enemies)) continue;
        std::vector<int> picks;
        for (const int v : g.options) if (!taken.contains({g.site, g.pattern, v})) picks.push_back(v);
        if (picks.empty()) picks = g.options;
        auto rng = Stream(seed, loop, (uint64_t(4) << 32) | uint32_t(g.row));
        const int pick = picks[rng.Below(picks.size())];
        taken.insert({g.site, g.pattern, pick});
        out.push_back({"LotResultSmallBaseAndSpot", g.row, "variationId", pick});
    }
    return out;
}

}  // namespace nbl::poopreign::loop
