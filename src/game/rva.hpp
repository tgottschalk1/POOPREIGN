#pragma once
// RVAs for ELDEN RING NIGHTREIGN 1.3.3 (nightreign.exe FileVersion 1.3.3.0, TimeDateStamp 0x69E0DC2A,
// SizeOfImage 0x7C5D600) ONLY. Found by Boss Lab's own static analysis (tools/), see docs/DISCOVERIES.md.
// Every function is checked against its expected first bytes at runtime before it is called (version.cpp).
#include <array>
#include <cstdint>

namespace nbl::game::rva {

inline constexpr uint32_t kExpectedTimeDateStamp = 0x69E0DC2A;
inline constexpr uint32_t kExpectedSizeOfImage = 0x7C5D600;

// void(CSTaskImp*, CSTaskGroupIndex, RecurringTask*) - masked match of ER 1.17.1 0xEB3E50 (48-byte prologue);
// it calls the FD4 singleton get_name (0x2153380) like ER's calls its own.
inline constexpr uint32_t kRegisterTask = 0xFEC580;
inline constexpr std::array<uint8_t, 20> kRegisterTaskPrologue = {0x48, 0x89, 0x5c, 0x24, 0x08, 0x57, 0x48, 0x83, 0xec, 0x40,
                                                                  0x48, 0x8d, 0x4c, 0x24, 0x20, 0x49, 0x8b, 0xd8, 0x8b, 0xfa};

inline constexpr uint32_t kTaskGroupFrameBegin = 0;  // CSTaskGroupIndex::FrameBegin (same as ER)

}  // namespace nbl::game::rva
