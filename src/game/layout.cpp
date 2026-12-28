#include "game/layout.hpp"

#include <format>
#include <fstream>
#include <map>

#include <nlohmann/json.hpp>

namespace nbl::game {

namespace {
Layout g_layout;

std::map<std::string, int*> Fields(Layout& l) {
    return {{"wcm_player", &l.wcmPlayer},     {"wcm_creator", &l.wcmCreator},
            {"chr_handle", &l.chrHandle},     {"chr_npc_param", &l.chrNpcParam},
            {"player_locked_on", &l.playerLockedOn}, {"chr_lock_point", &l.chrLockPoint},
            {"chr_modules", &l.chrModules},   {"chr_debug_flags", &l.chrDebugFlags},
            {"chr_debug_flags_verified", &l.chrDebugFlagsVerified},
            {"mod_data", &l.modData},         {"mod_physics", &l.modPhysics},
            {"mod_time_act", &l.modTimeAct},  {"mod_event", &l.modEvent},
            {"mod_behavior", &l.modBehavior}, {"behavior_anim_speed", &l.behaviorAnimSpeed},
            {"event_request_anim", &l.eventRequestAnim}, {"event_idle_anim", &l.eventIdleAnim},
            {"time_act_queue", &l.timeActQueue}, {"time_act_entry_size", &l.timeActEntrySize},
            {"time_act_write_idx", &l.timeActWriteIdx},
            {"data_hp", &l.dataHp},           {"data_max_hp", &l.dataMaxHp},
            {"phys_position", &l.physPosition}, {"phys_orientation", &l.physOrientation}, {"creator_spawn", &l.creatorSpawn},
            {"creator_init", &l.creatorInit}, {"creator_last_created", &l.creatorLastCreated},
            {"init_pos", &l.initPos},         {"init_npc_param", &l.initNpcParam},
            {"init_think_param", &l.initThinkParam}, {"init_event_entity", &l.initEventEntity},
            {"init_talk_id", &l.initTalkId},  {"init_name", &l.initName},
            {"init_chara_init", &l.initCharaInit}};
}
}  // namespace

Layout& L() { return g_layout; }

std::string Layout::summary() const {
    std::string s;
    for (const auto& [k, v] : Fields(const_cast<Layout&>(*this))) s += std::format("{}={} ", k, *v < 0 ? std::string("?") : std::format("0x{:X}", *v));
    return s;
}

bool LoadLayoutOverrides(const std::wstring& path, std::string* report) {
    std::ifstream in(path);
    if (!in) return false;
    try {
        const auto j = nlohmann::json::parse(in, nullptr, true, true);
        auto fields = Fields(g_layout);
        for (const auto& [k, v] : j.items()) {
            if (k.starts_with("_")) continue;  // comments
            const auto it = fields.find(k);
            if (it == fields.end() || !v.is_string() && !v.is_number_integer()) continue;
            *it->second = v.is_string() ? std::stoi(v.get<std::string>(), nullptr, 0) : v.get<int>();
            if (report) *report += std::format("{}=0x{:X} ", k, *it->second);
        }
        return true;
    } catch (const std::exception& e) {
        if (report) *report = std::string("layout.json: ") + e.what();
        return false;
    }
}

}  // namespace nbl::game
