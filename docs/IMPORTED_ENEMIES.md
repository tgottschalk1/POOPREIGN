# Imported enemies - 2026-10-19

52 selectable entries.

Snapshot from `data/enemies.json` plus the Hollow Knight arena roster. Inclusion means registered for selection; it does not certify that every mechanic works. No games, tests, or builds were run for this report. Variants have separate entries; internal phase actors are listed separately below.

Status: **PLAYABLE** and **PARTIAL** are the existing DS1 labels. **IMPLEMENTED_PENDING_USER_TEST** is the existing import label for Sekiro, RoR2, Minecraft and Valheim. Hollow Knight development is paused, with known issues and outstanding owner checks.

## Dark Souls 1 (11)

| Name | Registry status | ID |
|---|---|---|
| Armored Hollow | PLAYABLE | `ds1.armored_hollow` |
| Balder Knight (Sword) | PLAYABLE | `ds1.balder_knight_sword` |
| Black Knight (Sword) | PARTIAL | `ds1.black_knight_sword` |
| Butcher | PARTIAL | `ds1.butcher` |
| Crystal Golem | PLAYABLE | `ds1.crystal_golem` |
| Engorged Zombie | PARTIAL | `ds1.engorged_zombie` |
| Golden Crystal Golem | PLAYABLE | `ds1.golden_crystal_golem` |
| Infested Barbarian (Club) | PARTIAL | `ds1.infested_barbarian_club` |
| Sentinel | PARTIAL | `ds1.sentinel` |
| Undead Assassin | PLAYABLE | `ds1.undead_assassin` |
| Undead Soldier | PLAYABLE | `ds1.undead_soldier` |

## Minecraft (12)

| Name | Registry status | ID |
|---|---|---|
| Creeper | IMPLEMENTED_PENDING_USER_TEST | `minecraft.creeper` |
| End Crystal | IMPLEMENTED_PENDING_USER_TEST | `minecraft.end_crystal` |
| Enderman | IMPLEMENTED_PENDING_USER_TEST | `minecraft.enderman` |
| Evoker | IMPLEMENTED_PENDING_USER_TEST | `minecraft.evoker` |
| Iron Golem | IMPLEMENTED_PENDING_USER_TEST | `minecraft.iron_golem` |
| Pillager | IMPLEMENTED_PENDING_USER_TEST | `minecraft.pillager` |
| Ravager | IMPLEMENTED_PENDING_USER_TEST | `minecraft.ravager` |
| Skeleton | IMPLEMENTED_PENDING_USER_TEST | `minecraft.skeleton` |
| Spider | IMPLEMENTED_PENDING_USER_TEST | `minecraft.spider` |
| Vex | IMPLEMENTED_PENDING_USER_TEST | `minecraft.vex` |
| Vindicator | IMPLEMENTED_PENDING_USER_TEST | `minecraft.vindicator` |
| Zombie | IMPLEMENTED_PENDING_USER_TEST | `minecraft.zombie` |

## Risk of Rain 2 (9)

| Name | Registry status | ID |
|---|---|---|
| Beetle | IMPLEMENTED_PENDING_USER_TEST | `ror2.beetle` |
| Beetle Guard | IMPLEMENTED_PENDING_USER_TEST | `ror2.beetleguard` |
| Greater Wisp | IMPLEMENTED_PENDING_USER_TEST | `ror2.greaterwisp` |
| Imp | IMPLEMENTED_PENDING_USER_TEST | `ror2.imp` |
| Jellyfish | IMPLEMENTED_PENDING_USER_TEST | `ror2.jellyfish` |
| Lemurian | IMPLEMENTED_PENDING_USER_TEST | `ror2.lemurian` |
| Lesser Wisp | IMPLEMENTED_PENDING_USER_TEST | `ror2.wisp` |
| Parent | IMPLEMENTED_PENDING_USER_TEST | `ror2.parent` |
| Stone Golem | IMPLEMENTED_PENDING_USER_TEST | `ror2.golem` |

## Sekiro (5)

| Name | Registry status | ID |
|---|---|---|
| Ashina Soldier (Gunner) | IMPLEMENTED_PENDING_USER_TEST | `sekiro.ashina_gunner` |
| Ashina Soldier (Sword) | IMPLEMENTED_PENDING_USER_TEST | `sekiro.ashina_sword_soldier` |
| Senpou Temple Rat (Assassin) | IMPLEMENTED_PENDING_USER_TEST | `sekiro.senpou_rat` |
| Taro Troop (Bell) | IMPLEMENTED_PENDING_USER_TEST | `sekiro.taro_bell` |
| Taro Troop (Mallet) | IMPLEMENTED_PENDING_USER_TEST | `sekiro.taro_hammer` |

## Valheim (15)

| Name | Registry status | ID |
|---|---|---|
| Blob | IMPLEMENTED_PENDING_USER_TEST | `valheim.blob` |
| Deathsquito | IMPLEMENTED_PENDING_USER_TEST | `valheim.deathsquito` |
| Draugr | IMPLEMENTED_PENDING_USER_TEST | `valheim.draugr` |
| Draugr Archer | IMPLEMENTED_PENDING_USER_TEST | `valheim.draugr_archer` |
| Fuling | IMPLEMENTED_PENDING_USER_TEST | `valheim.fuling` |
| Ghost | IMPLEMENTED_PENDING_USER_TEST | `valheim.ghost` |
| Greydwarf | IMPLEMENTED_PENDING_USER_TEST | `valheim.greydwarf` |
| Greydwarf Brute | IMPLEMENTED_PENDING_USER_TEST | `valheim.greydwarf_brute` |
| Greydwarf Shaman | IMPLEMENTED_PENDING_USER_TEST | `valheim.greydwarf_shaman` |
| Rancid Remains | IMPLEMENTED_PENDING_USER_TEST | `valheim.rancid_remains` |
| Root | IMPLEMENTED_PENDING_USER_TEST | `valheim.tentaroot` |
| Skeleton | IMPLEMENTED_PENDING_USER_TEST | `valheim.skeleton` |
| Skeleton Archer | IMPLEMENTED_PENDING_USER_TEST | `valheim.skeleton_archer` |
| Troll | IMPLEMENTED_PENDING_USER_TEST | `valheim.troll` |
| Troll (log) | IMPLEMENTED_PENDING_USER_TEST | `valheim.troll_log` |

## Internal helper (not a selectable enemy)

- **Minecraft Impact** (`minecraft.impact`): installed damage/effect helper; status `HELPER`, selection disabled. Excluded from the 52-enemy count.

End Crystal, Blob, and Root are included above because they have selectable registry entries, even though they also serve as encounter objects or summons.
