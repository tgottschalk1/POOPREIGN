#pragma once
// Rare things become more frequent with every loop, pure part: which boss stands in which layout, which camp or field boss at which
// site, how often a roll is rare, which merchants sell strikes. Data: data/poopreign/loop_tables.json, written by
// tools/daybreak/loop_tables.py from the finished regulation. loop_run.cpp writes the result into the game's tables.
#include <array>
#include <cstdint>
#include <string>
#include <utility>
#include <vector>
#include <nlohmann/json_fwd.hpp>

namespace nbl::poopreign::loop {

struct Write { std::string table; int row; std::string field; int64_t value; };

struct LoopTables {
    struct Layout { int row; std::array<int, 2> boss, extra; };          // extra: Daybreak's additional boss of that night, 0 = none
    struct Lot { int row, pattern, variation; };
    struct Site { int id; std::vector<Lot> lots; std::vector<int> ours, rare; };  // ours: at most once per pattern
    struct Weight { std::string table; int row; std::string field; int64_t own; int kind; };
    struct Swap { int from; Write write; int64_t own; };
    std::vector<Layout> layouts;
    std::array<std::vector<int>, 2> rare;
    std::vector<std::pair<int, int>> apart;                              // (night 1, night 2) maps that hold the same boss
    std::vector<Site> sites;
    std::vector<Weight> weights;
    std::vector<Swap> swaps;
    // Co-op: 2D fights do not run with two players. flat: night maps with a 2D fight. gaols: evergaol lots that hold one as built;
    // the loop never writes them otherwise. options: 3D variations of that place the layout does not have yet.
    struct Gaol { int row, pattern, site, variation; std::vector<int> options; };
    // Codex menu: which game everything comes from, bit masks over enemyGroups / weaponGroups (bit 0 = base game, never empty)
    struct Night { uint32_t boss = 1, wave = 0; };
    struct Field { int group; Write alt; int64_t own; };
    std::vector<std::string> enemyGroups, weaponGroups;
    std::vector<std::pair<int, Night>> nights;                           // sorted by map
    std::vector<std::pair<std::pair<int, int>, uint32_t>> places;        // sorted by (site, variation)
    std::vector<Field> stand;                                            // our weapon and strike rows as something ordinary
    std::vector<int> flat;
    std::vector<Gaol> gaols;
    std::vector<double> nightUpgrade, siteUpgrade;                       // per loop, the last value holds
    std::array<std::vector<double>, 3> factor;                           // rare, legendary, strike

    static LoopTables FromJson(const nlohmann::json& j);
    std::vector<std::array<int, 2>> Bosses(uint64_t seed, int loop) const;       // parallel to layouts
    std::vector<std::vector<int>> Variations(uint64_t seed, int loop) const;     // parallel to sites and their lots
    // Every field with its value in this loop, changed or not: writing all of them also takes an earlier loop back.
    // coop: the same list with 3D fights in place of every 2D one, then one more write per gaol. The solo list is that much shorter:
    // GaolsAsBuilt() has the same fields in the same order and takes a co-op run back.
    // off: switched off games, low half enemies, high half weapons. More fields can follow at the end of the list then.
    std::vector<Write> For(uint64_t seed, int loop, bool coop = false, uint64_t off = 0) const;
    Night NightOf(int map) const;
    uint32_t PlaceOf(int site, int variation) const;
    std::vector<Write> GaolsAsBuilt() const;

private:
    void Replace(uint64_t seed, int loop, bool coop, uint32_t off, std::vector<std::array<int, 2>>& bosses) const;
    void ReplacePlaces(uint64_t seed, int loop, uint32_t off, std::vector<std::vector<int>>& now) const;
    bool Fits(const std::vector<std::array<int, 2>>& now, size_t layout, size_t night, int boss) const;
};

}  // namespace nbl::poopreign::loop
