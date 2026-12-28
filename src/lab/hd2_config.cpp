// HELLDIVERS 2 controller config (hd2.json) - separate from the controller so the registry loads it without the
// runtime (effects, impact host, navmesh): see lab/hd2_ai.hpp.
#include "lab/hd2_ai.hpp"

#include <algorithm>
#include <cmath>
#include <fstream>
#include <stdexcept>

namespace nbl::lab {

float Hd2Config::Num(const char* section, const char* key, float fallback) const {
    const nlohmann::json* j = &game;
    if (section) {
        const auto s = game.find(section);
        if (s == game.end() || !s->is_object()) return fallback;
        j = &*s;
    }
    const auto it = j->find(key);
    return it != j->end() && it->is_number() ? it->get<float>() : fallback;
}

int Hd2Config::Clip(const std::string& name) const {
    const auto it = clips.find(name);
    return it == clips.end() ? -1 : it->second;
}

std::shared_ptr<const Hd2Config> LoadHd2(const std::string& path, const std::vector<AnimDef>& animations) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("missing " + path);
    const auto j = nlohmann::json::parse(input, nullptr, true, true);
    auto c = std::make_shared<Hd2Config>();
    c->unit = j.at("unit").get<std::string>();
    for (const auto& [k, v] : j.at("clips").items()) c->clips[k] = v.get<int>();
    c->game = j;
    if (!j.contains("ai") || !j["ai"].is_object() || !j.contains("weapon") || !j["weapon"].is_object())
        throw std::runtime_error("hd2.json: ai / weapon sections missing");
    const auto loco = j.value("loco", nlohmann::json::object());
    auto clip = [&](const char* key, const char* fallback) { return c->Clip(loco.value(key, std::string(fallback))); };
    c->idle = clip("idle", "Idle");
    c->combatIdle = clip("combat_idle", "CombatIdle");
    c->aim = clip("aim", "Aim");
    c->walk = clip("walk", "Walk");
    c->walkF = clip("walk_forward", "WalkF");
    c->walkB = clip("walk_back", "WalkB");
    c->walkL = clip("walk_left", "WalkL");
    c->walkR = clip("walk_right", "WalkR");
    c->run = clip("run", "Run");
    c->reload = clip("reload", "Reload");
    c->grenade = clip("grenade", "Grenade");
    c->death = clip("death", "Death");
    c->flare = clip("flare", "Aim");
    if (c->combatIdle < 0) c->combatIdle = c->idle;
    if (c->walkF < 0) c->walkF = c->walk;
    if (c->run < 0) c->run = c->walkF;
    if (c->idle < 0 || c->walkF < 0 || c->death < 0) throw std::runtime_error("hd2.json: idle / walk / death clips missing");
    {
        const auto weapon = j["weapon"];
        c->nativeFire = weapon.value("native", false);
        c->shotInterval = std::max(.02f, weapon.value("shot_interval", 60.f / std::max(1.f, weapon.value("rpm", 425.f))));
        const auto fires = weapon.value("fire_clips", nlohmann::json::object());
        for (const auto& [base, id] : fires.items())
            if (const int b = c->Clip(base); b >= 0 && id.is_number_integer()) c->fireOf[b] = id.get<int>();
        if (c->nativeFire && c->fireOf.empty()) throw std::runtime_error("hd2.json: native fire without fire clips");
        const auto fireBands = weapon.value("fire_bands", nlohmann::json::array());
        for (const auto& fb : fireBands) {
            Hd2Config::FireBand band;
            band.max = fb.value("max", 999.f);
            const auto bandClips = fb.value("clips", nlohmann::json::object());  // (kept alive: items() of a temporary dangles)
            for (const auto& [base, id] : bandClips.items())
                if (const int b = c->Clip(base); b >= 0 && id.is_number_integer()) band.fireOf[b] = id.get<int>();
            if (!band.fireOf.empty()) c->fireBands.push_back(std::move(band));
        }
        // muzzles are in model space (forward -Z, right -X): the right offset is -x
        const auto muzzles = weapon.value("muzzles", nlohmann::json::array());
        float sum = 0;
        int n = 0;
        for (const auto& m : muzzles)
            if (m.is_array() && m.size() >= 1 && m[0].is_number()) sum += -m[0].get<float>(), ++n;
        if (n) c->muzzleRight = sum / float(n);
    }
    {
        const auto grenade = j.value("grenade", nlohmann::json::object());
        if (grenade.value("native", false))
            for (const auto& b : grenade.value("bands", nlohmann::json::array()))
                if (b.contains("clip") && b["clip"].is_number_integer()) c->grenadeBands.emplace_back(b.value("max", 30.f), b["clip"].get<int>());
        const auto turns = j.value("turns", nlohmann::json::object());
        auto turn = [&](const char* name, Hd2Config::Turn& out) {
            const auto it = turns.find(name);
            if (it == turns.end() || !it->is_object()) return;
            out.clip = c->Clip(it->value("clip", std::string()));
            out.rate = it->value("rate", 0.f);
            out.length = it->value("length", 0.f);
            if (out.clip < 0 || std::fabs(out.rate) < 10 || out.length <= 0) out = {};
        };
        turn("TurnL", c->turnL);
        turn("TurnR", c->turnR);
        turn("TurnLFast", c->turnLFast);
        turn("TurnRFast", c->turnRFast);
        const auto src = j.value("source_ai", nlohmann::json::object()).value("combat", nlohmann::json::object());
        const auto rep = src.value("reposition", nlohmann::json::object());
        const auto steps = rep.value("distance", std::vector<float>{});
        if (steps.size() == 2 && steps[1] >= steps[0] && steps[0] >= 0) {
            c->stepMin = steps[0];
            c->stepMax = steps[1];
        }
        c->repositionRange = rep.value("max_range", 1e9f);
        c->strafeMin = src.value("strafe", nlohmann::json::object()).value("min", 0.f);
        const auto engageBand = src.value("engage", std::vector<float>{});
        if (engageBand.size() == 3 && engageBand[1] > engageBand[0] && !j.contains("carrier")) {
            c->game["ai"]["engage_min"] = engageBand[0];
            // The source lets tanks open fire at 200 m. A player on foot has to see who shoots.
            c->game["ai"]["engage_max"] = std::min(engageBand[1], 70.f);
        }
        const auto source = j.value("source_ai", nlohmann::json::object());
        c->suppressedAccuracy = std::clamp(src.value("suppressed_accuracy", .4f), .1f, 1.f);
        c->closeRange = src.value("close_range", 15.f);
        c->squadRadius = source.value("squad", nlohmann::json::object()).value("follow", 21.f);
        c->investigate = source.value("investigate", nlohmann::json::object()).value("duration", 20.f);
        c->heavy = j["weapon"].value("family", std::string()) == "heavy" || j["health"].value("main", 0.f) >= 5000;
        const float runClip = j.value("speeds", nlohmann::json::object()).value("Run", 0.f);
        if (src.contains("speed") && runClip > 0) c->canRun = src.value("speed", 0.f) >= .6f * runClip;
        if (src.contains("strafe")) c->canStrafe = src.value("strafe", nlohmann::json::object()).value("speed", 1.f) > 0;
        c->canStrafe = c->canStrafe && c->walkL >= 0 && c->walkR >= 0;
        const auto leap = j.value("leap", nlohmann::json::object());
        if (!leap.empty()) {
            c->leapClip = c->Clip(leap.value("clip", std::string()));
            const auto r = leap.value("range", std::vector<float>{12, 35});
            if (r.size() == 2) c->leapMin = r[0], c->leapMax = r[1];
            const auto cd = leap.value("cooldown", std::vector<float>{8, 14});
            if (cd.size() == 2) c->leapCooldownMin = cd[0], c->leapCooldownMax = std::max(cd[0], cd[1]);
            c->leapChance = leap.value("chance", .4f);
        }
        const auto drop = j.value("drop", nlohmann::json::object());
        if (!drop.empty()) {
            c->dropFalling = c->Clip(drop.value("falling", std::string()));
            c->dropLanding = c->Clip(drop.value("landing", std::string()));
            c->dropHeight = std::clamp(drop.value("height", 4.f), 0.f, 8.f);
        }
        const auto rockets = j.value("rockets", nlohmann::json::object());
        if (!rockets.empty()) {
            c->rocketClip = c->Clip(rockets.value("clip", std::string()));
            c->rocketSalvo = std::max(1, rockets.value("salvo", 6));
            c->rocketMagazine = std::max(0, rockets.value("magazine", 12));
            c->rocketReload = rockets.value("reload", 0.f);
            c->rocketCooldown = rockets.value("cooldown", 7.f);
            c->rocketChance = rockets.value("chance", .6f);
            const auto r = rockets.value("range", std::vector<float>{10, 60});
            if (r.size() == 2) c->rocketMin = r[0], c->rocketMax = std::min(r[1], 70.f);
            const auto lobBands = rockets.value("bands", nlohmann::json::array());
            for (const auto& b : lobBands) {
                Hd2Config::LobBand band{b.value("max", 999.f), c->Clip(b.value("clip", std::string())), b.value("flight", 0.f)};
                if (band.clip >= 0) c->rocketBands.push_back(band);
            }
        }
        const auto flare = j.value("flare", nlohmann::json::object());
        if (flare.contains("clip")) c->flareClip = c->Clip(flare["clip"].get<std::string>());
    }
    for (const auto& m : j.value("melee", nlohmann::json::object()).value("clips", std::vector<std::string>{}))
        if (const int id = c->Clip(m); id >= 0) c->melee.push_back(id);
    for (const char* k : {"back", "front", "left", "right"}) c->staggers.push_back(c->Clip(j.value("stagger", nlohmann::json::object()).value("clips", nlohmann::json::object()).value(k, std::string())));
    const auto zones = j.value("health", nlohmann::json::object()).value("zones", nlohmann::json::array());
    for (const auto& z : zones) {
        Hd2Config::Zone zone;
        zone.name = z.value("name", std::string());
        // HD2 health -1 (x scale: <= 0) = no zone health: never destroyed, the hit goes to main health in full (the
        // Berserker's legs; clamped to 1 before, so the first leg hit "destroyed" a fatal zone and killed it)
        zone.indestructible = z.value("health", 1.f) <= 0;
        zone.health = zone.indestructible ? 1e9f : std::max(1.f, z.value("health", 1.f));
        zone.mainShare = std::max(0.f, z.value("main_share", 1.f));
        for (const auto& actor : z.value("actors", std::vector<std::string>{})) {
            if (actor == "c_hull_back") zone.face = Hd2Config::Face::Back;
            if (actor == "c_hull_front") zone.face = Hd2Config::Face::Front;
            if (actor == "c_hull_left") zone.face = Hd2Config::Face::Left;
            if (actor == "c_hull_right") zone.face = Hd2Config::Face::Right;
        }
        zone.weight = std::max(0.f, z.value("weight", 0.f));
        zone.fatal = z.value("fatal", false);
        zone.gunArm = z.value("gun_arm", false);
        zone.armor = z.value("armor", 0);
        if (const auto at = z.value("at", std::vector<float>{}); at.size() == 3) {
            zone.at = {at[0], at[1], at[2]};
            zone.radius = std::max(.12f, z.value("radius", .2f));
        }
        c->zones.push_back(std::move(zone));
    }
    // bind the sub-object first: items() on a temporary (j.value(...)) dangles
    const auto sounds = j.value("sounds", nlohmann::json::object());
    for (const auto& [role, v] : sounds.items()) {
        Hd2Config::Sound s;
        s.files = v.value("files", std::vector<std::string>{});
        s.volume = v.value("volume", 1.f);
        const auto pitch = v.value("pitch", std::vector<float>{1, 1});
        if (pitch.size() == 2) s.pitchMin = pitch[0], s.pitchMax = std::max(pitch[0], pitch[1]);
        if (!s.files.empty()) c->sounds[role] = std::move(s);
    }
    (void)animations;
    return c;
}

