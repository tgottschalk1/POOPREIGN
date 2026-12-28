#include "lab/registry.hpp"
#include "lab/boss_ai.hpp"
#include "lab/ror2_ai.hpp"
#include "lab/mc_ai.hpp"
#include "lab/vh_ai.hpp"
#include "lab/hd2_ai.hpp"
#include "lab/tung_ai.hpp"
#include "lab/granny_ai.hpp"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>

#include <nlohmann/json.hpp>

namespace nbl::lab {

namespace fs = std::filesystem;

std::vector<BossDef> LoadBosses(const std::wstring& bossesDir, std::vector<std::string>* errors) {
    std::vector<BossDef> out;
    std::error_code ec;
    std::vector<std::pair<nlohmann::json, fs::path>> definitions;
    const fs::path root = fs::path(bossesDir).parent_path();
    const fs::path catalog = root / "data" / "enemies.json";
    if (std::ifstream input(catalog); input) {
        try {
            const auto entries = nlohmann::json::parse(input).at("entries");
            for (const auto& entry : entries) {
                try {
                    auto j = entry;
                    fs::path folder = root;
                    if (entry.contains("definition")) {
                        const auto path = root / entry.at("definition").get<std::string>();
                        std::ifstream definition(path);
                        j = nlohmann::json::parse(definition, nullptr, true, true);
                        j.update(entry);
                        folder = path.parent_path();
                    }
                    definitions.emplace_back(std::move(j), folder);
                } catch (const std::exception& e) {
                    if (errors) errors->push_back(entry.value("id", "?") + ": " + e.what());
                }
            }
        } catch (const std::exception& e) {
            if (errors) errors->push_back(catalog.string() + ": " + e.what());
        }
    } else {
        for (auto it = fs::recursive_directory_iterator(bossesDir, ec); !ec && it != fs::recursive_directory_iterator(); it.increment(ec)) {
            if (!it->is_regular_file() || it->path().filename() != "boss.json") continue;
            try {
                std::ifstream in(it->path());
                definitions.emplace_back(nlohmann::json::parse(in, nullptr, true, true), it->path().parent_path());
            } catch (const std::exception& e) {
                if (errors) errors->push_back(it->path().string() + ": " + e.what());
            }
        }
    }
    // Generated from actual hostile native placements, alongside the authored import catalog.
    if (std::ifstream input(root / "data/poopreign/native_roster.json"); input) {
        try {
            const auto native = nlohmann::json::parse(input);
            for (const auto& entry : native.at("entries"))
                definitions.emplace_back(entry, root / "data/poopreign");
        } catch (const std::exception& e) {
            if (errors) errors->push_back(std::string("native roster: ") + e.what());
        }
    }
    std::vector<std::string> ids;
    for (const auto& [j, folder] : definitions) {
        try {
            BossDef b;
            b.id = j.at("id").get<std::string>();
            if (std::find(ids.begin(), ids.end(), b.id) != ids.end()) throw std::runtime_error("duplicate registry id " + b.id);
            ids.push_back(b.id);
            b.kind = j.value("kind", std::string("unknown"));
            b.origin = j.value("origin", std::string("unknown"));
            b.encounterRole = j.value("encounter_role",std::string("combat"));
            b.equivalentTo = j.value("equivalent_to", std::string());
            b.spawnable = j.value("spawnable", j.value("status", std::string()) == "playable");
            b.tungReplaceOnHit = j.value("tung_replace_on_hit",true);
            b.displayName = j.value("display_name", b.id);
            b.sourceGame = j.value("source_game", std::string("?"));
            b.labHidden = j.value("lab_hidden", false);
            b.status = j.value("status", std::string("planned"));
            b.notes = j.value("notes", std::string());
            if (j.contains("universal_exclude_reason")) b.notes += " Encounter adapter: " + j.at("universal_exclude_reason").get<std::string>();
            b.model = j.value("model", std::string());
            if (b.model.empty() && j.contains("source_chr") && j["source_chr"].is_string())
                b.model = j["source_chr"].get<std::string>();
            if (j.contains("spawn")) {
                const auto& s = j["spawn"];
                b.model = s.value("model", std::string());
                b.npcParam = s.value("npc_param", 0);
                b.thinkParam = s.value("think_param", 0);
                b.charaInitParam = s.value("chara_init_param", -1);
            }
            b.healthBarName = j.value("health_bar_name", b.displayName);
            b.nativeAi = j.value("native_ai", false);
            b.nativeAssets = j.value("native_assets", false);
            if (j.contains("successor") && !j.value("single_source_phase",false)) {
                b.successorId = j["successor"].at("id").get<std::string>();
                b.successorDelay = j["successor"].value("delay_s", 1.0f);
                b.successorSkipDeath = j["successor"].value("skip_death", false);
                b.successorAtRatio = j["successor"].value("at_hp_ratio", 0.0f);
                b.successorCarryHp = j["successor"].value("carry_hp", false);
                b.successorAnimation = j["successor"].value("animation", -1);
                if (b.successorAtRatio < 0 || b.successorAtRatio >= 1) throw std::runtime_error("successor at_hp_ratio must be in [0, 1)");
                if (j["successor"].contains("downed")) {
                    const auto& d = j["successor"].at("downed");
                    BossDef::Downed downed;
                    downed.clip = d.at("clip").get<int32_t>();
                    downed.window = d.value("window_s", 9.2f);
                    downed.margin = d.value("margin", .05f);
                    downed.criticalEffect = d.value("critical_effect", -1);
                    downed.carryEffect = d.value("carry_effect", -1);
                    downed.carryHpRate = d.value("carry_hp_rate", 0.f);
                    if (downed.clip < 0 || !(downed.window > 0 && downed.window <= 30) || downed.margin < 0 || downed.margin >= .5f ||
                        downed.carryHpRate < 0 || downed.carryHpRate >= 1 || b.successorAtRatio > 0)
                        throw std::runtime_error("invalid successor downed (needs a death hand-off, clip, window_s in (0, 30])");
                    b.successorDowned = downed;
                }
            }
            if (j.contains("effect_helpers"))
                for (const auto& e : j.at("effect_helpers")) {
                    BossDef::EffectHelper h;
                    h.event = e.value("event", 0);
                    h.effect = e.at("effect").get<int32_t>();
                    h.id = e.at("id").get<std::string>();
                    h.count = e.value("count", 1);
                    h.clip = e.value("clip", -1);
                    const auto offset = e.value("offset_m", std::vector<float>{2.f, 0.f});  // [forward, right] of the boss
                    if (offset.size() != 2) throw std::runtime_error("effect_helpers offset_m must be [forward, right]");
                    h.forward = offset[0]; h.side = offset[1];
                    h.lifetime = e.value("lifetime_s", 0.f);
                    h.vanishEffect = e.value("vanish_effect", -1);
                    h.ownerClip = e.value("owner_clip", -1);
                    if (e.contains("returns"))
                        for (const auto& r : e.at("returns")) h.returns.emplace_back(r.at("effect").get<int32_t>(), r.value("clip", -1));
                    h.atPlayer = e.value("at_player", false);
                    h.referDamage = e.value("refer_damage", false);
                    if (h.effect <= 0 || h.id.empty() || h.count < 1 || h.count > 6 || h.lifetime < 0)
                        throw std::runtime_error("invalid effect_helpers entry");
                    b.effectHelpers.push_back(std::move(h));
                }
            b.intro = j.value("intro", std::vector<int>{});
            if (j.contains("source_events"))
                for (const auto& e : j.at("source_events")) {
                    SourceRule r;
                    r.event = e.at("event").get<int32_t>();
                    r.hpRatioLe = e.value("hp_ratio_le", 0.0f);
                    r.has = e.value("has", std::vector<int32_t>{});
                    r.any = e.value("any", std::vector<int32_t>{});
                    r.lacks = e.value("lacks", std::vector<int32_t>{});
                    r.restart = e.value("restart", false);
                    for (const auto& s : e.at("steps")) {
                        SourceRule::Step step;
                        if (s.contains("wait")) step = {'w', 0, s.at("wait").get<float>()};
                        else if (s.contains("add")) step = {'+', s.at("add").get<int32_t>(), 0};
                        else if (s.contains("remove")) step = {'-', s.at("remove").get<int32_t>(), 0};
                        else if (s.contains("animation")) step = {'a', s.at("animation").get<int32_t>(), 0};
                        else if (s.contains("move_to_player")) step = {'p', 0, s.at("move_to_player").get<float>()};
                        else throw std::runtime_error("source event step needs wait / add / remove / animation / move_to_player");
                        r.steps.push_back(step);
                    }
                    b.sourceEvents.push_back(std::move(r));
                }
            b.audioStates = j.value("audio_states", std::vector<int>{});
            if (j.contains("mirror_leader")) {
                b.mirrorDelay = j["mirror_leader"].value("delay_s", .6f);
                if (!std::isfinite(b.mirrorDelay) || b.mirrorDelay <= 0 || b.mirrorDelay > 5) throw std::runtime_error("mirror_leader delay_s must be in (0, 5]");
            }
            b.invulnerable = j.value("invulnerable", false);
            if (j.contains("attack_leader")) {
                const auto& l = j.at("attack_leader");
                BossDef::AttackLeader leader; leader.id = l.at("id").get<std::string>();
                for (const auto& e : l.at("cues")) {
                    BossDef::AttackLeader::Cue cue{e.at("clip").get<int>(), e.at("follow").get<int>(), e.at("at").get<float>()};
                    if (cue.clip < 0 || cue.follow < 0 || !std::isfinite(cue.at) || cue.at < 0) throw std::runtime_error("invalid source attack leader cue");
                    leader.cues.push_back(cue);
                }
                b.attackLeader = std::move(leader);
            }
            if (j.contains("linked_companion")) {
                const auto& l = j.at("linked_companion");
                BossDef::Linked linked{l.at("id").get<std::string>()};
                if (l.contains("revive")) {
                    const auto& r = l.at("revive");
                    linked.reviveClip = r.at("clip"); linked.partnerReviveClip = r.value("partner_clip", -1);
                    linked.reviveBelow = r.value("below_hp", .01f); linked.healAt = r.value("heal_at_s", 0.f); linked.heal = r.value("heal", 0.f);
                }
                if (l.contains("death")) { linked.deathClip = l.at("death").at("clip"); linked.deathAfter = l.at("death").value("after_s", 0.f); }
                if (linked.reviveBelow < 0 || linked.reviveBelow >= 1 || linked.heal < 0 || linked.heal > 1 || linked.deathAfter < 0)
                    throw std::runtime_error("invalid linked_companion");
                b.linked = std::move(linked);
            }
            if (j.contains("companions"))
                for (const auto& c : j.at("companions")) {
                    const auto offset = c.value("offset_m", std::vector<float>{3.f, 0.f});
                    if (offset.size() != 2) throw std::runtime_error("companion offset_m must be [x, z]");
                    const float after = c.value("join_after_s", 0.f), below = c.value("join_below_hp", 0.f);
                    if (after < 0 || below < 0 || below >= 1) throw std::runtime_error("companion join_after_s >= 0, join_below_hp in [0, 1)");
                    b.companions.push_back({c.at("id").get<std::string>(), offset[0], offset[1], after, below});
                }
            if (j.contains("arrival")) {
                const auto& r = j.at("arrival");
                b.arrival = BossDef::Arrival{r.value("clip", -1), r.value("behind_m", -1.f)};
            }
            if (j.contains("weak_rear")) {
                const auto& w = j.at("weak_rear");
                b.weakRear = BossDef::WeakRear{w.value("arc_deg", 120.f), w.value("other_rate", 1.f / 3)};
                if (b.weakRear->arcDeg <= 0 || b.weakRear->arcDeg > 360 || b.weakRear->otherRate < 0 || b.weakRear->otherRate > 1)
                    throw std::runtime_error("invalid weak_rear");
            }
            if (j.contains("dormant")) {
                const auto& d = j.at("dormant");
                b.dormant = BossDef::Dormant{d.at("clip").get<int>(), d.value("wake_clip", -1), d.value("hit_clip", d.value("wake_clip", -1)),
                                             d.value("wake_distance_m", 2.0f)};
            }
            if (j.contains("reinforcements")) {
                const auto& r = j.at("reinforcements");
                b.reinforcements = BossDef::Reinforcements{r.at("count").get<int>(), r.value("every_s", 40.f), r.value("radius_m", 6.f),
                                                           r.value("clip", -1)};
                if (b.reinforcements->count < 0 || b.reinforcements->every <= 0) throw std::runtime_error("invalid reinforcements");
            }
            if (j.contains("duo")) {
                const auto& d = j.at("duo");
                const auto offset = d.value("offset_m", std::vector<float>{4.f, 0.f});
                if (offset.size() != 2) throw std::runtime_error("duo offset_m must be [x, z]");
                b.duo = BossDef::Duo{d.at("partner").get<std::string>(), offset[0], offset[1], d.value("speffect", -1),
                                     d.value("clip", -1), d.value("label", std::string("duo"))};
            }
            if (j.contains("test_arena")) b.spawnDistanceM = j["test_arena"].value("spawn_distance_m", 12.0f);
            b.folder = folder.string();
            if (std::ifstream ain(folder / "animations.json"); ain) {
                const auto a = nlohmann::json::parse(ain, nullptr, true, true);
                for (const auto& e : a.at("animations")) {
                    b.animations.push_back({e.at("id").get<int32_t>(), e.value("name", std::string()), e.value("duration", 0.0f),
                                            e.value("loop", false), e.value("source", std::string()),
                                            e.value("request", e.at("id").get<int32_t>())});
                    if (e.contains("turn")) {  // clip-driven turning (MHW): see AnimDef::Turn
                        const auto& t = e.at("turn");
                        auto& anim = b.animations.back();
                        const std::string mode = t.at("mode");
                        if (mode != "fixed" && mode != "aim") throw std::runtime_error("invalid turn mode in animation " + std::to_string(anim.id));
                        anim.turn = mode == "fixed" ? AnimDef::Turn::Fixed : AnimDef::Turn::Aim;
                        const auto& y = t.at("yaw_curve");
                        anim.yawStep = y.at("step").get<float>();
                        anim.yawCurve = y.at("rad").get<std::vector<float>>();
                        anim.aimEnd = t.value("aim_end", 0.f);
                        anim.aimMax = t.value("max_deg", 180.f) * 3.14159265f / 180;
                        anim.turnCut = t.value("cut", 0.f);
                        if (!(anim.yawStep > 0) || anim.yawCurve.empty() || !std::isfinite(anim.aimEnd) || anim.aimEnd < 0 ||
                            !(anim.aimMax > 0) || !std::isfinite(anim.turnCut) || anim.turnCut < 0 ||
                            std::any_of(anim.yawCurve.begin(), anim.yawCurve.end(), [](float v) { return !std::isfinite(v); }))
                            throw std::runtime_error("invalid turn in animation " + std::to_string(anim.id));
                    }
                }
            }
            if (j.contains("controller")) {
                const auto& controller = j.at("controller");
                try {
                    const std::string type = controller.at("type");
                    if (type != "ds1-table" && type != "import-table" && type != "ror2" && type != "minecraft" && type != "valheim" && type != "hd2" && type != "tung" && type != "granny") throw std::runtime_error("unsupported controller type");
                    if (b.animations.empty()) { if (b.spawnable) throw std::runtime_error("controller animations have not been built"); }
                    else if (type == "ror2") b.ror2 = LoadRor2((folder / controller.at("config").get<std::string>()).string(), b.animations, b.id.rfind("ror2.", 0) == 0 ? b.id.substr(5) : std::string());
                    else if (type == "minecraft") b.minecraft = LoadMinecraft((folder / controller.at("config").get<std::string>()).string());
                    else if (type == "valheim") b.valheim = LoadValheim((folder / controller.at("config").get<std::string>()).string(), b.animations);
                    else if (type == "hd2") b.hd2 = LoadHd2((folder / controller.at("config").get<std::string>()).string(), b.animations);
                    else if (type == "tung") b.tung = LoadTung((folder / controller.at("config").get<std::string>()).string(), b.animations);
                    else if (type == "granny") b.granny = LoadGranny((folder / controller.at("config").get<std::string>()).string(), b.animations);
                    else b.ai = LoadAi((folder / controller.at("config").get<std::string>()).string(), b.animations);
                } catch (const std::exception& e) {
                    b.spawnable = false; b.status = "BLOCKED";
                    b.notes += std::string(" Controller: ") + e.what();
                    if (errors) errors->push_back(b.id + ": " + e.what());
                }
            }
            out.push_back(std::move(b));
        } catch (const std::exception& e) {
            if (errors) errors->push_back(folder.string() + ": " + e.what());
        }
    }
    std::sort(out.begin(), out.end(), [](const BossDef& a, const BossDef& b) {
        return a.sourceGame != b.sourceGame ? a.sourceGame < b.sourceGame : a.displayName < b.displayName;
    });
    return out;
}

}  // namespace nbl::lab
