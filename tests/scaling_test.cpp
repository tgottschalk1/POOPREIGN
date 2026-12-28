// Exercise source -> shared impact-host scaling with real bridge/queue code and mocked engine calls.
#include "lab/scaling.hpp"
#include "lab/mc_host.hpp"
#include "lab/mc_ai.hpp"
#include <algorithm>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <stdexcept>
#include <nlohmann/json.hpp>

namespace {
std::map<uintptr_t,std::set<int32_t>> effects;
std::set<uintptr_t> unreadable;
std::vector<std::set<int32_t>> strikes;
int32_t failApply = -1;
void Check(bool value,const char* message) { if (!value) throw std::runtime_error(message); }
}
namespace nbl::platform::log { void Write(std::string_view,std::string_view) {} }
namespace nbl::lab { float McConfig::Num(const char*,float fallback) const { return fallback; } }
namespace nbl::game {
namespace chars { bool ReleaseDebugActor(const Tracked& actor) { return actor.valid(); } }
bool Tracked::valid() const { return chr && effects.contains(chr); }
Tracked Track(uintptr_t chr) { return {chr,chr,chr}; }
uintptr_t MainPlayer() { return 2; }
int32_t NpcParam(uintptr_t) { return 123; }
bool SetHp(uintptr_t,int32_t) { return true; }
std::optional<Vec3> Position(uintptr_t) { return Vec3{0,0,0}; }
bool SetPosition(uintptr_t,const Vec3&) { return true; }
bool SetYaw(uintptr_t,float) { return true; }
bool RequestAnimation(uintptr_t chr,int32_t animation) {
    if (animation == 3000) strikes.push_back(effects[chr]);
    return true;
}
std::optional<std::vector<int32_t>> ActiveSpEffects(uintptr_t chr) {
    if (unreadable.contains(chr)) return std::nullopt;
    return std::vector<int32_t>(effects[chr].begin(),effects[chr].end());
}
bool ApplySpEffect(uintptr_t chr,int32_t effect) {
    if (effect == failApply) return false;
    effects[chr].insert(effect);return true;
}
bool RemoveSpEffect(uintptr_t chr,int32_t effect) { effects[chr].erase(effect);return true; }
}

int main() {
    using namespace nbl::lab;
    namespace fs = std::filesystem;
    const fs::path root=fs::temp_directory_path()/std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
    try {
        fs::create_directories(root/"data");
        std::ofstream(root/"data/scaling_runtime.json") << nlohmann::json{
            {"schema",1},{"effects",{7700,7750,19351,19501,97000000,97000001,97000002}}}.dump();
        scaling::Init(root.wstring());
        constexpr uintptr_t host=3, first=4, second=5;
        effects[host]={97000000};
        effects[first]={7750,97000001,19351,42};
        effects[second]={7700,97000002,19501};
        BossDef definition;
        definition.animations.push_back({0,"Minecraft StrikeArrow",0,false,"",3000});
        definition.animations.push_back({1,"Minecraft Idle",0,false,"",3001});
        mc_host::Attach(host,&definition,{});
        mc_host::Strike("StrikeArrow",{},{},first);
        mc_host::Tick(.01f,{});
        Check(strikes.size()==1,"first source did not strike");
        Check(strikes.back()==std::set<int32_t>{7750,97000001,19351},"source conversion/progression was lost or unrelated effect was copied");
        Check(effects[first].contains(42),"attacking actor was modified");
        mc_host::Tick(.6f,{});
        Check(effects[host]==std::set<int32_t>{97000000},"host baseline was not restored");
        mc_host::Strike("StrikeArrow",{},{},second);
        mc_host::Tick(.01f,{});
        Check(strikes.size()==2 && strikes.back()==effects[second],"previous source scaling leaked into next strike");
        mc_host::Tick(.6f,{});
        unreadable.insert(first);
        mc_host::Strike("StrikeArrow",{},{},first);
        mc_host::Tick(.01f,{});
        Check(strikes.size()==2,"unreadable source fired with incorrect fallback damage");
        mc_host::Tick(.6f,{});
        failApply=97000002;
        mc_host::Strike("StrikeArrow",{},{},second);
        mc_host::Tick(.01f,{});
        Check(strikes.size()==2,"partially applied source fired a strike");
        Check(effects[host]==std::set<int32_t>{97000000},"failed source conversion did not restore host baseline");
        mc_host::Detach();
        fs::remove(root/"data/scaling_runtime.json");fs::remove(root/"data");fs::remove(root);
        std::cout << "Shared impact source scaling, isolation, restore and failure checks passed\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';return 1;
    }
}
