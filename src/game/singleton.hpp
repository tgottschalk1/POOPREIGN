#pragma once
// Runtime singleton registry: runs the from-singleton scan over the live .text, then names FD4 singletons
// through the game's own reflection getter once the game has initialised them.
#include <cstdint>
#include <string>

namespace nbl::game::singletons {

// Blocks (polling) until the game's system init flag is set and FD4 singletons can be named.
// Returns false on timeout or if the scan finds nothing. Call from a background thread, never the game thread.
bool Initialize(uint32_t timeoutMs);

// Address of the `T*` static for the named singleton (0 if unknown). Read it each time: it can change.
uintptr_t StaticAddress(const std::string& name);
// Current instance pointer (0 if unknown or not yet created).
uintptr_t Instance(const std::string& name);

size_t Count();
size_t DerivedCount();
size_t Fd4Count();

}  // namespace nbl::game::singletons
