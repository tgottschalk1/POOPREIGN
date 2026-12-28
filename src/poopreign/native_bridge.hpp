#pragma once
// Read-only bridge to native EMEVD-owned actors. Native map/events create,
// activate and complete encounters; the DLL only supplies existing source AI.
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace nbl::poopreign::native {
inline constexpr int32_t kTungHitEffect = 99991002;
inline constexpr int32_t kWorldEngagedEffect = 99991003;
struct Binding {
    int npc = 0;
    std::string registry, slot, encounter;
    uint32_t active = 0, controller = 0, dead = 0;
    int readyEffect = 0;
    float nextPhaseDelay = -1;
    bool required = true;
    bool phase = false;
    bool night = false;
    bool worldBoss = false;
    float acquisitionRange = 12.f;
};
void Init(const std::wstring& root);
bool Installed();
const Binding* Find(int npc);
int SummonNpc(const std::string& registry, int fallback, const std::string& group = {});
bool CanDrive(const Binding& binding, uintptr_t actor = 0);
std::optional<bool> Flag(uint32_t id);
std::string Night(int day);
bool CustomNightlord();
std::string FinalNightlord();
std::string FinalNightlordName();
int FinalMenuRow();
uint64_t Seed();
void Tick(float dt);
int ActiveCount();
const std::string& Status();
} // namespace nbl::poopreign::native
