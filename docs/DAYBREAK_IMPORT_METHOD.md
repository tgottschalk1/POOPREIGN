# How Daybreak imports and spawns its bosses (2.1.9 Hotfix-1, read 2026-12-22)

Read from the unpacked mod at `C:\GameMashups\Daybreak`. Compared with the game's own regulation.bin (same version,
10350000), not with ours. Nothing of theirs is copied into this project.

## The import itself: the same method as ours

Example: Gael, c6200.

| Piece | File | Note |
|---|---|---|
| Model, collision, cloth | `chr/c6200.chrbnd.dcx`, `_h` / `_l.texbnd.dcx` | internal path still says c7560, so it was started from another character |
| Animations | `chr/c6200.anibnd.dcx` (TAE, skeleton) + `c6200_div00.anibnd.dcx` | |
| Behaviour | `chr/c6200.behbnd.dcx` | small own files plus the generic `c9997.hkx`; so do all 59 characters sampled in each mod |
| Behaviour script | `action/script/c6200.hks` | 110 of their 238 scripts are one generic file (md5 1525f500...); 22 of ours are the same file |
| AI | `script/620000_battle.luabnd.dcx` | **plain Lua text** for Gael; others (e.g. Messmer) are compiled |
| Effects | `sfx/sfxbnd_c6200.ffxbnd.dcx` | |
| Table rows | ChrModelParam 6200; NpcParam 62000000 (`behaviorVariationId` 62000); NpcThinkParam 62000000 (`battleGoalID` 620000); BehaviorParam 2562001xx; AtkParam_Npc 62000xx; Bullet 62007xx; SpEffectParam 2620xx | everything is numbered from the character number |
| Music | WwiseValueToStrParam_BgmBossChrIdConv 620000 + `unlock_wwise_states_nr.dll` | 49 new boss music rows |

No DLL drives their bosses: AI, phases and hits are game data. Our RoR2, MHW, Valheim and Minecraft imports need our DLL
because their logic does not come from a FromSoftware game.

## How a boss gets into a run

1. **Arena map** `m49_NN_00_00.msb` holds the boss (entity 49NN0800, second phase / partner 0810, 0820) and its helpers.
2. **Event script** `m49_NN_00_00.emevd` is mostly calls to shared functions in `common_func`:
   90065910 / 90065124 (appear, health bar, music), 90065900 (boss defeated, progress the night), 90065123 (second phase:
   waits for 0 HP or a marker effect, moves the next body to the old one, wakes it), 90065126 / 127 / 129 (phase music).
3. **SmallBaseMapVariationParam 49NN** registers the arena (77 new rows, day locations included).
4. **LotResultPlayAreaParam** (520 run layouts) picks it: `bossId1` = Night 1, `bossId2` = Night 2 (`extraBossId1/2` =
   extra bosses). Daybreak changed all 520 rows, but added none.
5. Daytime camps and field bosses: `LotResultSmallBaseAndSpot` (where and which variation). Nightlord odds:
   NightBossMenuParam and ChanceSetter.dll.

**For the addon:** a new night boss needs a free m49 arena, one SmallBaseMapVariationParam row, and `bossId1/2` changed in
some layouts. Layouts are a fixed 520, so every boss we add takes slots from another. LotResultPlayAreaParam and
common_func are shared with Daybreak: an addon must be built from their copies.

## New night bosses and how many of the 520 layouts use them

