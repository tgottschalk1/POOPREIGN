#include "lab/scaling.hpp"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <set>
#include <nlohmann/json.hpp>
#include "game/chr.hpp"
#include "platform/log.hpp"

namespace nbl::lab::scaling {
namespace { std::set<int32_t> known; }

void Init(const std::wstring& root) {
    known.clear();
    std::ifstream input(std::filesystem::path(root)/"data/scaling_runtime.json");
    if (!input) return;  // legacy package has no central conversion effects
    try {
        const auto j = nlohmann::json::parse(input);
        if (j.at("schema").get<int>() != 1) throw std::runtime_error("unsupported scaling schema");
        for (const auto& id : j.at("effects")) known.insert(id.get<int32_t>());
        platform::log::Info("scaling: {} stat effects registered; projectile impacts inherit source scaling",known.size());
    } catch (const std::exception& e) {
        known.clear();
        platform::log::Warn("scaling: runtime metadata unavailable: {}",e.what());
    }
}

std::optional<std::vector<int32_t>> Capture(uintptr_t actor) {
    if (known.empty()) return std::vector<int32_t>{};
    const auto active = game::ActiveSpEffects(actor);
    if (!active) return std::nullopt;
    std::vector<int32_t> out;
    for (int32_t id : *active) if (known.contains(id)) out.push_back(id);
    std::sort(out.begin(),out.end());
    out.erase(std::unique(out.begin(),out.end()),out.end());
    return out;
}

bool Apply(uintptr_t actor, const std::vector<int32_t>& desired) {
    const auto current = Capture(actor);
    if (!current) return false;
    for (int32_t id : *current)
        if (std::find(desired.begin(),desired.end(),id) == desired.end() && !game::RemoveSpEffect(actor,id)) return false;
    for (int32_t id : desired)
        if (std::find(current->begin(),current->end(),id) == current->end() && !game::ApplySpEffect(actor,id)) return false;
    return true;
}
}
