#pragma once
// The endless run's invasions in the running game (raid_director.hpp on live data). Active only when
// data/poopreign/invasions_active.json exists, which only the Daybreak addon ships; invasion_runtime.cpp hands over then.
#include <string>
#include <vector>
#include "poopreign/invasion_runtime.hpp"

namespace nbl::poopreign::invasions::endless {
bool Init(const std::wstring& root);   // false: no active file, the older invasions run
bool On();
void SetRoster(const std::vector<nbl::lab::BossDef>& roster);
void Tick(float dt, bool suspended);
void ReportWorld(const std::vector<NightlordPreview::Body>& bodies, int otherDebugActors);
std::vector<SpawnOrder> TakeSpawns();
std::vector<std::string> TakeCancellations();
void SpawnFailed(const std::string& group, const std::string& reason);
void Recenter(float dx, float dz);
void Push(Command command, const std::string& argument);
View Snapshot();
}  // namespace nbl::poopreign::invasions::endless
