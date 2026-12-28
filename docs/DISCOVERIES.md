# Discoveries (ELDEN RING NIGHTREIGN 1.3.3)

Target exe: `Game\nightreign.exe` FileVersion 1.3.3.0, TimeDateStamp `0x69E0DC2A`, SizeOfImage `0x7C5D600`
(me3 reports "ELDEN RING NIGHTREIGN 1.03.3.0 Worldwide"). Arxan-protected (two `.text` sections); RTTI kept.

Status legend: **verified** = observed working in game (logs/bosslab_run1.log, logs/bosslab.log, 2026-10-04);
**static** = found offline only; **wrong** = tried and disproven.

## Engine singletons (runtime, verified)
The from-singleton scan (C++ port in `src/game/singleton_scan.cpp`, offline `tools` copy in EldenTD) works
unchanged: 4 derived + 231 FD4 singletons, FD4 name getter at RVA `0x2153380`.

| Singleton | static pointer RVA |
|---|---|
| CSTask | 0x4434000 |
| WorldChrMan | 0x3C0F0A8 |
| SoloParamRepository | 0x3C28880 |
| CSFeMan | 0x3C14A70 |
| CSCamera | 0x3C0B0E8 |
| CSHavokMan | 0x3C1E028 |
| CSEventFlagMan | 0x3C115A8 |
| CSMenuMan | 0x3C149D8 |
| GameDataMan | not found under that name |

## RTTI vtables (runtime = offline, verified)
`tools/pe_rtti.py` finds the same RVAs offline; on ELDEN RING 1.17.1 it reproduces EldenTD's known vtables exactly
(PlayerIns 0x2a7fbb0, EnemyIns 0x2a47090, ChrIns 0x2a310c8), which validated the method.

| Class | NR vtable RVA |
|---|---|
| WorldChrManImp@CS | 0x2C1B930 |
| PlayerIns@CS | 0x2C307F8 |
| EnemyIns@CS | 0x2C18120 |
| ChrIns@CS | 0x2C0BA90 |
| CSDebugChrCreator@CS | 0x2C1CBE0 |
| CSChrDataModule@CS | 0x2C10B88 |
| CSChrPhysicsModule@CS | 0x2C13720 |
| CSFeManImp@CS | 0x2C3B3C0 |

## Functions
| What | RVA | How | Status |
|---|---|---|---|
| RegisterTask `void(CSTaskImp*, group, RecurringTask*)` | 0xFEC580 | masked 48-byte prologue of ER 0xEB3E50, unique hit; calls the FD4 get_name 0x2153380 like ER's | **verified** (task runs every frame, group 0 FrameBegin) |

The DLL checks the first 20 bytes of RegisterTask before calling it (`src/game/rva.hpp`).

## Struct offsets (`src/game/layout.hpp`)
| Field | ER 1.17.1 | NR 1.3.3 | How | Status |
|---|---|---|---|---|
| WorldChrMan -> main PlayerIns* | 0x1E508 | **0x174E8** | static translation (ER fn 0x345270 -> NR 0x2FE8E0), RTTI-confirmed | verified |
| WorldChrMan -> CSDebugChrCreator* | 0x1E648 | **0x17598** | RTTI member scan | verified |
| ChrIns FieldInsHandle | 0x08 | **0x08** | value pattern (player 0xFFFFFFFF....) | verified |
| ChrIns NpcParam id | 0x60 | **0x68** | scan of the spawned ChrIns for the requested id (every spawn) | verified |
| ChrIns module container* | 0x190 | **0x1B8** (+0x28) | RTTI: slot 0 = own CSChrDataModule (owner back-pointer) | verified |
| container -> CSChrDataModule* | 0x00 | **0x00** | RTTI | verified |
| container -> CSChrPhysicsModule* | 0x68 | **0x68** (also seen at 0x268) | RTTI | verified |
| CSChrDataModule hp / max / base max | 0x138 / 0x13C / 0x144 | **0x140 / 0x144 / 0x14C** (+8) | pattern hp<=max, max==base | verified (player 860, Troll 3003, Marionette 640; writes heal/kill) |
| CSChrPhysicsModule position | 0x70 | **0x70** | plausible values; position writes teleport | verified |
| ChrIns ChrDebugFlags | 0x538 | **unknown** (0x548 reads 0xB64297C0 = not flags) | static 1-vote guess | **wrong** - writes disabled |
| PlayerIns block id / block position | 0x6D0 / 0x6C0 | unknown | - | todo (needed for map-anchored arenas) |

