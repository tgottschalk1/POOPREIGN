#include "poopreign/codex.hpp"

#include <algorithm>
#include <format>
#include <fstream>
#include <map>
#include <utility>
#include <nlohmann/json.hpp>

namespace nbl::poopreign::codex {
namespace {
template <class A> int Index(const A& list, std::string_view what) {
    for (size_t i = 0; i < list.size(); ++i) if (what == list[i]) return int(i);
    return -1;
}
}  // namespace

int BitOf(bool weapons, std::string_view group) { return weapons ? Index(kWeapons, group) : Index(kEnemies, group); }
int Group(std::string_view id) {
    const auto p = id.substr(0, id.find('.'));
    if (p == "er") return BitOf(false, "eldenring");
    if (p == "nr" || p == "vanilla") return 0;
    if (p == "tung" || p == "granny") return BitOf(false, "memes");
    return BitOf(false, p);
}

bool Store::Load(const std::filesystem::path& file) {
    try {
        std::ifstream in(file, std::ios::binary);
        if (!in) return false;
        const auto j = nlohmann::json::parse(in);
        Store s;  // names, not bits: a later version may know other games
        for (const auto& g : j.value("enemies_off", std::vector<std::string>())) if (const int b = BitOf(false, g); b >= 0) s.off |= Mask(false, b);
        for (const auto& g : j.value("weapons_off", std::vector<std::string>())) if (const int b = BitOf(true, g); b > 0) s.off |= Mask(true, b);
        for (const auto& n : j.value("notes", nlohmann::json::array()))
            s.notes.push_back({n.at("key"), n.value("title", ""), n.value("text", ""), n.value("loop", 1), n.value("sent", false)});
        *this = std::move(s);
        return true;
    } catch (const std::exception&) { return false; }
}
bool Store::Save(const std::filesystem::path& file) const {
    nlohmann::json j{{"enemies_off", nlohmann::json::array()}, {"weapons_off", nlohmann::json::array()}, {"notes", nlohmann::json::array()}};
    for (size_t i = 0; i < kEnemies.size(); ++i) if (off & Mask(false, int(i))) j["enemies_off"].push_back(kEnemies[i]);
    for (size_t i = 0; i < kWeapons.size(); ++i) if (off & Mask(true, int(i))) j["weapons_off"].push_back(kWeapons[i]);
    for (const auto& n : notes) j["notes"].push_back({{"key", n.key}, {"title", n.title}, {"text", n.text}, {"loop", n.loop}, {"sent", n.sent}});
    std::error_code ec;
    std::filesystem::create_directories(file.parent_path(), ec);
    auto next = file;
    next += ".new";
    {
        std::ofstream out(next, std::ios::binary);
        out << j.dump(1, ' ', false, nlohmann::json::error_handler_t::replace);
        if (!out.flush()) return false;
    }
    std::filesystem::rename(next, file, ec);
    return !ec;
}
const Note* Store::Find(std::string_view key) const {
    const auto it = std::find_if(notes.begin(), notes.end(), [&](const Note& n) { return n.key == key; });
    return it == notes.end() ? nullptr : &*it;
}
void Store::Put(Note n) {
    n.sent = false;
    for (auto& old : notes) if (old.key == n.key) { old = std::move(n); return; }
    notes.push_back(std::move(n));
}
void Store::Remove(std::string_view key) { std::erase_if(notes, [&](const Note& n) { return n.key == key; }); }

std::string Store::Report(std::string_view version) const {
    std::string out = std::format("POOPREIGN feedback (version {})\n", version);
    const std::pair<const char*, const char*> parts[]{{"general", "General"}, {"game", "Whole games"}, {"enemy", "Enemies and bosses"}, {"weapons", "Weapon sets"}, {"weapon", "Weapons"}};
    for (const auto& [kind, head] : parts) {
        bool first = true;
        for (const auto& n : notes) {
            if (n.key.substr(0, n.key.find(':')) != kind) continue;
            if (std::exchange(first, false)) out += std::format("\n== {} ==\n", head);
            out += std::format("- {} [{}], loop {}: {}\n", n.title, n.key, n.loop, n.text.empty() ? "(flagged without a note)" : n.text);
        }
    }
    std::string names;
    for (size_t i = 0; i < kEnemies.size(); ++i) if (off & Mask(false, int(i))) names += std::string(names.empty() ? "" : ", ") + kEnemies[i];
    for (size_t i = 0; i < kWeapons.size(); ++i) if (off & Mask(true, int(i))) names += std::string(names.empty() ? "" : ", ") + kWeapons[i] + " weapons";
    return out + "\nSwitched off: " + (names.empty() ? "nothing" : names) + "\n";
}
}  // namespace nbl::poopreign::codex
