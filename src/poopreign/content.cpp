#include "poopreign/content.hpp"

#include <algorithm>
#include <format>
#include <fstream>

namespace nbl::poopreign {

std::vector<std::string> Registry::Restrict(const std::function<std::string(const Entry&)>& reason) {
    std::vector<std::string> out;
    for (auto& e : entries_) if (e.enabled && e.Spawnable()) {
        if (const auto why = reason(e); !why.empty()) {
            e.enabled = false;
            e.status = "INCOMPATIBLE_OR_MISSING";
            out.push_back(e.id + ": " + why);
        }
    }
    return out;
}

const char* PoolName(Pool p) {
    switch (p) {
        case Pool::Nightlord: return "nightlord";
        case Pool::CustomNightlord: return "custom_nightlord";
        case Pool::Night1: return "night1";
        case Pool::Night2: return "night2";
        case Pool::Poi: return "poi";
        case Pool::Roaming: return "roaming";
        case Pool::FieldBoss: return "field_boss";
    }
    return "?";
}

std::optional<Pool> ParsePool(const std::string& name) {
    for (const Pool p : kPools)
        if (name == PoolName(p)) return p;
    return std::nullopt;
}

bool Entry::InPool(Pool p) const { return std::find(pools.begin(), pools.end(), p) != pools.end(); }

bool Entry::AllowedAt(const std::string& locationType) const {
    return locations.empty() || std::find(locations.begin(), locations.end(), locationType) != locations.end();
}

int Entry::ActorCount() const {
    int n = 0;
    for (const auto& s : stages)
        for (const auto& a : s.actors) n += a.count;
    return n;
}

namespace {
std::vector<Actor> ParseActors(const nlohmann::json& list) {
    std::vector<Actor> out;
    for (const auto& a : list) {
        if (!a.contains("id")) continue;  // missing / unspecified / roster placeholders (their encounter is not IMPLEMENTED)
        Actor x;
        x.id = a.at("id").get<std::string>();
        x.count = std::max(1, a.value("count", 1));
        if (const auto o = a.value("offset", std::vector<float>{}); o.size() == 2) x.offset[0] = o[0], x.offset[1] = o[1];
        out.push_back(std::move(x));
    }
    return out;
}

// Apply the fields present in `j` onto `e` (a new entry, or an earlier definition being overridden).
void Apply(Entry& e, const nlohmann::json& j) {
    if (j.contains("name")) e.name = j["name"].get<std::string>();
    if (j.contains("source")) e.source = j["source"].get<std::string>();
    if (j.contains("pools")) {
        e.pools.clear();
        for (const auto& p : j["pools"]) {
            // Compiler combat-role annotations accompany actual destination
            // pools. They are not extra destinations for the DLL planner.
            if (p == "boss" || p == "enemy") continue;
            const auto pool = ParsePool(p.get<std::string>());
            if (!pool) throw std::runtime_error("unknown pool " + p.get<std::string>());
            e.pools.push_back(*pool);
        }
    }
    if (j.contains("difficulty") && j["difficulty"].is_number()) e.difficulty = j["difficulty"].get<float>(), e.ratedPlaceholder = false;
    if (j.value("rating", std::string()) == "placeholder") e.ratedPlaceholder = true;
    if (j.contains("weight")) e.weight = std::max(0.f, j["weight"].get<float>());
    if (j.contains("min_loop")) e.minLoop = std::max(1, j["min_loop"].get<int>());
    if (j.contains("max_loop")) e.maxLoop = j["max_loop"].is_null() ? 0 : j["max_loop"].get<int>();
    if (j.contains("locations")) e.locations = j["locations"].get<std::vector<std::string>>();
    if (j.contains("size")) e.size = j["size"].get<std::string>();
    if (j.contains("flags")) e.flags = j["flags"].get<std::vector<std::string>>();
    if (j.contains("enabled")) e.enabled = j["enabled"].get<bool>();
    if (j.contains("elite_capable")) e.eliteCapable = j["elite_capable"].get<bool>();
    if (j.contains("settings")) e.settings = j["settings"];
    if (j.contains("category")) e.category = j["category"].get<std::string>();
    if (j.contains("status")) e.status = j["status"].get<std::string>();
    if (j.contains("health_bar")) e.healthBar = j["health_bar"].get<std::string>();
    if (j.contains("meta")) e.meta = j["meta"].get<bool>();
    if (j.contains("requires_piece")) e.requiresPiece = j["requires_piece"].get<int>();
    if (j.contains("spawn")) {
        const auto& s = j["spawn"];
        e.spawnType = s.at("type").get<std::string>();
        e.menuRow = s.value("menu_row", -1);
        e.modifier = s.value("modifier", -1);
        e.smallBaseMap = s.value("small_base_map", -1);
        e.variation = s.value("variation", -1);
        e.stages.clear();
        if (s.contains("actors")) e.stages.push_back({ParseActors(s["actors"]), "start", 0});
        for (const auto& st : s.value("stages", nlohmann::json::array())) {
            Stage x;
            x.actors = ParseActors(st.at("actors"));
            x.trigger = st.value("trigger", std::string("previous_cleared"));
            x.delay = st.value("delay_s", 0.f);
            x.fraction = st.value("fraction", .5f);
            x.of = st.value("of", std::string());
            x.phase = st.value("phase", std::string("main"));
            x.repeat = std::max(1, st.value("repeat", 1));
            x.staggered = st.value("staggered", false);
            if (st.contains("intermission")) x.intermission = st["intermission"].value("pool", std::string("boss_encounter"));
            for (const auto& b : st.value("branches", nlohmann::json::array()))
                x.branches.push_back({b.at("parent").get<std::string>(), ParseActors(b.at("spawn"))});
            for (const auto& a : st.at("actors"))
                if (a.contains("roster")) x.roster = a["roster"].get<std::string>(), x.batch = std::max(1, a.value("batch", 5));
            e.stages.push_back(std::move(x));
        }
    }
}

std::string Validate(const Entry& e) {
    if (e.pools.empty()) return "no pools";
    if (e.InPool(Pool::CustomNightlord) &&
        (e.pools.size() != 1 || !e.id.starts_with("custom.nightlord.") || e.spawnType != "encounter"))
        return "custom Nightlord pool requires an isolated custom.nightlord.* encounter; vanilla/ordinary-boss fallback is forbidden";
    if (e.spawnType == "nightlord") return e.menuRow >= 0 ? "" : "nightlord without menu_row";
    if (e.spawnType == "night_boss") return e.modifier > 0 ? "" : "night_boss without modifier";
    if (e.spawnType == "vanilla_piece") return e.smallBaseMap > 0 ? "" : "vanilla_piece without small_base_map";
    if (e.spawnType == "vanilla_variation") return e.smallBaseMap > 0 && e.variation >= 0 ? "" : "vanilla_variation needs small_base_map + variation";
    if (e.spawnType == "registry") return e.ActorCount() > 0 ? "" : "registry encounter without actors";
    if (e.spawnType == "encounter") return e.stages.empty() ? "encounter without stages" : "";
    return "unknown spawn type '" + e.spawnType + "'";
}
}  // namespace

void Registry::LoadJson(const nlohmann::json& doc, const std::string& origin) {
    const auto& list = doc.contains("entries") ? doc["entries"] : doc;
    if (!list.is_array()) {
        errors_.push_back(origin + ": no entries array");
        return;
    }
    for (const auto& j : list) {
        const std::string id = j.value("id", std::string());
        if (id.empty()) {
            errors_.push_back(origin + ": entry without id");
            continue;
        }
        try {
            if (const auto it = index_.find(id); it != index_.end()) {  // override: change only the given fields
                Entry e = entries_[it->second];
                Apply(e, j);
                if (const auto why = Validate(e); !why.empty()) throw std::runtime_error(why);
                e.file += " + " + origin;
                entries_[it->second] = std::move(e);
                continue;
            }
            Entry e;
            e.id = id;
            e.name = id;
            e.file = origin;
            Apply(e, j);
            if (const auto why = Validate(e); !why.empty()) throw std::runtime_error(why);
            index_[id] = entries_.size();
            entries_.push_back(std::move(e));
        } catch (const std::exception& ex) {
            errors_.push_back(std::format("{}: {}: {}", origin, id, ex.what()));
        }
    }
}

void Registry::LoadFile(const std::filesystem::path& file) {
    std::ifstream in(file);
    if (!in) {
        errors_.push_back("cannot read " + file.string());
        return;
    }
    try {
        LoadJson(nlohmann::json::parse(in, nullptr, true, true), file.filename().string());
    } catch (const std::exception& ex) {
        errors_.push_back(file.filename().string() + ": " + ex.what());
    }
}

void Registry::LoadDir(const std::filesystem::path& dir) {
    std::vector<std::filesystem::path> files;
    std::error_code ec;
    for (const auto& f : std::filesystem::directory_iterator(dir, ec))
        if (f.path().extension() == ".json") files.push_back(f.path());
    if (ec) errors_.push_back("cannot list " + dir.string());
    std::sort(files.begin(), files.end(), [](const auto& a, const auto& b) {
        const bool ao = a.filename() == "overrides.json", bo = b.filename() == "overrides.json";
        return ao != bo ? bo : a.filename() < b.filename();
    });
    for (const auto& f : files) LoadFile(f);
}

const Entry* Registry::Find(const std::string& id) const {
    const auto it = index_.find(id);
    return it == index_.end() ? nullptr : &entries_[it->second];
}

std::vector<const Entry*> Registry::InPool(Pool p) const {
    std::vector<const Entry*> out;
    for (const auto& e : entries_)
        if (e.InPool(p)) out.push_back(&e);
    return out;
}

}  // namespace nbl::poopreign