### CSDebugChrCreator (dump in logs/bosslab_run1.log, WCM+0x17598)
Same as ER up to the init data, which starts at +0xB0:
- +0x44 spawn flag (bool) - **verified** (setting it spawns)
- +0xB0 init data: +0x00 position (vec4), +0x20/+0x30 two vec4 of 1.0 (unk / scale), +0x40 NpcParam, +0x44 NpcThinkParam,
  +0x48 event entity, +0x4C talk id, +0x50 name `u16[0x20]` ("c4600") - **verified**
- +0x148 name pointer -> creator+0x100 and +0x160 capacity 0x1F: confirm the name buffer position
- +0x178 holds -1 by default (ER has chara_init at init+0xCC = +0x17C). `data/layout.json` points chara_init at init+0xC8
  so our -1 write is a no-op; the real chara-init field is still unidentified
- +0x1B0 last created ChrIns* - **verified** (new character after 2 frames)
- NR's creator is longer than ER's (fields up to at least +0x1E8)

## IDs (Smithbox `Assets/Aliases/NR/Characters.json`, `PARAM/NR/Param Row Names/English`)
| What | Model | NpcParam | NpcThinkParam |
|---|---|---|---|
| Troll (vanilla test boss) | c4600 | 46000000 | 46000000 |
| Marionette Soldier - Spears (Sparring Grounds Dummy) | c3850 | 38502100 | 38502100 |
| Taurus Demon (DS1) target id | c2250 (no NR alias -> likely free) | - | - |

Maps: Roundtable Hold `m10_00_00_00`. Sparring Grounds = fast-travel entry "Sparring Grounds" in the hold's map menu (M),
combat allowed there (not in the rest of the hold).

## Spawning behaviour (verified)
- c3850 and c4600 spawn in 2 frames, **including c4600 whose model is not otherwise loaded in Roundtable Hold**: the
  creator loads character resources on demand.
- Spawned enemies are hostile, use their normal AI, attack (Troll melee + thrown rocks) and deal normal damage; the
  player damages them normally; HP 0 kills them.
- Repeated spawn / despawn / reset in one session worked (4+ spawns per session, 2 bosses).

## Pitfalls found
- **Havok space re-centres on every load** (death respawn, warp): positions from before a load are invalid. Run 1:
  Reset Player teleported to an old anchor -> fell into the void ("YOU DIED"), the respawned Troll fell too. Fixed: the
  arena anchor is tied to the current player object and cleared on loads / >50 m jumps.