| Night | Boss | Arena | Layouts | As extra boss |
|---|---|---|---|---|
| 1 | Afflicted Hunter (c9027), Afflicted Hunter (c9031) | m49_88_00_00 | 22 | 5 |
| 1 | Ashen Champion (c8400) | m49_81_00_00 | 22 | 2 |
| 1 | Black Knight (Greathammer) (c5840) | m49_71_00_00 | 20 | 4 |
| 1 | Demon Gatekeeper (c5105) | m49_78_00_00 | 20 | 2 |
| 1 | Dragonslayer Armor (c8300) | m49_53_00_00 | 20 | 1 |
| 1 | Lord of the Old Order (c4720) | m49_50_00_00 | 20 | 3 |
| 1 | Lost Sinner (c9510) | m49_89_00_00 | 22 | 2 |
| 1 | Moonlit Glintstone Dragon (c4502) | m49_61_00_00 | 20 | 0 |
| 1 | Old Demon King (c8330) | m49_58_00_00 | 20 | 6 |
| 1 | Queen of the Full Moon (c2031) | m49_68_00_00 | 20 | 3 |
| 1 | The Traitorous Divine (c5252) | m49_76_00_00 | 20 | 1 |
| 1 | c4670 | m49_60_00_00 | 20 | 4 |
| 1 | c5010 | m49_51_00_00 | 20 | 1 |
| 1 | c5160 | m49_72_00_00 | 20 | 3 |
| 1 | c5312, c5320, c5311 | m49_82_00_00 | 22 | 0 |
| 1 | c5860 | m49_52_00_00 | 20 | 2 |
| 1 | c7100 | m49_80_00_00 | 22 | 5 |
| 2 | Bloodstained Martyr (c9013), c9113 | m49_79_00_00 | 22 | 3 |
| 2 | Burnt Ivory King (c9500) | m49_86_00_00 | 22 | 0 |
| 2 | Darkbeast (c9012) | m49_84_00_00 | 22 | 4 |
| 2 | Darklurker (c9515) | m49_87_00_00 | 22 | 2 |
| 2 | Father of the Abyss (c8500) | m49_63_00_00 | 20 | 0 |
| 2 | Lichdragon (c4511) | m49_55_00_00 | 10 | 0 |
| 2 | Saint of the Bud (c5030) | m49_54_00_00 | 20 | 2 |
| 2 | Samurai of the Iron Keep (c9525) | m49_70_00_00 | 20 | 3 |
| 2 | Starscourge General (c4730), c4080 | m49_56_00_00 | 20 | 7 |
| 2 | The Black Blade (c2110) | m49_62_00_00 | 20 | 5 |
| 2 | The Impaler (c5130) | m49_67_00_00 | 20 | 5 |
| 2 | Twin Moon Knight (c5300) | m49_57_00_00 | 20 | 4 |
| 2 | Undefeated Valkyrie (c2120) | m49_69_00_00 | 20 | 3 |
| 2 | Vessel of the Dark Soul (c6200), Slave Knight (c6201) | m49_66_00_00 | 20 | 2 |
| 2 | Wild Hog Rider (c5000) | m49_64_00_00 | 20 | 3 |
| 2 | c0000 | m49_75_00_00 | 22 | 2 |
| 2 | c2500, Crucible Knight (Hammer) (c5800) | m49_73_00_00 | 22 | 0 |
| 2 | c4770 | m49_74_00_00 | 22 | 1 |
| 2 | c5050, Lord of Frenzied Flame (c5051) | m49_59_00_00 | 20 | 6 |

## Testing their bosses in our arena

`C:\GameMashups\DaybreakLab\Daybreak Boss Arena.bat`: Daybreak's package + our DLL + 114 entries (70 boss sized) in
`data/enemies.json`. Offline, own save `DaybreakLab.sl2`. Their server redirector and ChanceSetter are not loaded.
`profiles/bosslab.me3` is a copy for `tools/lab_test.sh`; `tools` is a junction to this project (remove with `rmdir`,
never a recursive delete).

- Tested 2026-12-22: 21 different bosses spawned with their models and animations; most landed hits in 5-15 s. The rest
  were not reached (the owner started playing).
- One Afflicted Hunter (902700011) flickered between clips 3000 and 43000 for a while. Cause unknown.
- Not provided by the arena: second phases, partners and boss music, since those live in the event scripts.
- Player-model enemies (c0000) are not in the list. Unnamed entries show their character number.
- This does **not** show that our own imports work together with Daybreak's regulation; our data was not loaded.
