#include "poopreign/nightlord_preview.hpp"
#include <cstdio>
#include <string>

using namespace nbl::poopreign;
using Json=nlohmann::json;
int failures=0;
void Check(bool condition,const char* message){if(!condition){++failures;std::printf("FAIL %s\n",message);}}
Json Segment(int index,const char* actor,int count,Json gate,int round){return {{"index",index},{"actors",Json::array({{{"id",actor},{"count",count}}})},{"gate",gate},{"round",round}};}
Json Plan(Json segments,Json rounds){return {{"design","custom.nightlord.test"},{"name","Secret encounter"},{"segments",segments},{"rounds",rounds}};}
Json Round(const char* name,Json segments){return {{"name",name},{"segments",segments}};}
int main(){
    {
        NightlordPreview p;std::string error;
        auto graph=Plan(Json::array({Segment(0,"a",2,{{"kind","start"}},0),Segment(1,"b",1,{{"kind","cleared"},{"segments",{0}}},1)}),
                        Json::array({Round("First",{0}),Round("Secret second",{1})}));
        Check(p.Start(graph,{0,0,0},&error),"valid graph starts");
        p.Tick(.1f,{});auto requests=p.TakeSpawns();
        Check(requests.size()==2,"all simultaneous roots requested together");
        Check(p.Assembling(),"phase skip waits for queued, unobserved actors");
        Check(p.Assembling(requests[0].group),"batch stays paused until all roots are observed");
        Check(requests[0].at!=requests[1].at,"root placements do not stack");
        std::vector<NightlordPreview::Body> bodies={{requests[0].group,"a",1,100,100,false,{}},{requests[1].group,"a",2,200,200,false,{}}};
        p.Tick(.1f,{bodies[0]});auto partial=p.CurrentBar();
        Check(partial && partial->hp==100 && partial->maxHp==100,"current batch has a bar while remaining roots assemble");
        p.Tick(.1f,bodies);auto bar=p.CurrentBar();
        Check(!p.Assembling(requests[0].group),"whole batch releases together after creation");
        Check(bar && bar->name=="First" && bar->hp==300 && bar->maxHp==300,"one aggregate bar excludes future boss");
        bodies[0].hp=0;p.Tick(.1f,bodies);bar=p.CurrentBar();
        Check(p.TakeRetirements()==std::vector<std::string>{bodies[0].group},"a genuinely dead family releases its debug slot");
        p.Tick(.1f,bodies);Check(p.TakeRetirements().empty(),"a family retires only once");
        Check(bar && bar->hp==200 && bar->maxHp==300,"dead sibling retains its share of current maximum");
        p.Tick(.1f,{bodies[0]});
        Check(p.TakeSpawns().empty() && p.Running(),"an unloaded living sibling cannot clear the stage");
        bodies[1].hp=0;p.Tick(.1f,bodies);requests=p.TakeSpawns();
        Check(requests.size()==1 && requests[0].id=="b","next boss appears only after both deaths");
        bodies.push_back({requests[0].group,"b",3,500,500,false,{}});p.Tick(.1f,bodies);bar=p.CurrentBar();
        Check(bar && bar->name=="Secret second" && bar->maxHp==500,"next stage has a fresh full bar");
        bodies.back().hp=0;p.Tick(.1f,bodies);Check(!p.Running(),"final genuine death clears the test");
    }
    {
        NightlordPreview p;std::string error;
        auto graph=Plan(Json::array({Segment(0,"parent",2,{{"kind","start"}},0),
                         Segment(1,"child",2,{{"kind","death"},{"segment",0},{"actor","parent"},{"instance",0}},0)}),Json::array({Round("Branches",{0,1})}));
        p.Start(graph,{0,0,0},&error);p.Tick(.1f,{});auto roots=p.TakeSpawns();
        std::vector<NightlordPreview::Body> bodies={{roots[0].group,"parent",1,100,100,false,{4,5,6}},{roots[1].group,"parent",2,100,100,false,{}}};
        p.Tick(.1f,bodies);bodies[0].hp=0;p.Tick(.1f,bodies);auto children=p.TakeSpawns();
        Check(children.size()==2 && bodies[1].hp==100,"per-parent branch preserves the living sibling");
        bodies.push_back({children[0].group,"child",3,100,100,false,{}});p.Tick(.1f,bodies);
        Check(p.Assembling(roots[1].group) && p.Assembling(children[0].group),"overlapping branches and living siblings wait for the same batch");
        bodies.push_back({children[1].group,"child",4,100,100,false,{}});p.Tick(.1f,bodies);
        Check(!p.Assembling(),"all branches resume after the final requested root arrives");
        Check(children[0].at==bodies[0].at,"branch originates at its own parent's death site");
        p.Fail(roots[1].group,"test spawn failure");Check(!p.Running() && p.Status().find("failed")!=std::string::npos,"spawn failure prevents test victory");
    }
    {
        NightlordPreview p;std::string error;
        auto graph=Plan(Json::array({Segment(0,"one",1,{{"kind","start"}},0)}),Json::array({Round("Phases",{0})}));
        graph["source_phases"]["one"]=Json::array({{{"id","one"},{"name","First form"},{"members",{"one"}}},{{"id","two"},{"name","Second form"},{"members",{"two"}}}});
        p.Start(graph,{0,0,0},&error);p.Tick(.1f,{});const auto group=p.TakeSpawns()[0].group;
        p.Tick(.1f,{{group,"one",1,100,100,false,{}}});
        p.Tick(.1f,{{group,"one",1,0,100,true,{}}});
        Check(p.Running(),"pending source successor cannot be mistaken for final death");
        Check(p.TakeRetirements().empty(),"pending source phase keeps its family slot alive");
        p.Tick(.1f,{{group,"one",1,0,100,false,{}},{group,"two",2,250,250,false,{}}});
        const auto bar=p.CurrentBar();Check(bar && bar->name=="Second form" && bar->hp==250 && bar->maxHp==250,"source death-separated phase has its own full health bar");
        p.Tick(.1f,{{group,"one",1,0,100,false,{}},{group,"two",2,0,250,false,{}}});Check(!p.Running(),"source successor death completes its family");
    }
    {
        NightlordPreview p;std::string error;Json segments=Json::array(),rounds=Json::array();
        for(int n=0;n<19;++n){
            const auto gate=n?Json{{"kind","cleared"},{"segments",{n-1}}}:Json{{"kind","start"}};
            segments.push_back(Segment(n,n%2?"boss":"fuling",n%2?1:50,gate,n));rounds.push_back(Round("Current wave",{n}));
        }
        p.Start(Plan(segments,rounds),{0,0,0},&error);
        uintptr_t key=0;int goblins=0,bosses=0;
        std::vector<NightlordPreview::Body> bodies;
        for(int frame=0;frame<60 && p.Running();++frame){
            p.Tick(.1f,bodies);
            auto requests=p.TakeSpawns();
            for(const auto& r:requests){bodies.push_back({r.group,r.id,++key,100,100,false,r.at});r.id=="fuling"?++goblins:++bosses;}
            if(!requests.empty())p.Tick(.1f,bodies);
            for(auto& b:bodies)b.hp=0;
        }
        Check(goblins==500 && bosses==9 && !p.Running(),"all 500 goblins and nine intermission encounters finish without truncation");
        p.Stop();Check(p.TakeSpawns().empty() && !p.CurrentBar(),"stop clears pending requests and HUD");
    }
    {
        NightlordPreview p;std::string error;
        auto graph=Plan(Json::array({Segment(0,"dragon",1,{{"kind","start"}},0),Segment(1,"next",1,{{"kind","cleared"},{"segments",{0}}},1)}),Json::array({Round("Dragon",{0}),Round("Next",{1})}));
        graph["required_members"]["dragon"]={"dragon"};
        p.Start(graph,{0,0,0},&error);p.Tick(.1f,{});auto group=p.TakeSpawns()[0].group;
        p.Tick(.1f,{{group,"dragon",1,500,500,false,{}},{group,"crystal",2,100,100,false,{}}});
        const auto bar=p.CurrentBar();Check(bar && bar->maxHp==500,"optional crystal does not add boss HP");
        p.Tick(.1f,{{group,"dragon",1,0,500,false,{}},{group,"crystal",2,100,100,false,{}}});
        Check(p.TakeSpawns().size()==1 && p.TakeRetirements()==std::vector<std::string>{group},"living optional helper cannot block the next boss or slot retirement");
    }
    {
        NightlordPreview p;std::string error;
        Check(!p.Start(Plan(Json::array({Segment(0,"a",1,{{"kind","released"},{"segment",1}},0)}),Json::array({Round("bad",{0})})),{0,0,0},&error),"future gate reference refuses to start");
    }
    std::printf("Nightlord preview: %s\n",failures?"FAILED":"all checks passed");return failures?1:0;
}
