// Rare things per loop (CTest "loop_tables"): LoopTablesTests <loop_tables.json> [counts.json]
// Checks every rule on the real data for many runs; with a second argument it also writes how often each boss / variation was drawn.
#include <algorithm>
#include <array>
#include <cstdio>
#include <fstream>
#include <map>
#include <set>
#include <string>
#include <nlohmann/json.hpp>
#include "poopreign/loop_tables.hpp"

using namespace nbl::poopreign::loop;
namespace {
int failures = 0;
void Check(bool ok, const std::string& what) { if (!ok && ++failures < 40) std::printf("FAIL %s\n", what.c_str()); }
template <class V> bool Has(const V& v, int x) { return std::find(v.begin(), v.end(), x) != v.end(); }
}

int main(int argc, char** argv) {
    if (argc < 2) return std::printf("LoopTablesTests <loop_tables.json> [counts.json]\n"), 2;
    std::ifstream in(argv[1]);
    if (!in) return std::printf("no %s\n", argv[1]), 2;
    const auto t = LoopTables::FromJson(nlohmann::json::parse(in));
    constexpr int kLoops = 8, kSeeds = 400;
    std::map<int, int64_t> total;
    nlohmann::json counts = nlohmann::json::array();
    std::set<int> pool[2];
    for (const auto& l : t.layouts) pool[0].insert(l.boss[0]), pool[1].insert(l.boss[1]);
    double before = -1, beforeSites = -1;
    for (int loop = 1; loop <= kLoops; ++loop) {
        std::map<int, int64_t> drawn[2];
        std::map<int, std::map<int, int64_t>> sites;
        int64_t rare = 0, all = 0, rareSites = 0, allSites = 0;
        for (int s = 0; s < kSeeds; ++s) {
            const uint64_t seed = 0x1234567u * uint64_t(s + 1);
            const auto bosses = t.Bosses(seed, loop);
            for (size_t i = 0; i < bosses.size(); ++i) {
                const auto& l = t.layouts[i];
                const auto [a, b] = bosses[i];
                Check(pool[0].contains(a) && pool[1].contains(b), "a boss changed its night");
                Check(a != b && a != l.extra[0] && a != l.extra[1] && b != l.extra[0] && b != l.extra[1], "a boss twice in a layout");
                for (const auto& [x, y] : t.apart)
                    Check(!((x == a || x == l.extra[0]) && (y == b || y == l.extra[1])) || (x == l.extra[0] && y == l.extra[1]), "the same boss on both nights");
                ++drawn[0][a], ++drawn[1][b], all += 2;
                rare += Has(t.rare[0], a) + Has(t.rare[1], b);
            }
            const auto variations = t.Variations(seed, loop);
            for (size_t k = 0; k < t.sites.size(); ++k) {
                std::set<std::pair<int, int>> once;
                std::set<int> known;
                for (const auto& l : t.sites[k].lots) known.insert(l.variation);
                for (size_t i = 0; i < variations[k].size(); ++i) {
                    const int v = variations[k][i];
                    Check(known.contains(v), "unknown variation");
                    if (Has(t.sites[k].ours, v)) Check(once.emplace(t.sites[k].lots[i].pattern, v).second, "a variation of ours twice in a layout");
                    ++sites[t.sites[k].id][v], ++allSites, rareSites += Has(t.sites[k].rare, v);
                }
            }
        }
        for (int n = 0; n < 2; ++n) Check(drawn[n].size() == pool[n].size(), "a night boss cannot appear in loop " + std::to_string(loop));
        for (const auto& s : t.sites) for (const auto& l : s.lots) Check(sites[s.id].contains(l.variation), "a variation cannot appear in loop " + std::to_string(loop));
        const double part = double(rare) / double(all), partSites = double(rareSites) / double(allSites);
        Check(part >= before - .004 && partSites >= beforeSites - .004, "rare must not fall from loop to loop");
        before = part, beforeSites = partSites;
        std::printf("loop %d: rare night bosses %.1f%%, rare camp / field variations %.1f%%\n", loop, part * 100, partSites * 100);
        nlohmann::json n = nlohmann::json::array();
        for (const auto& d : drawn) { nlohmann::json o; for (const auto& [m, c] : d) o[std::to_string(m)] = double(c) / kSeeds / double(t.layouts.size()); n.push_back(o); }
        nlohmann::json v;
        for (const auto& [s, d] : sites) for (const auto& [k, c] : d) v[std::to_string(s)][std::to_string(k)] = double(c) / kSeeds;
        counts.push_back({{"nights", n}, {"sites", v}});
    }
    // writing: loop 1 leaves weights and shops alone, later loops only raise weights, and a new run takes everything back
    const auto first = t.For(7, 1), sixth = t.For(7, 6), again = t.For(7, 1);
    Check(first.size() == sixth.size() && first.size() == again.size(), "every loop writes the same fields");
    const size_t fixed = first.size() - t.weights.size() - t.swaps.size();
    for (size_t i = 0; i < first.size(); ++i) {
        Check(first[i].value == again[i].value && first[i].row == sixth[i].row && first[i].field == sixth[i].field, "same run, same tables");
        if (i >= fixed && i < fixed + t.weights.size()) {
            const auto& w = t.weights[i - fixed];
            Check(first[i].value == w.own && sixth[i].value >= w.own && sixth[i].value <= 30000, "weights rise and stay in range");
        } else if (i >= fixed) {
            const auto& s = t.swaps[i - fixed - t.weights.size()];
            Check(first[i].value == (s.from <= 1 ? s.write.value : s.own) && sixth[i].value == (s.from <= 6 ? s.write.value : s.own), "shop swap");
        }
    }
    // co-op: no 2D fight anywhere, everything else as in solo
    const auto same = [](const std::vector<Write>& a, const std::vector<Write>& b, size_t n) {
        for (size_t i = 0; i < n; ++i) if (a[i].table != b[i].table || a[i].row != b[i].row || a[i].field != b[i].field || a[i].value != b[i].value) return false;
        return true;
    };
    std::map<int, std::set<int>> gaolFlat;  // site -> its 2D variations
    for (const auto& g : t.gaols) gaolFlat[g.site].insert(g.variation);
    const auto built = t.GaolsAsBuilt();
    Check(!t.flat.empty() && !t.gaols.empty(), "the co-op data is missing");
    const LoopTables bare = [&] { auto b = t; b.flat.clear(), b.gaols.clear(); return b; }();
    int64_t replaced = 0, flatSolo = 0;
    std::set<int> met[2];
    for (int loop = 1; loop <= kLoops; ++loop)
        for (int s = 0; s < kSeeds; ++s) {
            const uint64_t seed = 0x9E3779B1u * uint64_t(s + 1);
            const auto solo = t.For(seed, loop), coop = t.For(seed, loop, true);
            const auto bosses = t.Bosses(seed, loop);
            Check(coop.size() == solo.size() + t.gaols.size() && built.size() == t.gaols.size(), "co-op adds one write per gaol");
            if (failures) break;
            if (s < 40) {
                const auto twice = t.For(seed, loop, true), without = bare.For(seed, loop), old = bare.For(seed, loop, true);
                Check(twice.size() == coop.size() && same(twice, coop, coop.size()), "co-op: same run, same tables");
                Check(without.size() == solo.size() && same(without, solo, solo.size()), "solo does not depend on the co-op data");
                Check(old.size() == solo.size() && same(old, solo, solo.size()), "data without co-op: no replacement");
            }
            const size_t nights = t.layouts.size() * 2;
            for (size_t i = 0; i < solo.size(); ++i) {
                const auto &a = solo[i], &b = coop[i];
                const bool was = i < nights && Has(t.flat, int(a.value));
                Check(a.table == b.table && a.row == b.row && a.field == b.field, "co-op writes the same fields");
                if (i < nights) Check(a.value == bosses[i / 2][i % 2], "solo is what Bosses says");
                if (!was) { Check(a.value == b.value, "co-op changes only 2D fights"); continue; }
                const int now = int(b.value), n = int(i % 2);
                ++flatSolo, replaced += now != a.value;
                met[n].insert(now);
                Check(pool[n].contains(now) && !Has(t.flat, now), "co-op: a 2D or foreign night boss");
                Check(Has(t.rare[n], int(a.value)) == Has(t.rare[n], now), "co-op: rare stays rare");
            }
            for (size_t i = 0; i < t.layouts.size(); ++i) {
                const auto& l = t.layouts[i];
                const int a = int(coop[2 * i].value), b = int(coop[2 * i + 1].value);
                Check(!Has(t.flat, a) && !Has(t.flat, b) && !Has(t.flat, l.extra[0]) && !Has(t.flat, l.extra[1]), "co-op: a 2D night boss");
                Check(a != b && a != l.extra[0] && a != l.extra[1] && b != l.extra[0] && b != l.extra[1], "co-op: a boss twice in a layout");
                for (const auto& [x, y] : t.apart)
                    Check(!((x == a || x == l.extra[0]) && (y == b || y == l.extra[1])) || (x == l.extra[0] && y == l.extra[1]), "co-op: the same boss on both nights");
            }
            std::set<std::array<int, 3>> once;
            for (size_t k = 0; k < t.gaols.size(); ++k) {
                const auto& g = t.gaols[k];
                const auto &w = coop[solo.size() + k], &own = built[k];
                Check(w.table == own.table && w.row == own.row && w.field == own.field && w.row == g.row && own.value == g.variation, "GaolsAsBuilt has the same fields");
                Check(Has(g.options, int(w.value)) && !gaolFlat[g.site].contains(int(w.value)), "co-op: a 2D evergaol");
                Check(once.insert({g.site, g.pattern, int(w.value)}).second, "co-op: an evergaol fight twice in a layout");
            }
        }
    std::printf("co-op: %lld of %lld 2D night bosses replaced by %zu / %zu different 3D ones, %zu evergaol lots\n", (long long)replaced, (long long)flatSolo, met[0].size(), met[1].size(), t.gaols.size());
    std::printf("%zu writes per loop; %s\n", first.size(), failures ? "FAILED" : "all rules hold");
    if (argc > 2) std::ofstream(argv[2]) << counts.dump() << "\n";
    return failures != 0;
}
