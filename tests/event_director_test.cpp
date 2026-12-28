#include "poopreign/event_director.hpp"
#include "poopreign/nightlord_preview.hpp"
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <stdexcept>

using nbl::poopreign::events::EventDirector;
using nbl::poopreign::NightlordPreview;
using Json=nlohmann::json;
int failures=0;
void Check(bool ok,const char* what){if(!ok){++failures;std::printf("FAIL %s\n",what);}}
Json Entry(const char* id,double weight=1) {
    return {{"id",id},{"name",id},{"status","READY"},{"enabled",true},{"weight",weight},{"days",{1,2}},
            {"min_loop",1},{"max_loop",0},{"max_per_expedition",100},{"cooldown_s",0},{"timeout_s",300}};
}
Json Config(double chance=1) {
    return {{"schema",1},{"enabled",true},{"policy",{{"first_check_s",0},{"global_cooldown_s",0},
             {"failed_check_bonus",0},{"max_check_chance",1},{"max_events_per_expedition",100},{"max_events_per_day",100}}},
            {"schedule",Json::array({{{"min_loop",1},{"day",1},{"interval_min_s",10},{"interval_max_s",20},{"chance",chance}},
                                     {{"min_loop",1},{"day",2},{"interval_min_s",10},{"interval_max_s",20},{"chance",chance}}})},
            {"entries",Json::array({Entry("invasion.a"),Entry("invasion.b",3)})}};
}
EventDirector::Context Context(){EventDirector::Context c;c.available=c.expedition=c.daytime=c.permitted=true;c.eligible={"invasion.a","invasion.b"};return c;}
int main(int argc,char** argv) {
    {
        EventDirector d(1);d.Configure(Config());auto c=Context();c.permitted=false;
        d.Tick(100,c);Check(d.Checks()==0 && !d.TakeRequest(),"guests/unverified authority cannot roll");
        c.permitted=true;c.available=false;d.Tick(100,c);Check(d.Checks()==0,"loading cannot advance checks");
        c.available=true;c.blocked=true;d.Tick(100,c);Check(d.Checks()==0,"boss/native event defers a check");
        c.blocked=false;c.eligible.clear();auto state=d.Save();d.Tick(100,c);
        Check(d.Checks()==0 && d.Save()["rng"]==state["rng"],"no eligible events consumes no chance randomness");
        c.eligible={"invasion.a"};d.Tick(1000,c);
        auto selected=d.TakeRequest();Check(selected && selected->id=="invasion.a" && d.Checks()==1,"one eligible event selected; a long frame cannot burst many checks");
        d.Tick(100,c);Check(d.Checks()==1 && !d.TakeRequest(),"one major event at a time");
        d.Finish(true,"test death observations");Check(d.Completed()==1,"confirmed completion recorded once");
        d.Finish(true,"duplicate");Check(d.Completed()==1,"duplicate completion is inert");
    }
    {
        EventDirector original(417),restored(999);auto cfg=Config(.35);original.Configure(cfg);restored.Configure(cfg);auto c=Context();
        original.Tick(20,c);if(original.TakeRequest())original.Finish(true,"test");
        restored.Load(original.Save());
        for(int n=0;n<40;++n) {
            original.Tick(20,c);restored.Tick(20,c);
            auto a=original.TakeRequest(),b=restored.TakeRequest();
            Check(bool(a)==bool(b) && (!a || a->id==b->id),"saved independent random state resumes the same next checks");
            if(a)original.Finish(true,"test");if(b)restored.Finish(true,"test");
        }
        Check(original.Save()==restored.Save(),"check history and RNG round-trip without a map seed");
    }
    {
        auto cfg=Config();cfg["policy"]["max_events_per_expedition"]=1;
        EventDirector d(1);d.Configure(cfg);auto c=Context();d.Tick(30,c);d.TakeRequest();
        EventDirector resumed(2);resumed.Configure(cfg);resumed.Load(d.Save());
        Check(resumed.Active().empty() && resumed.Started()==1 && resumed.Completed()==0 && !resumed.TakeRequest(),"restart interrupts an active event without replay or victory");
        resumed.Tick(60,c);Check(resumed.Checks()==1,"reload does not reset the expedition cap");
        c.available=false;c.expedition=false;resumed.Tick(10,c);c.available=c.expedition=true;resumed.Tick(30,c);
        Check(resumed.Started()==1,"temporary load/unavailable state does not reset caps");
        c.expedition=false;resumed.Tick(1,c);c.expedition=true;resumed.Tick(30,c);
        Check(resumed.Checks()==1 && resumed.TakeRequest().has_value(),"actual return to hub starts a fresh expedition");
    }
    {
        auto cfg=Config(0);cfg["schedule"].push_back({{"min_loop",4},{"day",2},{"interval_min_s",10},{"interval_max_s",10},{"chance",1}});
        EventDirector d(22);d.Configure(cfg);auto c=Context();d.Tick(30,c);
        Check(!d.TakeRequest() && d.Checks()==1,"zero chance fails the early check");
        c.loop=4;c.day=2;d.Tick(30,c);Check(d.TakeRequest().has_value(),"later-loop/day rule overrides the early rule");
        c.daytime=false;d.Tick(1,c);Check(d.Active().empty() && d.Completed()==0,"night transition interrupts without victory");
    }
    {
        auto cfg=Config();cfg["policy"]["global_cooldown_s"]=60;cfg["policy"]["max_events_per_day"]=1;
        EventDirector d(3);d.Configure(cfg);auto c=Context();d.Tick(30,c);d.TakeRequest();d.Finish(false,"spawn failed");
        d.CheckSoon();d.Tick(30,c);Check(d.Checks()==1,"cooldown and daily limit block another roll");
        c.day=2;d.Tick(30,c);Check(d.TakeRequest().has_value(),"next day has its own event budget");
    }
    {
        EventDirector d(7);d.Configure(Config());auto c=Context();int a=0,b=0;
        for(int n=0;n<800;++n) {
            d.Tick(30,c);auto r=d.TakeRequest();if(r){if(r->id=="invasion.a")++a;else ++b;d.Finish(true,"test");}
            d.EndExpedition();
        }
        Check(a>140 && a<260 && b>540 && b<660,"weights select approximately 1:3 among successful checks");
        auto invalid=Config();invalid["schedule"][0]["interval_min_s"]=30;
        bool rejected=false;try{d.Configure(invalid);}catch(const std::exception&){rejected=true;}
        Check(rejected,"invalid scheduling ranges fail validation");
    }
    {
        // The invasion runner counts required source phases and actual observed
        // bodies. A missing body or an unspawned future phase cannot clear it.
        Json graph={{"design","invasion.test"},{"name","Test invasion"},
          {"required_members",{{"root",{"root","phase"}}}},
          {"required_member_counts",{{"root",{{"root",1},{"phase",1}}}}},
          {"segments",Json::array({{{"index",0},{"round",0},{"gate",{{"kind","start"}}},{"delay_s",2},
                                    {"actors",Json::array({{{"id","root"},{"count",1}}})}}})},
          {"rounds",Json::array({{{"name","Test invasion"},{"segments",{0}}}})}};
        NightlordPreview runner;std::string why;
        Check(runner.Start(graph,{0,0,0},&why,"invasion"),"invasion namespace uses isolated actor choreography");
        runner.Tick(1,{});Check(runner.TakeSpawns().empty(),"wave delay waits before spawning");
        runner.Tick(1,{});auto orders=runner.TakeSpawns();Check(orders.size()==1,"wave releases at its delay");
        const auto group=orders.at(0).group;
        runner.Tick(.1f,{{group,"root",1,100,100,false,{}}});
        runner.Tick(.1f,{{group,"root",1,0,100,false,{}}});
        Check(runner.Running() && !runner.Completed(),"root death alone cannot skip an unseen required phase");
        runner.Tick(.1f,{{group,"phase",2,200,200,false,{}}});
        runner.Tick(.1f,{});Check(runner.Running(),"unloaded living phase is not a death");
        runner.Tick(.1f,{{group,"phase",2,0,200,false,{}}});
        Check(!runner.Running() && runner.Completed(),"all observed required phase deaths clear the invasion");
    }
    if(argc>1) {
        std::ifstream in(std::filesystem::path(argv[1])/"data/poopreign/invasions_runtime.json");
        Json shipped;in>>shipped;EventDirector d(1);d.Configure(shipped);
        Check(d.Document().at("entries").size()>0,"shipped disabled example compiles for authoring");
        auto c=Context();c.eligible={"invasion.example_pillagers"};d.Tick(3600,c);
        Check(d.Checks()==0 && !d.TakeRequest(),"shipped draft example never enters automatic selection");
    }
    std::printf("Runtime invasion director: %d failure(s)\n",failures);return failures?1:0;
}
