#include "poopreign/native_bridge.hpp"
#include <algorithm>
#include <array>
#include <filesystem>
#include <fstream>
#include <map>
#include <nlohmann/json.hpp>
#include "game/memory.hpp"
#include "game/chars.hpp"
#include "platform/log.hpp"

namespace nbl::poopreign::native {
namespace {
std::map<int,Binding> bindings;
std::map<std::string,int> summonNpcs;
std::map<int,std::map<std::string,int>> factionSummonNpcs;
std::map<std::string,int> slotTeams;
struct Slot { std::string id, encounter; uint32_t active=0, done=0; bool seen=false, completed=false; };
std::vector<Slot> slots;
std::string nights[2], status="native encounter package not installed";
std::string finalId, finalName;
int finalMenu = -1;
uint64_t seed=0;
bool installed=false;
float timer=0;
int count=0;
// NR 1.3.3, statically traced from native event-flag callers to the leaf
// getter at RVA 0x60CE40. No function is invoked and no flag is written.
bool LayoutMatches() {
    constexpr std::array<uint8_t,16> expected={0x44,0x8b,0x41,0x1c,0x44,0x8b,0xda,0x33,0xd2,0x41,0x8b,0xc3,0x41,0xf7,0xf0,0x4c};
    std::array<uint8_t,16> actual{};
    return game::SafeCopy(actual.data(),reinterpret_cast<const void*>(game::Rva(0x60CE40)),actual.size()) && actual==expected;
}
}

std::optional<bool> Flag(uint32_t id) {
    if(!LayoutMatches())return std::nullopt;
    const auto manager=game::ReadPtr(game::Rva(0x3C115A8));
    if(!manager)return std::nullopt;
    const auto divisor=game::Read<uint32_t>(*manager+0x1C);
    const auto head=game::ReadPtr(*manager+0x38);
    if(!divisor || !*divisor || *divisor>65536 || !head)return std::nullopt;
    const uint32_t category=id / *divisor, bit=id % *divisor;
    auto node=game::ReadPtr(*head+8);
    uintptr_t candidate=*head;
    // The engine uses std::map lower_bound(category). Bound every read and
    // traversal; unloaded flag banks are false, unreadable state is unknown.
    for(int n=0;n<64;++n) {
        if(!node)return std::nullopt;
        auto nil=game::Read<uint8_t>(*node+0x19);
        if(!nil)return std::nullopt;
        if(*nil)break;
        auto key=game::Read<uint32_t>(*node+0x20);
        if(!key)return std::nullopt;
        if(*key>=category) { candidate=*node; node=game::ReadPtr(*node); }
        else node=game::ReadPtr(*node+0x10);
        if(n==63)return std::nullopt;
    }
    if(candidate==*head)return false;
    auto key=game::Read<uint32_t>(candidate+0x20);
    if(!key)return std::nullopt;
    if(*key!=category)return false;
    auto type=game::Read<uint32_t>(candidate+0x28);
    if(!type)return std::nullopt;
    uintptr_t block=0;
    if(*type==1) {
        auto index=game::Read<uint32_t>(candidate+0x30), stride=game::Read<uint32_t>(*manager+0x20);
        auto data=game::ReadPtr(*manager+0x28);
        if(!index || !stride || !data || *stride>65536)return std::nullopt;
        block=*data+uintptr_t(*index)* *stride;
    } else if(*type==2) {
        auto data=game::ReadPtr(candidate+0x30);
        if(!data)return std::nullopt;
        block=*data;
    } else return false;
    auto byte=game::Read<uint8_t>(block+(bit>>3));
    if(!byte)return std::nullopt;
    return (*byte & (1u << (7-(bit&7))))!=0;
}

void Init(const std::wstring& root) {
    bindings.clear();summonNpcs.clear();factionSummonNpcs.clear();slotTeams.clear();slots.clear();installed=false;
    finalId.clear(); finalName.clear(); finalMenu=-1;
    std::ifstream f(std::filesystem::path(root)/"data/poopreign/native_manifest.json");
    if(!f)return;
    try {
        const auto j=nlohmann::json::parse(f);
        if((j.value("schema",0)!=1 && j.value("schema",0)!=2) || !j.value("installed",false))return;
        seed=j.at("seed").get<uint64_t>();
        nights[0]=j.at("night").at("1").get<std::string>();
        nights[1]=j.at("night").at("2").get<std::string>();
        if(j.contains("custom_nightlord") && !j.at("custom_nightlord").is_null()) {
            const auto& final=j.at("custom_nightlord");
            if(final.value("adapter",std::string())!="custom_nightlord_native_v1" ||
               final.value("map",std::string())!="m19_00_00_00" || final.value("menu_row",-1)!=0 ||
               final.value("vanilla_fallback",true) || !final.value("original_bosses_removed",false) ||
               final.at("segments").empty() || final.at("rounds").empty() ||
               final.at("health_bar").value("mode",std::string())!="shared_per_round" ||
               final.at("health_bar").value("show_future",true) ||
               !final.at("encounter").get<std::string>().starts_with("custom.nightlord."))
                throw std::runtime_error("invalid custom Nightlord native adapter contract");
            finalId=final.at("encounter").get<std::string>();
            finalName=final.at("name").get<std::string>();
            finalMenu=final.at("menu_row").get<int>();
        }
        if(j.contains("helper_npcs"))summonNpcs=j.at("helper_npcs").get<std::map<std::string,int>>();
        if(j.contains("helper_npcs_by_team"))
            for(const auto& [team,entries]:j.at("helper_npcs_by_team").items())
                factionSummonNpcs[std::stoi(team)]=entries.get<std::map<std::string,int>>();
        for(const auto& e:j.at("encounters")) {
            const auto slot=e.at("slot").get<std::string>();
            const auto encounter=e.at("encounter").get<std::string>();
            if(!e.at("members").empty())slotTeams["native:"+slot]=e.at("members").front().value("team",6);
            slots.push_back({slot,encounter,e.at("active_flag").get<uint32_t>(),e.at("completion_flag").get<uint32_t>()});
            int memberIndex=0;
            for(const auto& m:e.at("members")) {
                Binding b;
                b.npc=m.at("npc").get<int>(); b.registry=m.at("registry").get<std::string>();
                b.slot=slot;b.encounter=encounter;b.active=m.at("active_flag").get<uint32_t>();
                b.controller=m.at("controller_flag").get<uint32_t>();b.dead=m.at("dead_flag").get<uint32_t>();
                b.readyEffect=m.value("ready_effect",0);
                b.acquisitionRange=std::clamp(m.value("acquisition_range_m",12.f),1.f,30.f);
                b.required=m.value("required",true);
                b.phase=m.contains("after") && !m.at("after").is_null();
                const auto category = e.value("category", std::string());
                b.night=category=="night_boss" || category=="custom_nightlord";
                b.worldBoss=!b.night && e.value("health_bar_mode",std::string("native_enemy"))!="native_enemy";
                for(const auto& child:e.at("members"))
                    if(child.contains("after") && !child.at("after").is_null() && child.at("after").get<int>()==memberIndex)
                        b.nextPhaseDelay=child.value("delay",0.f);
                ++memberIndex;
                if(!bindings.emplace(b.npc,std::move(b)).second)throw std::runtime_error("duplicate native member identity");
            }
        }
        installed=true;
        status="native map/event package installed; awaiting native flags";
        platform::log::Info("poopreign: native package seed {}, {} encounter slots, {} native members; Night 1={}, Night 2={}; no census takeovers",seed,slots.size(),bindings.size(),nights[0],nights[1]);
    } catch(const std::exception& e) {
        bindings.clear();slots.clear();finalId.clear();finalName.clear();finalMenu=-1;status=std::string("native package BLOCKED: ")+e.what();
        platform::log::Warn("poopreign: {}",status);
    }
}
bool Installed(){return installed;}
const Binding* Find(int npc){const auto i=bindings.find(npc);return i==bindings.end()?nullptr:&i->second;}
int SummonNpc(const std::string& registry,int fallback,const std::string& group){
    if(!installed)return fallback;
    if(const auto slot=slotTeams.find(group);slot!=slotTeams.end())
        if(const auto faction=factionSummonNpcs.find(slot->second);faction!=factionSummonNpcs.end())
            if(const auto npc=faction->second.find(registry);npc!=faction->second.end())return npc->second;
    const auto i=summonNpcs.find(registry);return i!=summonNpcs.end()?i->second:fallback;
}
bool CanDrive(const Binding& b, uintptr_t actor){
    if(!installed || !Flag(6001).value_or(false) || Flag(6000).value_or(true))return false;
    // Dormant native parts may expose HP, backread and effects before their
    // animation graph exists. Do not run source AI/music against placeholders.
    if(actor){
        const auto animation=game::CurrentAnimation(actor);
        if(!animation || animation->id<0)return false;
        if(!game::Hp(actor))return false;
    }
    // Reused map pieces can share flag IDs. The marker on this live actor is
    // authoritative even if another piece clears its own activation flag.
    if(b.readyEffect)return actor && game::HasSpEffect(actor,b.readyEffect).value_or(false);
    return Flag(b.active).value_or(false) && Flag(b.controller).value_or(false);
}
std::string Night(int day){return installed && day>=1 && day<=2?nights[day-1]:std::string();}
bool CustomNightlord(){return installed && finalMenu>=0 && !finalId.empty();}
std::string FinalNightlord(){return CustomNightlord()?finalId:std::string();}
std::string FinalNightlordName(){return CustomNightlord()?finalName:std::string();}
int FinalMenuRow(){return CustomNightlord()?finalMenu:-1;}
uint64_t Seed(){return seed;}
int ActiveCount(){return count;}
const std::string& Status(){return status;}
void Tick(float dt){
    if(!installed || (timer-=dt)>0)return;
    timer=1;count=0;
    if(!Flag(6001).value_or(false) || Flag(6000).value_or(true)){status="native flag reader unavailable; source controllers paused";return;}
    status="native events own spawn, HUD and completion";
    // Several mutually exclusive m60 variants share flag numbers. A raw flag
    // from the loaded variant must not report every unselected variant active.
    std::map<std::string,bool> present,ready,alive;
    for (const auto& c:game::chars::All())
        if (const auto* b=Find(c.npcParam)) {
            present[b->slot]=true;
            ready[b->slot]=ready[b->slot] || (CanDrive(*b,c.chr) && c.hp>0);
            alive[b->slot]=alive[b->slot] || (b->required && c.hp>0);
        }
    for(auto& s:slots){
        if(!present.contains(s.id))continue;
        const bool active=ready[s.id], done=!alive[s.id] && Flag(s.done).value_or(false);
        if(active && !done)++count;
        if(active && !s.seen){platform::log::Info("poopreign: native slot {} ACTIVE selected={} flag={}; original parts removed before creation",s.id,s.encounter,s.active);s.seen=true;}
        if(done && s.seen && !s.completed){platform::log::Info("poopreign: native slot {} COMPLETED encounter={} flag={}; native grace/reward event released",s.id,s.encounter,s.done);s.completed=true;}
        if(!active && !done){s.seen=false;s.completed=false;}
    }
}
} // namespace nbl::poopreign::native
