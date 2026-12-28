#pragma once
// POOPREIGN in the running game: loads the gamemode data (data/poopreign) and the run state (state/poopreign_run.json),
// plans each loop (poopreign/planner) and writes the plan into the expedition's own regulation tables (game/params)
// before the game generates an expedition:
//   MapPatternSet             night{1,2}BossModifier1..16 -> the planned Night 1 / Night 2 boss (every pattern set)
//   LotResultSmallBaseAndSpot field boss slots -> the planned field boss pieces; POI rows -> the planned enemy
//                             variation of their tile; night horde rows -> the planned horde pieces (every pattern)
// The plan is applied again whenever the loop changes (Continue) and the vanilla values are restored when POOPREIGN
// is switched off. Loop / phase tracking and the Continue / Conclude decision live here too (docs/POOPREIGN.md).
#include <string>
#include <vector>
#include "poopreign/director.hpp"

namespace nbl::lab { struct BossDef; }

namespace nbl::poopreign::game {

void Init(const std::wstring& root);
void Tick(float dt);  // game thread
void SetRoster(const std::vector<nbl::lab::BossDef>& roster);
void Recenter(float dx, float dz);

// overlay (render thread): a copy of the state
struct View {
    bool enabled = false, paramsReady = false, applied = false, decisionPending = false;
    bool nativePackage = false;
    std::string nativeStatus;
    int loop = 1;
    std::string phase, runId, status, nightlord, night1, night2, where;
    int fieldBosses = 0, poi = 0, hordes = 0, poiExtra = 0, roamingMax = 0;
    float targetDifficulty = 0, eliteChance = 0, roamingInterval = 0;
    float daySpeed = 1;
    bool clockAvailable = false, skippingNight = false;
    std::string clockStatus;
    std::vector<std::pair<std::string,std::string>> eligibleNight1, eligibleNight2;
    std::string forcedNight1, forcedNight2;
    size_t paramsChanged = 0;
    // the running DLL encounter with a health bar (night / field boss / POI miniboss): one bar over all its actors
    std::string barName;
    int barHp = 0, barMaxHp = 0, encountersActive = 0;
    std::vector<std::string> errors, recent;
    // endless run of the Daybreak addon (loop_run): clockLine = small line in an expedition, notice = large text
    bool endless = false, canEnd = false;
    std::string clockLine, notice;
};
View Snapshot();

// commands (any thread): queued for the game thread
enum class Command { NewRun, Continue, Conclude, NightlordDefeated, Reapply, Restore, Toggle, Census,
                     TimeNormal, Time2, Time5, Time10, SkipNight, ForceNight1, ForceNight2 };
void Push(Command c, const std::string& argument = {});

// DLL-spawned encounters (night / field boss takeovers, POI groups, roaming groups - poopreign/director): the gamemode
// asks, the lab spawns them as world actors (registry characters with their controllers, phases, companions and summons)
// and reports every actor back (group, id, health, position; queued ones as pending)
struct SpawnRequest { std::string id; float x = 0, y = 0, z = 0; std::string group; };
std::vector<SpawnRequest> TakeSpawns();
void ReportWorld(std::vector<WorldActor> actors);
void SpawnFailed(const std::string& group, const std::string& reason);
std::vector<std::string> TakeCancellations();
float WorldAcquisitionRange();  // open-world cap; source controllers keep their own combat/perception rules

}  // namespace nbl::poopreign::game
