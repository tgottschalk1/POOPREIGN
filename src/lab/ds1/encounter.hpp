#pragma once

// DS1 encounter policy only. Deliberately not in CMake/the live lab while the
// owner runs parallel Valheim development. No engine pointers or position writes.
#include <array>
#include <vector>

namespace nbl::lab::ds1 {

struct Point { float x = 0, y = 0, z = 0; };
enum class Operation { Spawn, Despawn, Play, Visible, SharedHealth, Complete };
// Slot IDs belong to this encounter generation, never to another lab encounter.
// Spawn must be acknowledged with Spawned only after a successful engine spawn.
struct Command {
    Operation operation;
    int slot = -1;
    int sourceNpc = -1;
    int sourceThink = -1;
    int animation = -1;
    Point point;
    float value = 0;
};

// Source: m16 MSB spawner 1603000 (40s, 4 slots), EMEVD 11605392,
// 11605350, and NpcParam 539000/539001. Damage must come from the damage
// event, including overkill, not a before/after HP sample that truncates it.
class FourKings {
public:
    void Start(float sharedHp, std::array<Point, 4> positions);
    void Tick(float dt, bool paused);
    void Spawned(int slot, bool success);
    void Damaged(int slot, float damage);
    void Depleted(int slot);
    void Stop();
    float Health() const { return health_; }
    std::vector<Command> TakeCommands();
private:
    void Spawn(int slot);
    bool active_ = false;
    float health_ = 0, elapsed_ = 0;
    std::array<bool, 4> alive_{}, pending_{}, occupied_{};
    std::array<Point, 4> positions_{};
    std::vector<Command> commands_;
};

// Seven original pairs use thirteen regions 1302600..1302612; the final pair
// shares 1302606. The <=30% HP event dismisses them, then spawns FOUR pairs
// in a different layout (eight clones), once. Positions are supplied
// from layout.json relative to the lab anchor, with ground placement by the host.
// Source ESD request 700 summons, 600 hides the boss, 710 dismisses a clone.
// source NPC 332001 has 1 HP and think 332001, not the caster's normal AI.
class Pinwheel {
public:
    void Start(std::array<Point, 14> clonePositions, std::array<Point, 8> frenzyPositions,
               std::array<Point, 7> destinations);
    void Tick(float dt, bool paused);
    // randomPair is an unbiased integer 0..6 supplied by the host's existing RNG.
    // Signals are source ESD requests from TAE231. Deliver once per crossing,
    // never per frame. Native TAE300 is not an equivalent event conversion.
    void Signal(int slot, int event, int randomPair);
    void HealthRatio(float ratio);
    void Spawned(int slot, bool success);
    void CloneGone(int slot);
    void AcknowledgeTeleport();
    void Stop();
    std::vector<Command> TakeCommands();
private:
    void Pair(int pair);
    void Reappear();
    bool active_ = false, frenzy_ = false, dismissOldWave_ = false, frenzyWaveSpawned_ = false;
    bool hidden_ = false, teleportAcknowledged_ = false;
    float hiddenTime_ = 0;
    int destination_ = 0;
    std::array<bool, 14> alive_{}, pending_{};
    std::array<Point, 14> clonePositions_{};
    std::array<Point, 8> frenzyPositions_{};
    std::array<Point, 7> destinations_{};
    std::vector<Command> commands_;
};

// Nito's six guards are existing arena residents, not an unlimited summon spell.
// Source initial activation is staggered at 0/.3/.8/1/1.3/2 seconds.
// Resurrection/divine permanent death and guard perception remain host duties.
class NitoGuards {
public:
    void Start(std::array<Point, 6> positions);
    void Tick(float dt, bool paused);
    void Stop();
    std::vector<Command> TakeCommands();
private:
    bool active_ = false;
    float time_ = 0;
    int next_ = 0;
    std::array<Point, 6> positions_{};
    std::vector<Command> commands_;
};
}
