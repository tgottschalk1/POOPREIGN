#pragma once
#include <string>
#include <vector>
#include "poopreign/nightlord_preview.hpp"

namespace nbl::lab { struct BossDef; }
namespace nbl::poopreign::invasions {
void Init(const std::wstring& root);
void SetRoster(const std::vector<nbl::lab::BossDef>& roster);
void Tick(float dt,bool suspended);
void ReportWorld(std::vector<NightlordPreview::Body> bodies,int otherDebugActors=0);
std::vector<SpawnOrder> TakeSpawns();
std::vector<std::string> TakeCancellations();
void SpawnFailed(const std::string& group,const std::string& reason);
void Recenter(float dx,float dz);
bool Assembling(const std::string& group);
enum class Command { Reload, Check, Stop };
void Push(Command command,const std::string& argument={}); // endless run, Check: start this invasion now ("" = any)
struct View {
    bool enabled=false,active=false;
    int available=0,checks=0,started=0,completed=0;
    double nextCheck=0;
    std::string status,notice;
    std::optional<NightlordPreview::Bar> bar;
    // the endless run (raid_runtime.cpp)
    struct Count {std::string name;int alive=0,total=0;};
    bool endless=false,warning=false;
    float noticeLeft=0;
    std::string title;
    std::vector<Count> bars;
};
View Snapshot();
}