float Hd2Config::Contact(const Zone& zone, const std::array<float, 3>& from, const std::array<float, 3>* eye, const std::array<float, 3>* dir) {
    if (zone.radius <= 0) return 1;
    const float dx = from[0] - zone.at[0], dz = from[2] - zone.at[2], dist = std::hypot(from[0], from[2]);
    float f = 1;
    // a part well off the middle line shows only to its own side
    if (const float out = std::hypot(zone.at[0], zone.at[2]), away = std::hypot(dx, dz); out > .2f && away > .1f) {
        const float facing = (zone.at[0] * dx + zone.at[2] * dz) / (out * away);
        f = std::clamp((facing + .35f) / .6f, 0.f, 1.f);
    }
    if (dist <= 4.5f) {  // blows: level with the attacker in full, nothing above 3 m
        const float low = zone.at[1] - zone.radius - from[1];
        return f * std::clamp((3.f - low) / 1.f, 0.f, 1.f);
    }
    if (!eye || !dir) return f;
    std::array<float, 3> v{zone.at[0] - (*eye)[0], zone.at[1] - (*eye)[1], zone.at[2] - (*eye)[2]};
    const float along = v[0] * (*dir)[0] + v[1] * (*dir)[1] + v[2] * (*dir)[2];
    if (along <= 0) return f * .05f;
    const float miss = std::sqrt(std::max(0.f, v[0] * v[0] + v[1] * v[1] + v[2] * v[2] - along * along));
    const float reach = zone.radius + .15f;
    return f * (.05f + .95f * std::exp(-(miss / reach) * (miss / reach)));
}

}  // namespace nbl::lab
