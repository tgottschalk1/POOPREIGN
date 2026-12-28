#include "poopreign/invasion_runtime.hpp"
#include "poopreign/codex.hpp"
#include "poopreign/event_director.hpp"
#include "poopreign/raid_runtime.hpp"
#include "poopreign/game.hpp"
#include "poopreign/native_bridge.hpp"
#include "poopreign/expedition_clock.hpp"
#include "game/chr.hpp"
#include "game/chars.hpp"
#include "lab/ground.hpp"
#include "lab/registry.hpp"
#include "platform/log.hpp"
#include <windows.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <deque>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <random>
#include <set>
#include <stdexcept>
#include <utility>

namespace nbl::poopreign::invasions {
namespace {
namespace fs=std::filesystem;
using Json=nlohmann::json;
uint64_t Entropy() {
    std::random_device random;
    return (uint64_t(random())<<32)^random()^uint64_t(std::chrono::high_resolution_clock::now().time_since_epoch().count());
}
struct State {
    fs::path root,definitions,state;
    events::EventDirector director{Entropy()};
    NightlordPreview encounter;
    std::map<std::string,nbl::lab::BossDef> roster;
    std::set<int> nativeBosses;
    std::vector<NightlordPreview::Body> bodies;
    std::vector<SpawnOrder> spawns;
    std::vector<std::string> cancellations;
    std::map<std::string,Json> grounded;
    std::optional<fs::file_time_type> loaded;
    float reloadTimer=0,saveTimer=0,placementTimer=0,noticeTime=0;
    std::string error,notice;
    bool configured=false;
    bool stateReady=false;
    int otherDebugActors=0;
    std::optional<nbl::game::Vec3> activeAnchor;
    std::optional<nbl::game::Vec3> groundedAt;
} g;
std::mutex viewMutex,commandMutex;
View view;
std::deque<Command> commands;

Json Read(const fs::path& path) {
    std::ifstream in(path);
    if(!in)throw std::runtime_error("Cannot read "+path.string());
    return Json::parse(in);
}
bool Save() {
    try {
        fs::create_directories(g.state.parent_path());
        const fs::path temporary=g.state.wstring()+L".tmp";
        {std::ofstream out(temporary);out<<g.director.Save().dump(1)<<'\n';out.flush();if(!out)throw std::runtime_error("Cannot write invasion state");}
        if(!MoveFileExW(temporary.c_str(),g.state.c_str(),MOVEFILE_REPLACE_EXISTING|MOVEFILE_WRITE_THROUGH))throw std::runtime_error("Cannot commit invasion state");
        g.director.Saved();g.saveTimer=5;return true;
    } catch(const std::exception& e) {g.error=std::string("Invasion checkpoint failed: ")+e.what();return false;}
}
void Stop(const std::string& why) {
    if(!g.encounter.Tag().empty())g.cancellations.push_back(g.encounter.Tag());
    g.encounter.Stop();g.spawns.clear();g.director.Finish(false,why);
}
void Reload() {
    if(!g.director.Active().empty()) {g.error="Finish or stop the active invasion before reloading";return;}
    auto doc=Read(g.definitions);
    // Validate the executable graphs as well as the chance policy, before the
    // running configuration changes. Incomplete drafts never enter this file.
    for(const auto& entry:doc.at("entries")) {
        NightlordPreview probe;std::string why;
        if(!probe.Start(entry.at("graph"),{0,0,0},&why,"invasion"))throw std::runtime_error(why);
        const double distance=entry.at("spawn_distance_m").get<double>();
        if(!std::isfinite(distance) || distance<6 || distance>24)throw std::runtime_error("Invalid invasion spawn distance");
        for(const auto& s:entry.at("graph").at("segments"))
            if(s.at("family_cost").get<int>()<1 || s.at("family_cost").get<int>()>doc.at("policy").at("max_active_actors").get<int>())throw std::runtime_error("Invasion exceeds actor budget");
    }
    g.director.Configure(doc);g.loaded=fs::last_write_time(g.definitions);g.configured=true;g.error.clear();g.grounded.clear();g.placementTimer=0;
    platform::log::Info("invasions: loaded {} compiled recipes; only READY/enabled entries can roll",doc.at("entries").size());
}
bool Available(const Json& entry) {
    for(const auto& [id,contract]:entry.at("actor_contracts").items()) {
        if(!codex::Allowed(id))return false;
        const auto it=g.roster.find(id);
        if(it==g.roster.end())return false;
        const auto& d=it->second;
        if(!d.playable() || d.model!=contract.at("model").get<std::string>() || d.npcParam!=contract.at("npc").get<int>() || d.thinkParam!=contract.at("think").get<int>() ||
           (d.status!="PLAYABLE" && d.status!="playable" && d.status!="EXISTING" && d.status!="IMPLEMENTED_PENDING_USER_TEST" && d.status!="COMPLETE"))return false;
    }
    return true;
}
std::optional<Json> Place(const Json& entry,const nbl::game::Vec3& player,float yaw) {
    auto graph=entry.at("graph");
    const float distance=entry.at("spawn_distance_m").get<float>();
    const auto& policy=g.director.Document().at("policy");
    int others=g.otherDebugActors;for(const auto& b:g.bodies)if(b.pending || b.hp>0)++others;
    for(auto& segment:graph["segments"]) {
        if(others+segment.at("family_cost").get<int>()>policy.at("max_active_actors").get<int>())return std::nullopt;
        int count=0;for(const auto& a:segment.at("actors"))count+=a.at("count").get<int>();
        Json positions=Json::array();
        for(int n=0;n<count;++n) {
            const float angle=yaw+(float(n%7)-float(std::min(count,7)-1)*.5f)*.12f;
            const float radius=distance+3.f*float(n/7);
            if(radius>28)return std::nullopt;
            const float x=player.x-std::sin(angle)*radius,z=player.z-std::cos(angle)*radius;
            const auto y=nbl::lab::ground::Height(x,player.y+2.f,z,5.f);
            if(!y || !std::isfinite(*y) || std::fabs(*y-player.y)>2.f)return std::nullopt;
            positions.push_back({x,*y,z});
        }
        segment["positions"]=positions;
    }
    return graph;
}
void Publish() {
    View v;v.enabled=g.configured && g.director.Enabled();v.active=!g.director.Active().empty();
    v.nextCheck=g.director.Remaining();v.checks=g.director.Checks();v.started=g.director.Started();v.completed=g.director.Completed();
    v.status=g.error.empty()?g.director.Status():g.error;
    if(g.configured)for(const auto& e:g.director.Document().at("entries"))if(e.at("enabled").get<bool>() && e.at("status")=="READY" && Available(e))++v.available;
    v.bar=g.encounter.CurrentBar();v.notice=g.noticeTime>0?g.notice:std::string();
    std::lock_guard lock(viewMutex);view=std::move(v);
}
}
void Init(const std::wstring& root) {
    if(endless::Init(root))return;
    g.root=root;g.definitions=g.root/"data/poopreign/invasions_runtime.json";g.state=g.root/"state/invasions.json";
    if(!fs::exists(g.definitions)){platform::log::Info("invasions: not in this package");Publish();return;}
    try {
        Reload();
        if(fs::exists(g.state))g.director.Load(Read(g.state));
        const auto roles=Read(g.root/"data/poopreign/npc_roles.json");
        for(const char* role:{"field_boss","night_boss","nightlord"})if(roles.contains(role))
            for(const auto& [id,name]:roles.at(role).items()){(void)name;g.nativeBosses.insert(std::stoi(id));}
        g.stateReady=true;
    } catch(const std::exception& e) {g.error=e.what();platform::log::Warn("invasions: {}",g.error);}
    Publish();
}
void SetRoster(const std::vector<nbl::lab::BossDef>& roster) {
    if(endless::On())return endless::SetRoster(roster);
    g.roster.clear();for(const auto& d:roster)g.roster.emplace(d.id,d);
    g.grounded.clear();g.placementTimer=0;
}
void Tick(float dt,bool suspended) {
    if(endless::On())return endless::Tick(dt,suspended);
    try {
        dt=std::clamp(dt,0.f,.25f);g.noticeTime=std::max(0.f,g.noticeTime-dt);
        std::deque<Command> pending;
        {std::lock_guard lock(commandMutex);pending.swap(commands);}
        for(const auto command:pending) {
            if(command==Command::Reload)Reload();
            else if(command==Command::Stop)Stop("stopped by owner");
            else g.director.CheckSoon();
        }
        // Definitions are data-only; an atomic Apply while idle is picked up
        // without reloading player/weapon data or rebuilding the DLL.
        if((g.reloadTimer-=dt)<=0 && g.director.Active().empty()) {
            g.reloadTimer=2;
            if(fs::exists(g.definitions) && (!g.loaded || fs::last_write_time(g.definitions)!=*g.loaded))Reload();
        }
        if(!g.configured || !g.stateReady){Publish();return;}
        const auto pr=game::Snapshot();
        const auto player=nbl::game::MainPlayer();
        const auto at=nbl::game::Position(player);
        const auto hp=nbl::game::Hp(player);
        const auto loaded=native::Flag(6001),loading=native::Flag(6000),solo=native::Flag(203),multi=native::Flag(202);
        const auto d1=native::Flag(7500),d2=native::Flag(7505),d3=native::Flag(7510);
        const auto time=clock::Snapshot();
        g.placementTimer=std::max(0.f,g.placementTimer-dt);
        if(at && (!g.groundedAt || std::hypot(at->x-g.groundedAt->x,at->z-g.groundedAt->z)>1.5f || std::fabs(at->y-g.groundedAt->y)>1.f)) {
            g.grounded.clear();g.placementTimer=0;
        }
        events::EventDirector::Context c;
        c.available=loaded && loading && d1 && d2 && d3 && *loaded && !*loading && at && hp;
        c.expedition=d1.value_or(false) || d2.value_or(false) || d3.value_or(false);
        c.day=d2.value_or(false)?2:1;c.loop=std::max(1,pr.loop);
        c.daytime=(pr.phase=="day1" || pr.phase=="day2") && time.available && time.hour<20 && time.circle<3;
        // The debug creator is not a replicated event adapter. Never run it on
        // guests or infer solo authority merely from finding one local player.
        c.permitted=pr.enabled && solo.value_or(false) && multi && !*multi && hp && (*hp)[0]>0;
        auto on=[](uint32_t flag){return native::Flag(flag).value_or(false);};
        c.blocked=(on(8061)&&!on(8062)) || (on(8040)&&!on(8021)) || (on(8055)&&!on(8024)) || (on(8035)&&!on(8020)) || (on(8071)&&!on(8027));
        if(c.available && c.daytime && at && g.director.Active().empty()) {
            for(const auto& body:nbl::game::chars::All())
                if(!body.player && body.hp>0 && g.nativeBosses.contains(body.npcParam) && std::fabs(body.pos.y-at->y)<5 && std::hypot(body.pos.x-at->x,body.pos.z-at->z)<16)c.blocked=true;
        }
        if(suspended)c.available=false;
        if(c.available && c.permitted && c.daytime && !c.blocked && g.director.Active().empty() &&
           g.director.Remaining()<=dt && g.placementTimer<=0) {
            g.placementTimer=2;g.grounded.clear();g.groundedAt=at;
            const float yaw=nbl::game::Yaw(player).value_or(0);
            for(const auto& e:g.director.Document().at("entries")) {
                if(!e.at("enabled").get<bool>() || e.at("status")!="READY" || !Available(e))continue;
                if(const auto graph=Place(e,*at,yaw))g.grounded.emplace(e.at("id").get<std::string>(),*graph);
            }
        }
        for(const auto& [id,graph]:g.grounded){(void)graph;c.eligible.insert(id);}
        if(!g.director.Active().empty() && c.available && c.blocked)Stop("native special event started");
        if(!g.director.Active().empty() && c.available && at && g.activeAnchor &&
           (std::hypot(at->x-g.activeAnchor->x,at->z-g.activeAnchor->z)>80 || std::fabs(at->y-g.activeAnchor->y)>20))Stop("player left the invasion area");
        g.director.Tick(dt,c);
        if(g.director.Active().empty() && g.encounter.Running())Stop("expedition/day or authority changed");
        if(const auto start=g.director.TakeRequest()) {
            const auto graph=g.grounded.find(start->id);
            const auto& entries=g.director.Document().at("entries");
            const auto recipe=std::find_if(entries.begin(),entries.end(),[&](const auto& e){return e.at("id")==start->id;});
            const auto fresh=recipe!=entries.end() && at ? Place(*recipe,*at,nbl::game::Yaw(player).value_or(0)) : std::nullopt;
            std::string why;
            if(graph==g.grounded.end() || !fresh || !Save() || !g.encounter.Start(*fresh,{at->x,at->y,at->z},&why,"invasion"))Stop("could not start grounded invasion: "+why);
            else {
                g.notice=graph->second.at("name").get<std::string>();g.noticeTime=6;
                g.activeAnchor=at;
                platform::log::Info("invasions: starting {} serial {} (independent of map seed)",start->id,start->serial);
            }
            g.grounded.clear();
        }
        if(g.encounter.Running() && c.available) {
            g.encounter.Tick(dt,g.bodies);
            for(const auto& tag:g.encounter.TakeRetirements())g.cancellations.push_back(tag);
            if(!g.encounter.Running()) {
                const bool cleared=g.encounter.Completed();
                g.director.Finish(cleared,g.encounter.Status());
                g.notice=cleared?"Invasion defeated":g.encounter.Status();g.noticeTime=6;
                if(!g.encounter.Tag().empty())g.cancellations.push_back(g.encounter.Tag());
            }
        }
        if(g.director.Dirty() || (c.available && (g.saveTimer-=dt)<=0)) {
            if(!Save())Stop("checkpoint could not be committed");
        }
        // No creation request leaves the adapter until its random outcome has
        // been checkpointed. Failure or cancellation never awards completion.
        if(g.encounter.Running() && !g.director.Dirty())
            for(auto& order:g.encounter.TakeSpawns())g.spawns.push_back(std::move(order));
        for(const auto& message:g.director.TakeMessages())platform::log::Info("invasions: {}",message);
    } catch(const std::exception& e) {Stop("runtime validation failed");g.error=e.what();platform::log::Warn("invasions: {}",g.error);}
    Publish();
}
void ReportWorld(std::vector<NightlordPreview::Body> bodies,int otherDebugActors) {
    if(endless::On())return endless::ReportWorld(bodies,otherDebugActors);
    g.bodies=std::move(bodies);g.otherDebugActors=otherDebugActors;}
std::vector<SpawnOrder> TakeSpawns() {if(endless::On())return endless::TakeSpawns();return std::exchange(g.spawns,{});}
std::vector<std::string> TakeCancellations() {if(endless::On())return endless::TakeCancellations();return std::exchange(g.cancellations,{});}
void SpawnFailed(const std::string& group,const std::string& reason) {
    if(endless::On())return endless::SpawnFailed(group,reason);
    if(group.starts_with("invasion#") && (group==g.encounter.Tag() || group.starts_with(g.encounter.Tag()+".")))Stop(reason);
}
void Recenter(float dx,float dz) {
    if(endless::On())return endless::Recenter(dx,dz);
    g.encounter.Recenter(dx,dz);g.grounded.clear();g.placementTimer=0;
    for(auto& order:g.spawns){order.at[0]+=dx;order.at[2]+=dz;}
    for(auto& body:g.bodies){body.at[0]+=dx;body.at[2]+=dz;}
    if(g.activeAnchor){g.activeAnchor->x+=dx;g.activeAnchor->z+=dz;}
}
bool Assembling(const std::string& group) {return g.encounter.Assembling(group);}
void Push(Command c,const std::string& argument) {if(endless::On())return endless::Push(c,argument);std::lock_guard lock(commandMutex);commands.push_back(c);}
View Snapshot() {if(endless::On())return endless::Snapshot();std::lock_guard lock(viewMutex);return view;}
}
