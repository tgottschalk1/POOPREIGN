// Exercise the actual observer, inventory and proc queue against an in-memory
// world. Keep implementation details out of the public DLL interface.
#include "poopreign/items.cpp"
#include "poopreign/run_loop.hpp"
#include <iostream>
#include <utility>

#define CHECK(x) do { if (!(x)) throw std::runtime_error(#x); } while (false)

namespace {
std::vector<nbl::game::chars::Info> world;
int playerHp = 1000;
std::set<int> activeEffects;
std::vector<int> requests;
int stagedNpc = 0;
int simulatedDamage = 0;
int warps = 0;
std::set<uint32_t> eventFlags{6001,203};
}
namespace nbl::game {
Layout& L() { static Layout layout; return layout; }
std::optional<uint32_t> DebugFlags(uintptr_t) { return 0; }
uintptr_t MainPlayer() { return 1; }
uint64_t Handle(uintptr_t p) { return p; }
int32_t NpcParam(uintptr_t p) { return world.at(p-2).npcParam; }
std::optional<Vec3> Position(uintptr_t p) { return p==1 ? Vec3{} : world.at(p-2).pos; }
std::optional<float> Yaw(uintptr_t) { return 0.f; }
bool SetPosition(uintptr_t p,const Vec3& at) { ++warps; world.at(p-2).pos=at; return true; }
bool Tracked::valid() const { return chr>=2 && chr-2<world.size() && world[chr-2].chr==chr; }
Tracked Track(uintptr_t p) { return {p,p,1}; }
bool chars::ReleaseDebugActor(const Tracked& a) {
    CHECK(a.valid() && !world[a.chr-2].hp);
    world[a.chr-2].chr=0;
    return true;
}
bool Spawner::request(const SpawnRequest& r,std::string*) {
    CHECK(state_==State::Idle && r.model=="c3703" && r.thinkParam==137030000);
    stagedNpc=r.npcParam;
    state_=State::Waiting;
    return true;
}
Spawner::State Spawner::poll(uintptr_t& out,std::string*) {
    if (state_==State::Waiting) {
        out=world.size()+2;
        world.push_back({out,false,stagedNpc,800,800,{3,0,0}});
        state_=State::Done;
    }
    return state_;
}
std::optional<std::array<int,2>> Hp(uintptr_t p) {
    if (p==1) return std::array{playerHp,1000};
    return std::array{world.at(p-2).hp,world.at(p-2).maxHp};
}
bool SetHp(uintptr_t p,int hp) {
    if (p==1) playerHp = hp;
    else world.at(p-2).hp = hp;
    return true;
}
std::optional<std::array<int,2>> Stamina(uintptr_t) { return std::nullopt; }
bool SetStamina(uintptr_t,int) { return true; }
bool SafeCopy(void*,const void*,size_t) { return false; }
bool IsPlausiblePointer(uintptr_t) { return false; }
std::vector<chars::Info> chars::All() { return world; }
std::optional<bool> HasSpEffect(uintptr_t,int id) { return activeEffects.contains(id); }
bool ApplySpEffect(uintptr_t p,int id) {
    requests.push_back(id);
    if (p!=1) return true;
    if (id>=1970000000) {
        // A deterministic stress proxy, one full hit per blade / wave.
        // No resistance, misses, overlapping ground ticks or AoE victims.
        int slot=(id-1970000000)/10000, level=id%10000;
        constexpr int base[]{121,32,48,300,144,60,35,282,420,100,345};
        CHECK(slot>=0 && slot<11 && level<50);
        simulatedDamage += base[slot]*(slot==2 ? std::min(9,level+3) : 1)*(10+level)/10;
        return true;
    }
    return activeEffects.insert(id).second;
}
bool RemoveSpEffect(uintptr_t,int id) { return activeEffects.erase(id)>0; }
std::optional<Camera> MainCamera(const Vec3*) { return {}; }
std::optional<Projected> Project(const Camera&,const Vec3&,float,float) { return {}; }
}
namespace nbl::lab::ground { std::optional<float> Height(float,float,float,float) { return 0.f; } }
namespace nbl::lab::leveling {
uintptr_t PlayerGameData() { return 0; }
bool SetRunes(int32_t) { return false; }
}
namespace nbl::lab::mhw_weapon { void PassiveDamage(uintptr_t,int) {} }
namespace nbl::platform::log { void Write(std::string_view,std::string_view) {} }
namespace nbl::poopreign::native {
const Binding* Find(int) { return nullptr; }
bool CanDrive(const Binding&,uintptr_t) { return false; }
std::optional<bool> Flag(uint32_t id) { return eventFlags.contains(id); }
}

