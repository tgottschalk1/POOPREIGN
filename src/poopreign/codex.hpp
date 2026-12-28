#pragma once
// The codex menu's choices and notes, without any drawing (src/lab/codex_menu.cpp): which games are switched off, which
// entries or games the player flagged and why. docs/CODEX.md
// The choice is one mask: low half enemies, high half weapons, a set bit = off. loop_run.cpp writes it into the tables in the
// Roundtable Hold; from then on it stays the same for that expedition. In co-op the leader's choice counts.
#include <array>
#include <cstdint>
#include <filesystem>
#include <mutex>
#include <string>
#include <string_view>
#include <vector>

namespace nbl::poopreign::codex {
// The order is the bit order of tools/daybreak/loop_tables.py (ENEMY_GROUPS, WEAPON_GROUPS); loop_run.cpp compares them.
inline constexpr std::array<const char*, 18> kEnemies{"nightreign", "daybreak", "eldenring", "ds1", "ds2", "ds3", "bloodborne", "sekiro", "lotf",
    "mhw", "ror2", "hd2", "minecraft", "valheim", "hollowknight", "silksong", "terraria", "memes"};
inline constexpr std::array<const char*, 7> kWeapons{"base", "nightwatch", "strikes", "mhw", "minecraft", "valheim", "eldenring"};
int Group(std::string_view registryId);                 // bit of "ror2.titan"; -1 = helper that belongs to no game
int BitOf(bool weapons, std::string_view group);        // -1 = unknown
constexpr uint64_t Mask(bool weapons, int bit) { return uint64_t(1) << (bit + (weapons ? 32 : 0)); }

struct Note { std::string key, title, text; int loop = 1; bool sent = false; };   // key: "enemy:ror2.titan", "game:ror2", "weapon:mc_trident", "weapons:mhw", "general"
class Store {
public:
    bool Load(const std::filesystem::path& file);
    bool Save(const std::filesystem::path& file) const;
    uint64_t off = 0;
    std::vector<Note> notes;
    const Note* Find(std::string_view key) const;
    void Put(Note n);                                   // an empty text is a flag without words
    void Remove(std::string_view key);
    std::string Report(std::string_view version) const; // plain text for the developer: no names, nothing about the PC
};

// ---- runtime
void Init(const std::wstring& root, std::string version);
Store Get();
void SetOff(bool weapons, int bit, bool off);
void SetAll(uint64_t off);
void Flag(Note n);
void Unflag(std::string_view key);
void Use(uint64_t mask);                                // game thread, in the Hold: what this run plays with from now on
uint64_t Off();                                         // what this run plays with
bool Allowed(std::string_view registryId);
struct Sent { bool busy = false, ok = false; std::string text; };
void Send();                                            // file + clipboard, and the address if data/codex/feedback.json has one
Sent Status();
bool Online();                                          // an address is set
}  // namespace nbl::poopreign::codex