- Roundtable Hold blocks combat outside the Sparring Grounds (attacks do nothing, enemies don't swing).
- Input automation: menus confirm with E/F or mouse clicks; Enter only at "Press any button".

## Nightreign character file formats (Milestone 3, read from the real archives with tools/NrTool)
Archives: `data0-3.bdt/bhd` (encrypted BHD5), opened read-only through Smithbox 2.2.6's Andre.IO VFS
(`ArchiveBinderVirtualFileSystem.FromGameFolder(..., Game.NR)` + its UXM dictionary). Every character file is
**DCX_KRAK** (Oodle, `oo2core_9_win64.dll`) around a **BND4 "07D7R6"** (IDs, Names1, Names2, Compression; Unicode;
extended 4). Internal names look like `W:\CL\data\Target\INTERROOT_win64\chr\c4600\...`.

Donor c4600 (Troll), 9 files:
| File | Entries |
|---|---|
| `c4600.chrbnd.dcx` | 200 `c4600.flver` (**FLVER2 0x20021**), 300 `c4600.hkx` (ragdoll, Havok **2018.1**), 500 `c4600.hkxpwv`, 700 `c4600_c.hkx` (cloth, 2018.1), 1200 `c4600_c.clm2` |
| `c4600.anibnd.dcx` | 4000000 `hkx\skeleton.hkx` (2018.1, hkRootLevelContainer -> hkaAnimationContainer, 228 bones), 5000000 `tae\c4600.tae` (TAE **0x1000D**), 6300000-3 `blf\c4600_div0N.blf` (BLI3 division lists), 9999999 `ver_0001.txt` |
| `c4600_div00..03.anibnd.dcx` | 7000000 `cXXXX_div0N.compendium` (TCM0 shared type compendium) + `a000_XXXXXX.hkx` animations (2018.1 tagfiles) |
| `c4600.behbnd.dcx` | 7000300 `action\c4600\Export\c4600.hkx` (project), 7000400 `Characters\c4600.hkx`, 7000500 `Behaviors\c4600.hkx`, 7000501 `Behaviors\c9997.hkx` (shared enemy graph, 847 KB) - all 2018.1 |
| `c4600_h.texbnd.dcx` / `_l` | 100 `c4600_h.tpf` (TPF PC, encoding 1, flag2 3; 21 DDS with DX10 headers: albedo BC1 sRGB dxgi 72 TPF format 0/1, normal BC7 dxgi 98 format 106/107, masks BC4 format 103) |

FLVER 0x20021 vs DSR 0x2000C:
- **one vertex attribute per buffer** (layouts: Position Float3, Normal UByte4, Tangent UByte4, BoneIndices UShort2 or
  UByte4, UV Short4 = two UV sets, BoneWeights UByte4Norm, Bitangent, Position1); DSR = interleaved layouts.
- **global bone indices** (no per-mesh palettes); triangle **lists** (DSR: strips + MotionBlur face sets).
- nodes carry flags (Bone / Mesh / DummyOwner); a **SkeletonSet** section (base + all lists, one entry per node).
- mesh "bounding box" = centre (`Unk`) + half extents (`Min`) + `Max` ~ 0.
- header `Unk5D = 2`, `Unk74 = 16`; one GX list shared by all materials.
- materials name a **MATBIN** (`allmaterial.matbinbnd.dcx`, 17,896 matbins); textures come from the matbin unless the
  FLVER material gives a path. Generic `Chr_Base\C[AMSN].matbin` (shader `C[AMSN].spx`) has empty paths: samplers
  `C_AMSN__snp_Texture2D_2_AlbedoMap_0`, `..._0_MetallicMap_0`, `..._7_NormalMap_4` -> **verified**: FLVER paths are used.

Havok skeleton vs FLVER: the havok skeleton is a separate bone list (Troll 228 vs 513 FLVER nodes; Taurus 86 vs 98) -
the engine pairs them **by bone name** (E1: Taurus FLVER on the Troll skeleton = Taurus mesh posed by Troll bones with
matching names, distorted).

## New character ids through a me3 package (Milestone 3 step 2, verified)
`c2250` does not exist in Nightreign. Copying c4600's 9 files to `mod/chr/c2250*` (binder entry names + behaviour
strings renamed, same length) and adding `[[package]] path = mod` to the me3 profile was enough: the creator spawned
"c2250" with the Troll's NpcParam and it loaded and fought normally. No param, regulation or dictionary change needed.
A character also loads without ragdoll / hkxpwv / cloth entries and without animation divisions (E2).

## Milestone 4 discoveries (2026-10-04, verified in game unless marked)