namespace nbl::poopreign::items {
void Check() {
    CHECK(defs.size()==60);
    std::set<int> icons;
    for (auto& i : defs) CHECK(icons.insert(i.icon).second);
    CHECK(Chance(.2,1)==.2 && Chance(.2,2)>.2 && Chance(.2,1e16)<1);
    CHECK(Rate(1e16)<1 && Rate(.3)>Rate(.2));
    Grant({0,100000});
    Grant({1,5});
    CHECK(std::abs(stats.power-(1+.048*Effective(100000)+.008*Effective(5)))<1.e-6 && std::abs(stats.flat-9*Effective(5))<1.e-6);
    CHECK(Effective(0)==0 && Effective(1)==1);
    for (int n=1;n<200;++n) {  // every copy helps, each a little less than the one before
        const double now=Effective(n+1)-Effective(n), before=Effective(n)-Effective(n-1);
        CHECK(now>0 && now<before);
        CHECK(Chance(.2,Effective(n+1))-Chance(.2,Effective(n)) < Chance(.2,Effective(n))-(n>1?Chance(.2,Effective(n-1)):0));
    }
    CHECK(Steal(8)==8);
    auto before = Snapshot();
    loop::State s;
    s.items = before;
    Clear();
    Restore(loop::State::FromJson(Json::parse(s.ToJson().dump())).items);
    CHECK(Snapshot()==before);
    ReturnStolen();
    ReturnStolen();
    CHECK(inv.owned.at("notch")==100000 && inv.owned.at("awl")==5);
    CHECK(Steal(200000)==100005 && inv.owned.empty());
    Clear();
    Frame frame;
    for (int n=0;n<100;++n) frame.Push(0,1,1,true);
    CHECK(frame.queue.size()==frameBudget);
    Grant({19,1});
    int count = 0;
    frame.Resolve([&](const Item&,Hit,double) { CHECK(frame.Spend()); ++count; });
    CHECK(count==32 && !frame.Spend());
    frame.Push(0,1,.01,true);
    CHECK(frame.queue.empty());
    auto odds = [](double q,double coefficient) {
        std::array<int,4> tiersSeen{};
        int stacks=0;
        for (int i=0;i<50000;++i) {
            auto o=Loot(q,coefficient);
            ++tiersSeen[defs[o.index].tier];
            stacks+=o.count;
        }
        return std::pair{tiersSeen,stacks};
    };
    rng.seed(173);
    auto [early,a]=odds(-1,1);
    auto [late,b]=odds(-1,20);
    auto [boss,c]=odds(.68,1);
    auto [night,d]=odds(1,1);
    CHECK(early[0]>40000 && late[0]>25000 && late[0]<early[0] && a==50000 && b>=100000);
    CHECK(boss[3]>early[3] && night[3]>boss[3] && night[0]==0 && d>=c);
    Clear();
    progress::Sample sample;
    sample.inExpedition=true;
    progress::Update(sample,.1);
    flags={30008202};
    eventFlags.insert(kGreatHollowFlag);
    static bool key = true;
    SetInteract([](bool near_){ return near_ && key; });
    DropReward({},.5f);
    Tick(.1f);
    CHECK(live.drops.empty() && inv.owned.empty());
    eventFlags.erase(kGreatHollowFlag);
    Tick(.1f);
    eventFlags.insert(flags[0]);
    Tick(.1f);
    auto once=Snapshot();
    CHECK(!inv.owned.empty());
    eventFlags.erase(flags[0]);
    Tick(.1f);
    eventFlags.insert(flags[0]);
    Tick(.1f);
    CHECK(once==Snapshot());
    Clear();
    enemies.insert(2);
    rewards[2]=6110001;
    world={{2,false,2,1000,1000,{}}};
    Grant({0,2});
    Grant({5,2});
    Tick(.1f);
    CHECK(activeEffects.size()==1);
    world[0].hp-=100;
    Tick(.1f);
    CHECK(world[0].hp==891); // Effective(2) = 1.62 x (2 x 0.8% + 4%)
    Tick(.1f);
    CHECK(world[0].hp==891);
    world[0].hp=0;
    Tick(.1f);
    CHECK(!live.messages.empty());
    auto after=Snapshot();
    Tick(.1f);
    CHECK(after==Snapshot());
    Clear();
    Grant({31,1});
    Tick(.1f);
    playerHp=100;
    Tick(.1f);
    CHECK(playerHp==700 && inv.owned.empty());
    Grant({31,1});
    playerHp=0;
    Tick(.1f);
    CHECK(playerHp==0 && inv.owned.size()==1);
    playerHp=1000;
    Clear();
    Tick(.1f);
    CHECK(activeEffects.empty());
    // A boss keeps its last point of health for the player; a body that carries another fight is never written.
    world={{2,false,2,1000,1000,{}}};
    Grant({0,2000});
    Tick(.1f);
    world[0].hp=900;
    Tick(.1f);
    CHECK(world[0].hp==1);
    world={{2,false,2,1000,1000,{}}};
    SetCarrier([](uintptr_t){return true;});
    Tick(.1f);
    world[0].hp=900;
    Tick(.1f);
    CHECK(world[0].hp==900);
    auto paid=inv.owned.size()+live.drops.size();
    world[0].hp=0;
    Tick(.1f);
    CHECK(inv.owned.size()+live.drops.size()==paid);
    world[0].hp=900;
    Tick(.1f);
    CHECK(inv.owned.size()+live.drops.size()==paid);
    world[0].hp=0;
    Tick(.1f);
    Tick(.1f);
    CHECK(inv.owned.size()+live.drops.size()==paid+1);
    Tick(.1f);
    CHECK(inv.owned.size()+live.drops.size()==paid+1);
    SetCarrier(nullptr);
    Clear();
    Tick(.1f);
    DropReward({10,0,0},1);
    Tick(.1f);
    CHECK(live.drops.size()==1 && inv.owned.empty());
    key=false;
    Recenter(-10,0);
    Tick(.1f);
    CHECK(live.drops.size()==1 && inv.owned.empty());  // in reach, but it is the player's choice
    key=true;
    Tick(.1f);
    CHECK(live.drops.empty() && !inv.owned.empty());
    Clear();
    Tick(.1f);
    // a chest lays its item down beside the player; two never lie in one spot
    key=false;
    eventFlags.erase(flags[0]); Tick(.1f);
    inv.opened.clear(); scan={}; Tick(.1f);
    eventFlags.insert(flags[0]); Tick(.1f);
    DropReward(live.drops.at(0).pos,.5f);
    CHECK(live.drops.size()==2 && inv.owned.empty() && live.drops[0].away<kReach);
    CHECK(std::hypot(live.drops[0].pos.x-live.drops[1].pos.x,live.drops[0].pos.z-live.drops[1].pos.z)>.5f);
    // a night's reward that is left behind still arrives, a chest's does not
    live.drops[1].keep=true; live.drops[0].life=live.drops[1].life=.05f;
    Tick(.1f);
    CHECK(live.drops.empty() && inv.owned.size()==1);
    key=true;
    Clear();
    for (int k=0;k<3;++k) Tick(.1f);  // a tick counts .25 s at most: the next one must reach the .35 s poll
    for (size_t j=0;j<defs.size();++j) Grant({j,123});
    inv.barrier=240;
    Tick(.4f);
    CHECK(activeEffects.size()==4);
    ImGui::CreateContext();
    auto& io=ImGui::GetIO();
    io.IniFilename=nullptr;
    io.LogFilename=nullptr;
    unsigned char* pixels;
    int width, height;
    io.Fonts->GetTexDataAsRGBA32(&pixels,&width,&height);
    for (float w : {1280.f,1920.f,2560.f}) {
        io.DisplaySize={w,w*9/16};
        ImGui::NewFrame();
        Draw(nullptr, w>1500 ? 7 : 0);  // with and without the picture atlas
        auto* dl=ImGui::GetBackgroundDrawList();
        CHECK(dl->VtxBuffer.Size>1000);
        for (auto& v : dl->VtxBuffer) {
            CHECK(v.pos.x>0 && v.pos.x<w);
            CHECK(v.pos.y>0 && v.pos.y<io.DisplaySize.y*.5f);
        }
        ImGui::Render();
    }
    ImGui::DestroyContext();
    eventFlags.insert(202);
    Tick(.1f);
    CHECK(activeEffects.empty() && hud.tiles.empty());
    eventFlags.erase(202);
    std::cout<<"Stack, snapshot, steal, budget, odds, observer, chest, boss, rescue and cleanup checks passed\n";
}

void CheckNative(const Json& catalog,const std::filesystem::path& root) {
    auto broken=catalog;
    broken["items"].back()["row"]=1970000000;
    bool rejected=false;
    try { Catalog(broken); } catch (const std::runtime_error&) { rejected=true; }
    CHECK(rejected);
    Catalog(catalog);
    Clear();
    std::set<int> ids;
    for (const auto& i:defs) if (i.row) {
        int levels=i.effect=="cast"?50:1;
        for (int n=1;n<=levels;++n) {
            CHECK(ids.insert(i.Payload(n)).second);
            if (n>1) CHECK(i.Delay(n)<i.Delay(n-1));
        }
        CHECK(i.Payload(maxCount)==i.Payload(levels));
    }
    std::ifstream file(root/"extracted/daybreak/items/rows.json");
    if (file) {
        std::set<std::pair<std::string,int>> rows;
        auto doc=Json::parse(file);
        for (auto& r:doc.at("rows")) {
            std::string table=r.at("param");
            int row=r.at("id");
            CHECK(rows.emplace(table,row).second);
            if (table=="SpEffectParam") ids.erase(row);
            if (table=="Bullet" && r.at("copy_from")==40000010)
                CHECK(r["set"]["numShoot"]==std::min(9,3+int(std::floor(1.5*(Effective((row%10000)/100+1)-1)+.5))));
        }
        CHECK(ids.empty() && rows.contains({"NpcParam",pageNpc}));
    }
    Restore({{"version",1},{"owned",{{"gear",2},{"notch",9}}},{"stolen",{{"awl",3}}},{"loop",1}});
    ReturnStolen();
    CHECK(inv.owned.size()==3 && inv.owned.at("gear")==2 && inv.owned.at("awl")==3);
    Clear();
    world={{2,false,2,10000,10000,{}}};
    requests.clear();
    inv.owned={{"caldera",2},{"phalanx",50},{"cinderveil",1}};
    Recalculate();
    activeEffects={8450000,8530100};
    Combat(.1f,1,{},1000,1000);
    CHECK(requests==std::vector<int>{1970020049});
    Combat(.1f,1,{.7f,0,0},900,1000);
    CHECK(requests.size()==3 && requests.back()==1970000001 && activeEffects.contains(99994401));
    CHECK(Steal(53)==53);
    Sync(1,true);
    CHECK((activeEffects==std::set<int>{8450000,8530100}));
    ReturnStolen();
    Combat(.1f,1,{1.4f,0,0},900,1000);
    CHECK(requests.size()==3);
    Recenter(0,0);
    live.cooldown.clear();
    Combat(.1f,1,{2.1f,0,0},900,1000);
    CHECK(requests.size()==4 && requests.back()==1970020049);
    activeEffects.clear();
    Clear();
    CHECK(!pagesEnabled);
    for (auto index:pools[2]) CHECK(defs[index].id!="page");
    inv.owned["page"]=50;
    CHECK(ReservePages(3,true)==0);
    pagesEnabled=true;
    Recalculate();
    CHECK(ReservePages(0,true)==0 && ReservePages(1,true)==1 && ReservePages(5,false)==1);
    CHECK(ReservePages(5,true)==2 && Strength(50,18)==60 && Strength(1,1)==1 && Strength(2,2)==4);
    eventFlags.insert(7500);
    world.clear();
    engine::Spawner creator;
    auto step=[&](bool blocked=false) {
        uintptr_t out=0;
        creator.poll(out,nullptr);
        Pages(.25f,creator,out,blocked,true);
    };
    step();  // consume the previous clear
    step();
    CHECK(pending==0);
    Recenter(100,0);
    step();
    CHECK(pending==-1 && !pages[0].actor.chr && !world.back().chr);
    ReservePages(5,true);
    for (int k=0;k<9;++k) step();
    CHECK(pages[0].actor.valid() && pages[1].actor.valid());
    auto& first=world.at(pages[0].actor.chr-2);
    CHECK(first.npcParam==pageNpc && pages[0].strength==99994500+Strength(50,Progress().coefficient));
    first.pos.x=25;
    step(); step();
    CHECK(warps==1);
    first.pos.x=10;
    for (int k=0;k<22;++k) step();
    CHECK(warps>=2);
    // Even an erroneous manifest entry cannot turn this actor into loot.
    enemies.insert(pageNpc);
    rewards[pageNpc]=6110001;
    Combat(.1f,1,{},1000,1000);
    first.hp=0;
    Combat(.1f,1,{},1000,1000);
    CHECK(live.hp.empty() && live.drops.empty() && inv.owned.size()==1);
    step();
    CHECK(pages[0].wait==30 && !pages[0].actor.chr);
    for (int k=0;k<119;++k) step();
    CHECK(pending<0);
    step(); step();
    CHECK(pages[0].actor.valid());
    auto snap=Snapshot();
    CHECK(snap["owned"]["page"]==50 && !snap.contains("actor"));
    step(true);
    CHECK(!pages[0].actor.chr && !pages[1].actor.chr);
    for (uint32_t f : {7504u,6000u,kGreatHollowFlag,202u}) {
        eventFlags.insert(f);
        for (int k=0;k<6;++k) step();
        CHECK(pending==-1 && !pages[0].actor.chr && !pages[1].actor.chr);
        eventFlags.erase(f);
        for (int k=0;k<6;++k) step();
        CHECK(pages[0].actor.valid() && pages[1].actor.valid());
    }
    progress::Sample state;
    progress::Update(state,.1);
    step();
    CHECK(!pages[0].actor.chr && !pages[1].actor.chr);
    state.inExpedition=true;
    state.loop=2;
    progress::Update(state,.1);
    Tick(.1f);
    step();
    CHECK(inv.loop==2 && inv.owned.at("page")==50);
    ReservePages(5,true);
    for (int k=0;k<7;++k) step();
    CHECK(pages[0].actor.valid() && pages[1].actor.valid());
    CHECK(Steal(50)==50);
    step();
    CHECK(!pages[0].actor.chr && !pages[1].actor.chr);
    eventFlags.erase(7500);
    pagesEnabled=false;
    Clear();
    std::cout<<"Native payload IDs, cooldowns, Page lifecycle, exclusion and budget passed\n";
}


void Simulate(const Json& config) {
    auto coeff=progress::Constants::FromJson(config);
    auto scaling=loop::Config::FromJson(config).scaling;
    std::array<std::vector<double>,6> results;
    std::array<double,6> stacks{}, strike{};
    constexpr int runs = 101;
    std::cout<<"30 min per loop, 6 chests / 3 field / 1 invasion / 3 night. 200 damage strikes, 2/s, single target\n"
             <<"101 runs. Loop meanStacks meanStrike DPS_p10 medianDPS DPS_p90 coefficient commonHP bossHP\n";
    for (int seed=0;seed<runs;++seed) {
      rng.seed(20261223+seed);
      Clear();
      for (int l=1;l<=6;++l) {
        double time=(l-1)*1800.;
        for (double q : {-1.,-1.,.68,-1.,.5,.68,1.,-1.,-1.,.68,-1.,1.,1.})
            Grant(Loot(q,progress::Coefficient(coeff,time+=1800./13,l)));
        Count n=0;
        for (auto& [_,k] : inv.owned) n+=k;
        // Repeat the actual combat step, including delayed bleeds and chain
        // coefficients. Exclude rune value, kill effects, thorns and AoE adds.
        world={{2,false,2,1000000000,1000000000,{}}};
        live={};
        requests.clear();
        activeEffects.clear();
        simulatedDamage=0;
        Combat(.05f,1,{},playerHp,1000);
        for (int t=0;t<1200;++t) {
            world[0].hp-=std::exchange(simulatedDamage,0);
            if (t%10==0) world[0].hp-=200;
            Combat(.05f,1,{},playerHp,1000);
        }
        results[l-1].push_back((1000000000-world[0].hp)/24000.);
        stacks[l-1]+=double(n)/runs;
        strike[l-1]+=(stats.power+stats.flat/200)/runs;
      }
    }
    for (int l=1;l<=6;++l) {
        auto c=progress::Coefficient(coeff,l*1800.,l);
        auto& d=results[l-1];
        std::sort(d.begin(),d.end());
        CHECK(d[10]>1 && d[90]<100 && (l!=6 || d[50]>10));
        std::cout<<std::format("{} {:.1f} {:.2f} {:.2f} {:.2f} {:.2f} {:.2f} {:.2f} {:.2f}\n",
            l,stacks[l-1],strike[l-1],d[10],d[50],d[90],c,loop::BoostFor(scaling,l,c,100).hp,loop::BoostFor(scaling,l,c,5000).hp);
    }
}
}
int main(int argc,char** argv) try {
    CHECK(argc==2);
    auto path=std::filesystem::path(argv[1])/"data/poopreign";
    using namespace nbl::poopreign::items;
    Catalog(Json::parse(std::ifstream(path/"items.json")));
    ready=true;
    Check();
    CheckNative(Json::parse(std::ifstream(path/"items.json")),argv[1]);
    Simulate(Json::parse(std::ifstream(path/"roguelike.json")));
} catch (const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
