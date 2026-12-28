#pragma once
// Two (or three) players, each with this mod: what the game's own session cannot carry. docs/COOP.md
// The session itself is the base build server redirector; this link runs beside it over Steam's peer messages, only between
// Steam friends who run the same build with the co-op launcher (rich presence "poopreign"). It carries
//   - the run: seed, loop, Nightlord and clock of the leader, so that both games build the same tables,
//   - damage this mod writes itself (guns, strikes, items, Monster Hunter weapons): the engine does not send that,
//   - the health of bodies each game creates for itself (the crowds of pile-up fights): the same body falls for everybody,
//   - which raid the leader's game started.
// Without the redirector (the solo launcher) nothing here ever runs.
#include <cstdint>
#include <optional>
#include <string>
#include <vector>

namespace nbl::poopreign::coop {
struct Run {
    uint64_t seed = 0;
    int32_t loop = 1, nightlord = -1, previous = -1;
    int32_t stage = 0;       // 0 Hold, 1 expedition, 2 won
    double seconds = 0;
    int32_t adopted = 0;     // taken over from another player: it never leads against a run of one's own
    uint64_t off = 0;        // games the codex menu switched off (low half enemies, high half weapons): the leader's choice counts
};
struct Hit { uint64_t key = 0; int32_t amount = 0; uint8_t puppet = 0; int32_t npc = 0; };   // puppet: key = PuppetKey, else the engine's handle (npc: its row, checked)

// ---- pure, tested offline (tests/coop_test.cpp)
bool Leads(const Run& a, uint64_t idA, const Run& b, uint64_t idB);        // whose run counts: one's own before an adopted one, further loop, lower id
bool Adopt(const Run& mine, const Run& theirs);                            // in the Hold: is the leading run to be taken over now?
bool SameWorld(const Run& a, const Run& b);                                // both out on the same loop of the same run
bool Shared(uint64_t handle);                                              // false: a body one game created for itself, its handle means another body elsewhere
uint64_t PuppetKey(const std::string& group, const std::string& id, int ordinal, uint64_t fight = 0);  // "nightlord_lab#7.s0.a1" on every PC alike; fight: seed and loop
struct Packet { uint64_t build = 0; Run run; uint32_t raid = 0; std::string raidId; std::vector<Hit> hits; };
std::vector<uint8_t> Encode(const Packet& p);
std::optional<Packet> Decode(const uint8_t* data, size_t size);            // nothing for anything malformed

struct Puppet { uintptr_t chr = 0; uint64_t key = 0; int hp = 0; uint64_t handle = 0; };
class Health {                                                             // shared health of bodies every PC has for itself
public:
    std::vector<Hit> Report(const std::vector<Puppet>& now);               // what they lost here since the last call
    void Receive(const Hit& h);                                            // waits until that body exists here, too
    std::vector<std::pair<uintptr_t, int>> Apply(const std::vector<Puppet>& now);  // new health to write
    void Clear() { last_.clear(); waiting_.clear(); }
private:
    std::vector<std::pair<uint64_t, int>> last_, waiting_;
};

// ---- runtime, game thread
void Init(const std::wstring& root);
bool Enabled();                      // the co-op launcher was used
bool Linked();                       // another player's game answered within the last seconds
bool Leader();                       // true alone, too
void SetRun(const Run& r);
std::optional<Run> LeaderRun();      // the run to take over; nothing while leading or alone
void Tick(float dt, bool others);     // others: the game itself says that more players are in the session
void SetPuppets(std::vector<Puppet> now);
void SendRaid(const std::string& id);
std::vector<std::string> TakeRaids();
std::string Status();                // one line for the overlay, empty in solo
}  // namespace nbl::poopreign::coop
