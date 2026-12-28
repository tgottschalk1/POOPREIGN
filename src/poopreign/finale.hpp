#pragma once
// Pile-up Nightlord fights of the endless run (Daybreak addon; data/poopreign/finales.json, docs/FINALES.md).
// From loop 2 on the Nightlord can bring a crowd: it stands frozen and unhurt while the crowd fights, then it is
// released, weakened. Its own fight, death, victory and rewards stay entirely the game's. Whatever goes wrong with
// the crowd, the Nightlord is released at full strength and the run goes on.
// This part only decides (pure, tested offline); lab.cpp spawns the bodies and freezes the Nightlord.
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::finale {
struct Entry {
    std::string id, name, tagline;
    int minLoop = 2;
    double weight = 1;
    nlohmann::json graph;
};
std::vector<Entry> Load(const std::filesystem::path& file, std::string* error = nullptr);
// 0 in loop 1, then rising: 2 = 20 %, 3 = 60 %, 4 = 80 %, 5 and later = 90 %.
double Chance(int loop);
// Same run and loop give the same answer (a restarted game meets the same crowd). -1 = the Nightlord comes alone.
int Pick(const std::vector<Entry>& all, uint64_t seed, int loop);
// NpcParam rows of the game's Nightlords and their phases (c4900, c7500 to c7620).
bool NightlordRow(int npcParam);
}  // namespace nbl::poopreign::finale
