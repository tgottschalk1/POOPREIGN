#pragma once
// Keeps the character through the game's own resets between two expeditions (NR 1.3.3, evidence: .agent-reports/loop.md).
// The Hold reset 0x201040, the expedition reset 0x200AF0 and ChangeHero 0x202AA0 (every embark runs it) wipe level,
// runes, weapons, items, flasks and expedition buffs through eight small functions. While a run is carried those eight
// return at once for the main player when called from one of the three; everything else of the resets runs natively.
#include <optional>

namespace nbl::poopreign::loop::carry {
struct Callbacks {
    bool (*returnToHold)() = nullptr;  // the Hold reset starts: true = keep the character
    bool (*keep)() = nullptr;          // any other reset: true = keep it
};
bool Install(const Callbacks& c);      // all hooks or none; false = unknown game version, nothing changed
std::optional<int> Mode();             // GameDataMan play mode: 0 Hold, 1 tutorial, 2 expedition
}  // namespace nbl::poopreign::loop::carry
