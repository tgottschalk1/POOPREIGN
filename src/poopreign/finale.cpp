#include "poopreign/finale.hpp"

#include <algorithm>
#include <fstream>
#include "poopreign/selector.hpp"

namespace nbl::poopreign::finale {
std::vector<Entry> Load(const std::filesystem::path& file, std::string* error) {
    std::vector<Entry> out;
    std::ifstream in(file, std::ios::binary);
    if (!in) { if (error) *error = "no finales.json"; return out; }
    try {
        const auto root = nlohmann::json::parse(in);  // a temporary would dangle in the loop
        for (const auto& e : root.at("entries")) {
            Entry x{e.at("id"), e.at("name"), e.value("tagline", std::string()), std::max(2, e.at("min_loop").get<int>()), e.value("weight", 1.), e.at("graph")};
            if (x.weight > 0) out.push_back(std::move(x));
        }
    } catch (const std::exception& e) {
        if (error) *error = e.what();
        out.clear();
    }
    return out;
}

double Chance(int loop) { return loop < 2 ? 0 : loop == 2 ? .2 : loop == 3 ? .6 : loop == 4 ? .8 : .9; }

int Pick(const std::vector<Entry>& all, uint64_t seed, int loop) {
    Rng rng(seed, loop, "endless.finale");
    if (rng.Uniform() >= Chance(loop)) return -1;
    double total = 0;
    for (const auto& e : all) if (e.minLoop <= loop) total += e.weight;
    double at = rng.Uniform() * total;
    int last = -1;
    for (size_t i = 0; i < all.size(); ++i) {
        if (all[i].minLoop > loop) continue;
        last = int(i);
        if ((at -= all[i].weight) < 0) break;
    }
    return last;
}

bool NightlordRow(int npc) {
    const int model = npc / 100000;
    return model == 490 || (model >= 750 && model <= 762);
}
}  // namespace nbl::poopreign::finale
