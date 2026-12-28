#pragma once
#include <cstdint>
#include <filesystem>
#include <optional>
#include <string>
#include <vector>
#include <nlohmann/json_fwd.hpp>
#include "game/camera.hpp"
#include "game/chr.hpp"
#include "game/spawner.hpp"

struct ImFont;
namespace nbl::poopreign::items {
// Game thread only except Draw. Init is called by the enabled endless run.
void Init(const std::filesystem::path& root);
void Tick(float dt);
void DropReward(nbl::game::Vec3 position, float quality);
void Recenter(float dx, float dz);
void NightlordReward();
nlohmann::json Snapshot();
void Restore(const nlohmann::json& snapshot);
uint64_t Revision();
int Steal(int n);
void ReturnStolen();
void Clear();
void OthersHit(uint64_t handle, int amount);  // co-op: this health was taken for another player, it is no hit of ours
// Bodies that only carry another fight's health (2D arenas: the night's stand-in and the hurt proxies). They count as a
// near foe for the native casts, but no item writes their HP and their HP changes are nobody's hit.
void SetCarrier(bool (*carrier)(uintptr_t));
float StrikePower();  // the owned items' damage factor, for hits that another fight converts itself
bool Give(const std::string& id, int count);  // agent tests: "items give <id> [count]"
// Rewards lie on the ground until the player takes them with the interact key.
void SetInteract(bool (*interact)(bool near));  // called every tick: is something in reach -> was the key pressed just now
struct Lying { nbl::game::Vec3 pos; int tier; float age; };
std::vector<Lying> Lie(std::optional<nbl::game::Camera>& camera);  // render thread: what lies around, for the world pass
void Draw(ImFont* font = nullptr, uint64_t art = 0);  // art: texture of the item pictures, 0 = drawn seals
float HudBottom();  // where the item row ended in the last frame (render thread; 0 = nothing drawn): other HUD goes below it
// Daytime debug actors are kept outside every encounter group. The raid
// director reserves slots before recruiting, including while a Page is dead.
inline constexpr int pageNpc = 99994400;
int ReservePages(int capacity, bool recruiting);
void Pages(float dt, nbl::game::Spawner& creator, uintptr_t created, bool blocked, bool idle);
}
