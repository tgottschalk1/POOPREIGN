#pragma once
// Nightreign struct offsets used by Boss Lab. Every value has a source:
//   [static]  translated from ELDEN RING 1.17.1 by tools/translate_offsets.py (same function, both exes)
//   [er]      ELDEN RING 1.17.1 value (fromsoftware-rs), unverified for Nightreign -> discovery re-measures it
//   [runtime] measured in the running game by game/discovery.cpp (RTTI type checks) - always wins
// data/layout.json can override any field (hot-reloaded with the "reload" command); see docs/DISCOVERIES.md.
#include <cstdint>
#include <string>

namespace nbl::game {

struct Layout {
    // WorldChrMan
    int wcmPlayer = 0x174E8;          // [static] PlayerIns* main player (ER 0x1E508)
    int wcmCreator = -1;              // CSDebugChrCreator* (ER 0x1E648) - [runtime] by RTTI
    // ChrIns
    int chrHandle = 0x08;             // [er] FieldInsHandle (selector | block << 32)
    int chrNpcParam = 0x60;           // [er] i32 NpcParam id
    int playerLockedOn = 0x768;       // PlayerIns: FieldInsHandle of the enemy locked on to (ER 0x6B0) - measured 2026-12-27 with the lab command lockscan
    int chrLockPoint = -1;            // ChrIns: xyz of the lock-on point (ER 0xD0)
    int chrModules = -1;              // ChrInsModuleContainer* (ER 0x190) - [runtime]
    int chrDebugFlags = 0x548;        // [static, 1 vote] ChrDebugFlags u32 (ER 0x538) - reads garbage in game: WRONG
    int chrDebugFlagsVerified = 0;    // 1 = writes allowed (set in data/layout.json once the offset is proven)
    // ChrInsModuleContainer
    int modData = 0x00;               // CSChrDataModule* (ER 0x00) - [runtime] confirms
    int modPhysics = -1;              // CSChrPhysicsModule* (ER 0x68) - [runtime]
    int modTimeAct = -1;              // CSChrTimeActModule* (ER 0x18) - [runtime] by RTTI
    int modEvent = -1;                // CSChrEventModule* (ER 0x58) - [runtime] by RTTI
    int modBehavior = -1;             // CSChrBehaviorModule* (ER 0x28) - [runtime] by RTTI
    // CSChrBehaviorModule playback rate, f32 (ER 0x17C8). PREDICTED: both constructors compared, every field from ER 0x1678
    // on sits 0x50 later in NR. SetAnimationSpeed writes only over a value it knows (1.0 first); -1 switches it off.
    int behaviorAnimSpeed = 0x1818;
    // CSChrEventModule (fromsoftware-rs ER layout)
    int eventRequestAnim = 0x18;      // [er] i32 animation id request (what ForceAnimationPlayback writes)
    int eventIdleAnim = 0x1C;         // [er] i32 idle animation id
    // CSChrTimeActModule: ring of 10 {i32 anim id, f32 time, f32 time2, f32 length, u32 ?} then u32 write index.
    // [runtime] NR entries are 0x14 bytes (ER 0x10) so the index moved to +0xE8 (ER +0xC0): read live 2026-10-04
    int timeActQueue = 0x20;
    int timeActEntrySize = 0x14;
    int timeActWriteIdx = 0xE8;
    // CSChrDataModule
    int dataHp = -1;                  // i32 (ER 0x138) - [runtime] heuristic
    int dataMaxHp = -1;               // i32 (ER 0x13C)
    // CSChrPhysicsModule
    int physPosition = 0x70;          // [er] HavokPosition xyz (ER 0x70) - checked for plausibility
    int physOrientation = 0x50;       // [er, verified M5] quaternion x y z w; yaw 0 faces -Z; writes are applied
    // CSDebugChrCreator (ER fromsoftware-rs layout; Nightreign unverified -> logged hex dump + overrides)
    int creatorSpawn = 0x44;          // bool
    int creatorInit = 0xB0;           // CSDebugChrCreatorInitData
    int creatorLastCreated = 0x1B0;   // ChrIns*
    int initPos = 0x00, initNpcParam = 0x40, initThinkParam = 0x44, initEventEntity = 0x48, initTalkId = 0x4C;
    int initName = 0x50;              // u16[0x20] "c4600"
    int initCharaInit = 0xCC;
    // ChrDebugFlags bits (ER)
    uint32_t flagNoDead = 1u << 1, flagNoDamage = 1u << 2, flagNoHit = 1u << 3, flagNoActions = 1u << 4,
             flagNoMovement = 1u << 5;

    std::string summary() const;
};

Layout& L();                                      // the active layout (game thread)
bool LoadLayoutOverrides(const std::wstring& path, std::string* report);

}  // namespace nbl::game
