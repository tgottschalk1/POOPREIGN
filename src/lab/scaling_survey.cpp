#include "lab/scaling_survey.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <format>
#include <fstream>
#include <nlohmann/json.hpp>
#include "game/chars.hpp"
#include "game/memory.hpp"
#include "game/params.hpp"
#include "platform/log.hpp"
#include "poopreign/expedition_clock.hpp"
#include "poopreign/native_bridge.hpp"

namespace nbl::lab::scaling_survey {
namespace {
using Json = nlohmann::json;
std::filesystem::path output;
bool enabled = false, once = false;
float timer = 0;
std::string label;
uint64_t sequence = 0;
uintptr_t player = 0;
std::vector<game::Tracked> pending;
size_t cursor = 0;
std::ofstream stream;

int64_t Now() {
    return std::chrono::duration_cast<std::chrono::milliseconds>(
        std::chrono::system_clock::now().time_since_epoch()).count();
}

Json Context() {
    Json flags = Json::object();
    for (uint32_t id : {6000u,6001u,7500u,7502u,7504u,7505u,7507u,7509u,7510u,7512u}) {
        const auto value = poopreign::native::Flag(id);
        flags[std::to_string(id)] = value ? Json(*value) : Json(nullptr);
    }
    const auto clock = poopreign::clock::Snapshot();
    return {{"flags",flags}, {"clock",{{"available",clock.available}, {"hour",clock.hour},
        {"minute",clock.minute}, {"circle",clock.circle}}},
        {"native_package",poopreign::native::Installed()}, {"params_changed",game::params::Changed()}};
}

bool Write(const Json& value) {
    stream << value.dump() << '\n';
    if (stream) return true;
    platform::log::Warn("scaling survey: cannot write {}; recorder stopped",output.string());
    enabled = once = false;
    pending.clear();
    stream.close();
    return false;
}
}

void Init(const std::wstring& root) {
    output = std::filesystem::path(root)/"logs/scaling_survey.jsonl";
}

void Command(const std::string& action, const std::string& tag) {
    if (action == "stop") {
        enabled = once = false;
        pending.clear();
        stream.close();
        platform::log::Info("scaling survey: stopped");
        return;
    }
    if (action != "start" && action != "once") {
        platform::log::Info("scaling survey: use scalingsurvey once|start|stop [label]");
        return;
    }
    pending.clear();
    stream.close();
    stream.open(output,std::ios::app);
    if (!stream) {
        enabled = once = false;
        platform::log::Warn("scaling survey: cannot open {}",output.string());
        return;
    }
    label = tag;
    enabled = action == "start";
    once = action == "once";
    timer = 0;
    if (!Write({{"type","session"}, {"schema",1}, {"utc_ms",Now()}, {"label",label},
        {"party_size",nullptr}, {"note","PlayerIns census is not a verified party size; labels are operator notes."}})) return;
    stream.flush();
    platform::log::Info("scaling survey: {} '{}' -> {} (read-only)",action,label,output.string());
}

void Tick(float dt) {
    if (!enabled && !once) return;
    const uintptr_t current = game::MainPlayer();
    if (!current) {
        pending.clear();
        player = 0;
        return;
    }
    if (current != player) {
        player = current;
        pending.clear();
        timer = 0;
    }
    if (pending.empty()) {
        if ((timer -= dt) > 0) return;
        timer = 10;
        game::chars::Discover();
        const auto all = game::chars::All();
        int playerObjects = 0;
        for (const auto& c : all) {
            if (c.player) ++playerObjects;
            else if (c.npcParam > 0 && c.hp > 0 && c.maxHp > 0) pending.push_back(game::Track(c.chr));
        }
        cursor = 0;
        ++sequence;
        if (!Write({{"type","sweep"}, {"schema",1}, {"sequence",sequence}, {"utc_ms",Now()},
            {"label",label}, {"context",Context()}, {"player_objects",playerObjects},
            {"party_size",nullptr}, {"candidates",pending.size()}})) return;
        if (pending.empty()) {
            stream.flush();
            if (once) { once = false; stream.close(); }
            return;
        }
    }
    // Keep effect walks bounded per frame even with thousands of streamed native slots.
    for (int budget = 0; budget < 8 && cursor < pending.size(); ++budget) {
        const auto actor = pending[cursor++];
        if (!actor.valid()) continue;
        const auto hp = game::Hp(actor.chr);
        const auto pos = game::Position(actor.chr), pp = game::Position(player);
        if (!hp || (*hp)[0] <= 0) continue;
        const auto effects = game::ActiveSpEffects(actor.chr);
        Json sample = {{"type","actor"}, {"sequence",sequence}, {"utc_ms",Now()},
            {"npc",game::NpcParam(actor.chr)}, {"handle",std::format("{:#x}",actor.handle)},
            {"hp",(*hp)[0]}, {"max_hp",(*hp)[1]}, {"effects",effects ? Json(*effects) : Json(nullptr)},
            {"context",Context()}};
        if (pos) sample["pos"] = {pos->x,pos->y,pos->z};
        if (pp) sample["player_pos"] = {pp->x,pp->y,pp->z};
        if (pos && pp) sample["distance_m"] = std::hypot(pos->x-pp->x,pos->z-pp->z);
        if (const auto* binding = poopreign::native::Find(game::NpcParam(actor.chr)))
            sample["native_registry"] = binding->registry;
        if (!Write(sample)) return;
    }
    if (cursor == pending.size()) {
        pending.clear();
        stream.flush();
        platform::log::Info("scaling survey: sweep {} sampled {} actor slots",sequence,cursor);
        if (once) { once = false; stream.close(); }
    }
}
}