### Character modules (ChrIns + 0x1B8 container, RTTI-verified slots, same as ELDEN RING)
| Module | slot | fields used |
|---|---|---|
| CSChrTimeActModule | +0x18 | ring of 10 entries at +0x20, **0x14 bytes each** (ER: 0x10): `{i32 TAE id of the active graph state, f32 previous time, f32 time, f32 length, u32 base-layer flag}`; write index u32 at **+0xE8** (ER +0xC0). Each frame writes the base layer (flag 1) and additive layers (flag 0, e.g. the donor's 43000). A state whose clip is missing shows the id with the previous clip's length. |
| CSChrEventModule | +0x58 | +0x18 i32 animation request (what ELDEN RING's ForceAnimationPlayback writes) - consumed (reset to -1) by the game; +0x1C keeps the last value |
| CSChrPhysicsModule | +0x68 | +0x50 orientation quaternion (x, y, z, w; yaw 0 = facing -Z), +0x70 position |

Forced animation requests: only **attack (30xx) and event (20xxx) ids** play (they map to graph events); locomotion,
turn, damage and death role ids requested this way do nothing - those states are driven by AI variables, hits and HP.

### Havok space re-centres mid-session
Not only on loads: in the Sparring Grounds every coordinate shifted by (-24, 0, -32) (40 m) in one frame while
standing still (logs 22:32:36). Boss Lab now treats any >10 m one-frame player jump as a re-centre.

### Nightreign Havok types vs ELDEN RING (HKLib registry)
`tools/convert/hk_type_diff.py` (registry XML vs the type section of real files): only
**CustomManualSelectorGenerator** differs - NR added `hkBool isBasePoseAnim` at +198 (former padding; size still 280),
type hash 3571293576 -> **624531992**. 446 of the 451 CMSGs in the Troll's graph set it. hkArray / hkRefPtr / T*
hash differences are generic template hashes (harmless). Handled in tools/NrTool/NrHavok.cs.

### Animation files
- NR division clips: hkaSplineCompressedAnimation + hkaDefaultAnimatedReferenceFrame (root motion), one binding to
  skeleton `cXXXX`, variant name "Animation Container", no annotation tracks, maxFramesPerBlock 256, blockDuration 8.5
  - the same spline format as DS1's Havok 2015 (raw data portable as is).
- Root motion convention identical in DS1 and NR: forward = local -Z, up +Y, left strafe +X, left turn = negative yaw.
- Divisions: BLI3 `.blf` (Shift-JIS text) in the main anibnd (6300000+) maps path regexes to entry ids
  1000000000 + aXXX*1000000 + id; self-contained tagfiles (no compendium reference) load fine.

### TAE
- SoulsFormats reads NR's TAE as format SDT, event bank 38, flags 0100010202010101; every event has an event group
  (group type is not always the event type: 129 -> 128, 312 -> 317, 910 -> 150).
- DS1 jump table ids 7, 8, 12, 19, 23, 24, 27, 39, 41, 51, 67, 69, 78, 79, 86 have the same meaning in Smithbox's DS1
  and NR templates. A DS1 Death State (12) event in a clip really kills the character in NR.

### Behaviour
- Each character's behbnd holds its own copy of the shared enemy graph c9997 whose CMSGs/clip names match that
  character's TAE (Troll: 279 clips, 451 CMSGs, 678 clip generators); ids follow the ELDEN RING enemy convention.
- Rig-specific data lives in Characters\cXXXX.hkx (hkbCharacterData: foot-IK legs, hand-IK hands, bone-index
  character properties RefTwistNeckStart/End, RefTwistSpineStart/End, CultRagdollBoneIndex, RefQuadrupedTwistRoot)
  and Behaviors\cXXXX.hkx (hkbGetHandleOnBoneModifier, CustomBoneFixModifier, hkbTwistModifier,
  CustomLookAtTwistModifier). Out-of-range indices (Troll 228 bones on an 86-bone skeleton) stop the graph entirely.
- NR rigs: Master > Root_Sencer > Root > {Pelvis, Spine} plus IK helper chains (*_Foot_Target*, Root_Target*,
  Spine2_Target*); DS1 rigs: master > Pelvis > {Spine, thighs, tail}.
