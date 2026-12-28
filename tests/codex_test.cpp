// Codex switches and notes (CTest "codex"): CodexTests <loop_tables.json>
#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>
#include <set>
#include <nlohmann/json.hpp>
#include "poopreign/codex.hpp"
#include "poopreign/loop_tables.hpp"

using namespace nbl::poopreign;
namespace {
int failures = 0;
void Check(bool ok, const std::string& what) { if (!ok && ++failures < 30) std::printf("FAIL %s\n", what.c_str()); }
bool Has(const std::vector<int>& v, int x) { return std::find(v.begin(), v.end(), x) != v.end(); }
}
int main(int argc, char** argv) {
    if (argc < 2) return 2;
    std::ifstream in(argv[1]);
    const auto t = loop::LoopTables::FromJson(nlohmann::json::parse(in));
    Check(std::equal(t.enemyGroups.begin(), t.enemyGroups.end(), codex::kEnemies.begin(), codex::kEnemies.end()), "enemy games in the same order");
    Check(std::equal(t.weaponGroups.begin(), t.weaponGroups.end(), codex::kWeapons.begin(), codex::kWeapons.end()), "weapon sets in the same order");
    Check(!t.nights.empty() && !t.places.empty() && !t.stand.empty(), "codex data is there");
    Check(codex::Group("ror2.titan") == 10 && codex::Group("er.morgott") == 2 && codex::Group("granny.granny") == 17 && codex::Group("nr.c4900") == 0 && codex::Group("x.y") == -1, "registry ids");
    std::map<int, std::map<int, int>> patternOf;
    std::map<int, std::pair<int, int>> lot;       // row -> (site, pattern)
    for (const auto& s : t.sites) for (const auto& l : s.lots) lot[l.row] = {s.id, l.pattern};
    for (const auto& g : t.gaols) lot[g.row] = {g.site, g.pattern};
    const uint32_t every = (1u << codex::kEnemies.size()) - 1;
    std::vector<uint64_t> masks{0, every, every & ~1u, 1};
    for (size_t i = 1; i < codex::kEnemies.size(); ++i) masks.push_back(codex::Mask(false, int(i))), masks.push_back(every & ~1u & ~uint32_t(codex::Mask(false, int(i))));
    int waves = 0, nightsSeen = 0;
    for (const uint64_t off : masks)
        for (int s = 1; s <= 12; ++s)
            for (const bool coop : {false, true}) {
                const int loop = 1 + s % 5;
                const uint64_t seed = 0x51ED27u * uint64_t(s);
                const auto now = t.For(seed, loop, coop, off), again = t.For(seed, loop, coop, off), plain = t.For(seed, loop, coop);
                bool same = now.size() == again.size();
                for (size_t i = 0; same && i < now.size(); ++i) same = now[i].value == again[i].value;
                Check(same, "same run, same tables");
                Check(now.size() >= plain.size(), "no field is forgotten");
                std::map<std::pair<int, int>, std::set<int>> once;
                for (size_t i = 0; i < now.size(); ++i) {
                    const auto& w = now[i];
                    if (w.table == "LotResultPlayAreaParam") {
                        const auto n = t.NightOf(int(w.value));
                        const auto tag = " " + std::to_string(w.value) + " off " + std::to_string(off);
                        Check(!coop || !Has(t.flat, int(w.value)), "co-op: a 2D boss" + tag);
                        const bool all = off == every;
                        Check(all ? n.boss == 1 : !(n.boss & off), "a switched off night boss" + tag);
                        waves += (n.wave & off) != 0, ++nightsSeen;
                    } else if (w.table == "LotResultSmallBaseAndSpot") {
                        const auto [site, pattern] = lot.at(w.row);
                        const auto mask = t.PlaceOf(site, int(w.value));
                        const auto it = std::find_if(t.sites.begin(), t.sites.end(), [&](const auto& x) { return x.id == site; });
                        const bool ours = it != t.sites.end() && Has(it->ours, int(w.value));
                        if (off & ~3ull) if (ours) Check(!(mask & off), "a switched off camp " + std::to_string(site) + "/" + std::to_string(w.value));
                        if (ours) Check(once[{site, pattern}].insert(int(w.value)).second, "one of our camps twice in a layout");
                    }
                }
                for (size_t i = 0; i < now.size() && off == 0; ++i) Check(now[i].value == plain[i].value, "nothing off: nothing changes");
            }
    std::printf("night bosses checked %d, of these with a switched off opening wave %d\n", nightsSeen, waves);
    // weapons
    for (int b = 1; b < int(codex::kWeapons.size()); ++b) {
        const auto off = codex::Mask(true, b);
        const auto now = t.For(5, 6, false, off), plain = t.For(5, 6);
        int fields = 0, strikes = 0;
        for (const auto& f : t.stand) fields += f.group == b;
        Check(now.size() == plain.size() + size_t(fields), "stand-in rows are written");
        for (size_t i = 0; i < plain.size(); ++i) strikes += now[i].value != plain[i].value;
        Check((strikes > 0) == (std::string(codex::kWeapons[size_t(b)]) == "strikes"), "only strikes touch the lots");
        std::printf("%s: %d stand-in fields, %d other fields\n", codex::kWeapons[size_t(b)], fields, strikes);
    }
    Check(t.For(5, 6, false, codex::Mask(true, 0)).size() == t.For(5, 6).size(), "base weapons cannot be switched off");
    // notes
    const auto file = std::filesystem::temp_directory_path() / "nbl_codex_test/codex.json";
    std::filesystem::remove_all(file.parent_path());
    codex::Store a;
    Check(!a.Load(file), "no file yet");
    a.off = codex::Mask(false, 10) | codex::Mask(true, 3);
    a.Put({"enemy:ror2.titan", "Stone Titan", "too \"strong\"\nin loop 1", 2});
    a.Put({"game:hd2", "Helldivers 2", "", 1});
    a.Put({"enemy:ror2.titan", "Stone Titan", "fine now", 3});
    Check(a.notes.size() == 2 && a.Save(file), "save");
    codex::Store b;
    Check(b.Load(file) && b.off == a.off && b.notes.size() == 2 && b.Find("enemy:ror2.titan")->text == "fine now", "load");
    const auto report = b.Report("1");
    Check(report.find("Stone Titan [enemy:ror2.titan], loop 3: fine now") != std::string::npos && report.find("Switched off: ror2, mhw weapons") != std::string::npos, "report");
    b.Remove("game:hd2");
    Check(b.notes.size() == 1, "remove");
    std::ofstream(file) << "{broken";
    Check(!b.Load(file) && b.notes.size() == 1, "a broken file changes nothing");
    std::printf(failures ? "%d FAILURES\n" : "ok\n", failures);
    return failures != 0;
}
