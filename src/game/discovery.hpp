#pragma once
// Runtime structure discovery (game thread): measures the Layout offsets that differ between ELDEN RING and
// NIGHTREIGN by recognising objects by their RTTI vtables, and logs what it found and how. Re-run after loads.
#include <string>

namespace nbl::game::discovery {

// One pass. Needs WorldChrMan + a loaded player. Returns true once every required offset is known.
bool Run(std::string* report);
bool Complete();

// Developer dump of the CSDebugChrCreator object (hex + annotations) to the log.
void DumpCreator();
void DumpObject(const char* label, uintptr_t obj, size_t size);
// After a spawn: the ChrIns offset holding the requested NpcParam id (Layout.chrNpcParam), -1 if not found.
int FindNpcParamOffset(uintptr_t chr, int32_t npcParam);

}  // namespace nbl::game::discovery
