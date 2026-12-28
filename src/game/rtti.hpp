#pragma once
// MSVC RTTI lookups in the running game: class name -> vtable address. Nightreign keeps its RTTI, so game objects
// can be recognised by type ("is this pointer a PlayerIns?") instead of by hard-coded offsets. Same algorithm as
// tools/pe_rtti.py (TypeDescriptor -> CompleteObjectLocator -> vtable), which validated it on ELDEN RING.
#include <cstdint>
#include <string>

namespace nbl::game::rtti {

// Absolute address of the primary vtable of `cls` (e.g. "PlayerIns@CS"), 0 if not found. Cached.
uintptr_t Vtable(const std::string& cls);

// True if `obj` is a readable object whose vtable is exactly that of `cls`.
bool Is(uintptr_t obj, const std::string& cls);

}  // namespace nbl::game::rtti
