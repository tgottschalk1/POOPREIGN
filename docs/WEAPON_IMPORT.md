# ELDEN RING weapon import (first slice: Dryleaf Arts, Rellana's Twin Blades)

Owner request 2026-11-28: start the weapon system by importing two Shadow of the Erdtree weapons to see how hard
the rest will be. Tool: `tools/weapons/er_weapons.py` (recipe `data/weapons/er_weapons.json`), stages in
`tools/weapons/weapon_params.py` / `weapon_models.py`, NrTool `clips-selfcontain` / `graph-weapon-merge`
(`tools/NrTool/NrWeaponImport.cs`). Everything is read from the owner's ELDEN RING install at build time.

## Installed 2026-11-28 (offline checks only, not yet tried in game)

| | Dryleaf Arts | Rellana's Twin Blades |
|---|---|---|
| NR weapon id (ER id) | 91000000 (60500000, collides with an NR straight sword) | 91010000 (67520000) |
| moveset | TAE a55 Hand-to-Hand + 76 clips -> c0000_a5x | TAE a60 Light Greatsword + 87 clips -> c0000_a6x |
| skill | SwordArts 4010, type 261 -> a861 (5 clips -> a9x) | SwordArts 5170 Moon-and-Fire Stance, type 318 -> a918 (8 clips) |
| model | wp_a_1370(_l) + 2 private materials | wp_a_0638(_l) + 3 private materials (crystal) |
| Boss Lab | F1 -> Weapons tab -> Give (agent: `giveweapon dryleaf_arts`) | same tab (`giveweapon rellana_twin_blades`) |

Both also have `enableSparringGrounds = 1` (flag 0), like 387 native weapons, so they may show up in the Sparring
Grounds weapon list. Regulation: 1,187 rows in `extracted/sekiro/roster_specs/cWeapons.json` (557 BehaviorParam_PC,
559 AtkParam_Pc, 46 Bullet, 15 SpEffect, weapons, skills, item lots, triggers); reinstalled with
`tools/ror2/reinstall_regulation.sh` (seed 201030, 857 choices). Award events: `tools/lab/install_lab_warps.py`
("awards"). Launch preflight, validate_roster --assets, CTest 9/9 pass.

## What carries over unchanged (the easy part)

- Player skeleton: identical (150 bones, same order) - ER player clips drive NR's body directly.
- TAE: same format; only the event-bank header byte differs (ER 37, NR 40). Same attack produces the same events.
- Player archives: same layout (c0000.anibnd main + a0x..a9x divisions, behbnd, c0000.hks).
- Section = class: TAE / clip section `aNN` = `wepmotionCategory`; skill section = 600 + `swordArtsTypeNew`
  (NR stores it in `SwordArtsParam.swordArtsType`, s16).
- Shaders of these weapons' materials are all in Nightreign (`C[DetailBlend]`, `C[Crystal_NoTransparent]`).

## What needs work (and how it was done)

1. **NR has no DLC weapon classes** (categories end at 52; ER 53-62 = throwing blade, hand-to-hand, perfume, thrusting
   shield, backhand blade, light greatsword, great katana, beast claw). New TAE entries `5000000 + section`.
2. **DLC clips live in ER's c0000_dlc01/02**, compressed against that archive's compendium. NR has no dlc02 and its own
   dlc01. `clips-selfcontain` rewrites them as self-contained tagfiles; `nr-append-anims` adds them to native divisions.
3. **Behavior graph**: every CMSG lists one clip generator per section. `graph-weapon-merge` copies ER's generators
   for the new sections into NR's CMSGs of the same name: +501 (a55 235, a60 229, a861 8, a918 29).
   **66 ER CMSGs have no NR state**: Torrent riding (irrelevant), some jump-attack variants, Dryleaf's follow-up
   kicks (`SwordArts*_Sub_*`) and the whole `DrawStance*` family = Moon-and-Fire Stance's stance and stance attacks.
4. **Player script (c0000.hks)**: compiled HavokScript. NR's lacks every DLC class constant
   (`WEAPON_CATEGORY_MARTIAL_ARTS`, `LIGHT_LARGE_SWORD`, ...) and the DLC state logic (DrawStance, follow-ups).
   Not touched yet. Community route: DSLuaDecompiler (nex3 fork handles ER), ship plain-text hks.
5. **BehaviorParam_PC ids are computed by the engine**, so they can't be relocated. Found by matching every TAE judge
   against ER's rows (all 25 Moon-and-Fire judges matched):
   - 3-digit judge J: `100000000 + variation*1000 + J`, weapon variation and class default (`variation//100*100`).
   - 4-digit judge J: `(J//1000)*1e8 + X*1e5 + J%1000`, X = 0 (shared skill rows: Moon-and-Fire 7150-7182 ->
     700000150-182, Dryleaf 6000-6007 -> 600000000-007) or the class (3950 -> 306300950).
   Closure rows that NR already has (common SpEffects, generic skill rows 3000009xx) keep the native row.
6. **Effects not ported yet**: ~25 DLC FXR ids (Dryleaf wind 401030 / 4511xx, Moon-and-Fire 4514xx, their bullets).
7. **Names / icons**: blank / donor icon. The only msg bundle in mod/ is owned by the POOPREIGN native package
   (hashed), so names need to go through that package.
8. Sounds: not checked.

## Expected in game (to verify)

Likely: model in hand, R1/R2 chains, running / rolling / guard-counter attacks, damage from ER's attack rows.
Uncertain: Hand-to-Hand-specific behaviour gated in the hks, Dryleaf Whirlwind follow-ups, Moon-and-Fire Stance
(its stance states don't exist in NR's graph), skill visuals (FXR missing), names.

## Shared-file rules

The player archives are shared with the grab-receiver imports. `er_weapons.py` keeps the pre-weapon copy of every
player archive it touches in `backups/weapon_import_base/` and always builds from it; it refuses if another tool
changed an installed archive after the weapon install (`--rebase` takes the current one as the new base). Materials
are merged, never copied over. Backups of the previous installed files: `backups/weapon_import/<stamp>/`.

## 2026-11-28 afternoon: owner test "models and effects not there, no images / names / descriptions" - fixed

Root causes, each verified in game (agent session, muted):

1. **Invisible model: ER weapon FLVERs do not draw as Nightreign weapon parts.** ER's own base-game wp_a_0200 is just
   as invisible; NR's copy of it renders. NR parts are FLVER 0x20021 with one attribute per vertex buffer (Position /
   Normal / Tangent / BoneIndices UShort2 / UV Short4), no motion-blur face sets, MTD = file name only, rigid meshes'
   node index (ER: NormalW) in the BoneIndices stream. `NrTool parts-nr` rebuilds every FLVER on NR's wp_a_0200
   (`weapon_models.py`). Rellana's blade then rendered in hand (swap test on the Executor's katana model wp_a_5271).
   Swap-test note: the partsbnd entry names must match the model id (WP_A_5271.flver) or nothing draws either.
   (Material path theory was wrong: matbin_DLC01 paths resolve fine.)
2. **Effects never shown: misnumbered common effect bank.** NR reads each file type of an ffxbnd from its own id
   range (fxr 0+, tpf 100000+, flver 200000+, anibnd 300000+, ffxreslist 400000 + fxr id). The ER boss import had
   appended 6,148 entries to mod/sfx/sfxbnd_commoneffects (and 1,621 to _dlc01) as "max id + 1" = inside the reslist
   range, so none of the ER-only common effects was ever read - this also explains the ER bosses' missing common
   effects ("ER-only common effects never reach the screen", build_effect_banks.py). `tools/fx_bank_ids.py` normalizes
   a bank; both installed banks fixed (backup backups/fx_bank_ids/), shared_assets.py now normalizes before writing.
   New `weapon_effects.py`: 35 used ids -> 30 ER-only (+ children) -> 56 entries (fxr + reslist + tpf / flver).
   Not yet confirmed on screen (could not trigger the skills from keyboard in the agent session; see below).
3. **Names / captions / skill names**: NR has no base item.msgbnd; all item text is in item_dlc01, owned by the
   native package. `weapon_text.py` -> data/msg_extra/engus.json -> `tools/poopreign/extra_msg.py` applies it to the
   package's staged msg before hashing (hooked into native_encounters.py, build_world_spawns.py and
   tools/scaling/reinstall_current.py). Verified: "Rellana's Twin Blades", "Moon-and-Fire Stance", "Palm Blast"
   (Dryleaf Arts' skill is Palm Blast, SwordArtsParam 4010) + SotE captions.
4. **Icons**: inventory / HUD icons are MENU_ItemIcon_<id> rectangles of BC7 atlases (01_common_h/_l.sblytbnd layout
   XML + 01_common_h/_l.tpf), not MENU_Knowledge (that is the big detail picture; also copied, 00_solo_h/_l).
   `NrTool icon-atlas` copies ER's 160x160 rectangles block-for-block (lossless BC7) into a new atlas
   SB_ItemIcon_ERW_0 + layout; the weapons use ER's iconId (12260 / 12279). Verified in the inventory and HUD.

Agent-test controls learned: Nightreign's menu tabs use F1 / F3 (they collide with Boss Lab hotkeys; click the tab
icons); **Shift + mouse wheel up switches the right-hand weapon** (arrow keys / plain wheel do not). Weapons given by
the Lab go into the inventory; the right-hand rotation was katana <-> Dryleaf, Rellana stayed hung on the back (left
set?) - how to move it into the right hand is still open. Skill input on keyboard not found (Shift + RMB did nothing).

## 2026-11-29: owner's Shadow of the Erdtree list (35 weapons)
- List resolved from ELDEN RING's own WeaponName text (item / item_dlc01 / item_dlc02) to base EquipParamWeapon rows;
  `data/weapons/er_weapons.json` ids 91030000+ (91020000 is the MHW Great Sword). Templates: the lowest Nightreign row of
  the same weapon type; ELDEN RING DLC types that Nightreign lacks map to the nearest class (hand-to-hand / perfume
  -> fist, thrusting shield -> medium shield, throwing blade -> dagger, backhand blade -> curved sword, light
  greatsword -> straight sword, great katana -> katana, beast claw -> claw).
- Base-game weapon classes / skills already present in Nightreign keep the native TAE section, clips and graph
  generators (`report["native_sections"]`); their TAE is only dumped so the params stage can read the attack judges.
  Only missing sections (DLC classes, unique skills) are imported.
- Lab triggers stay 66990500 + list index (award events 9990500 + index); the MHW sword moved to 66990599 / 9990599.
- **Giving:** Nightreign's item-lot award only fills a free unlocked slot; otherwise it shows "<weapon> x1" and the
  weapon is gone. The Weapons tab "Give" therefore converts the item of an unarmed right slot (else the active weapon)
  into the chosen weapon (`mhw_weapon::EquipWeapon`: background scan for the slot item's GaItem {handle, id}, id and
  slot param id rewritten). Attacks need that real item: a slot with only a param id draws the model but never hits.
- **Installed and agent-checked in game 2026-11-29 (all 35 + MHW Great Sword).** Every weapon was given through the
  lab and swung once (R1): models render and attacks / skills play for all of them; Milady and the claws are thin and
  easy to miss from behind. Importer fixes on the way: native sections reused, ER-only stray clips pulled in
  (a863_040000 for Claws of Night), references dangling in ELDEN RING itself recorded (a030_030610), native and
  shared skills reused, 5 materials on ELDEN RING-only shaders remapped onto `P[WP_A_0600]_Metal`
  (Ancient Meteoric Ore Greatsword, Greatsword of Damnation, Gazing Finger, Staff of the Great Beyond, Carian
  Thrusting Shield: their crystal / sun shading is lost, the textures render), Give retries when the game moves the
  item between scan and write. Not yet checked: damage numbers per weapon, every skill, left-hand use of shields.

## 2026-11-29 afternoon: owner test "no weapon arts, twin weapons glued together, no items / pictures in the inventory"

The owner plays on an Xbox controller. Fixed and agent-checked in game (muted, own session closed after):

- **Give = a real item, equipped the menu's way** (`src/lab/mhw_weapon.cpp` `EquipWeapon` / `EquipSlot`). The old Give
  rewrote the id of an existing slot item and used the wrong one (a slot's item handle sits **0x80** before its param
  id, not 0x74), so it converted unrelated items (the Executor's sheathed katana) and the menu kept "Unarmed". Now:
  1. the weapon's item lot is awarded (trigger SpEffect -> common.emevd -> AwardItemLot): a real item (GaItem +
     inventory entry) lands in the item list;
  2. a background scan finds the new GaItem {module vtable, handle 0x8080xxxx, id};
  3. `EquipGameData::SetEquip` (RVA 0x1F3430: this = PlayerGameData + 0x1D8, slot, inventory index, force) puts it in
     a right slot by **inventory index** - the Equipment menu and the save read EquipGameData's per-slot inventory
     index table (PlayerGameData + 0x1E0 + 4 slot; RVA 0x1F2130), and the layout copy (RVA 0x382310) re-equips every
     slot from it;
  4. the slot setter RVA 0x3821F0 on the master layout [PlayerIns + 0x670] (handles + 0x1C, ids + 0x9C, 32 slots,
     right weapon k = slot 1 + 2k) and RVA 0x66F8A0 apply it to the player.
  Inventory index of a handle: EquipInventoryData = EquipGameData + 0x1C8; indices 0 .. [+0x70]; the first [+0x1C]
  entries at [+0x40], the rest at [+0x30]; 0x14-byte entries starting with the handle (RVA 0x1F6D80). All RVAs are
  Nightreign 1.3.3 and checked against their bytes before use (`EquipCodeOk`).
  Verified: the Equipment menu shows the given weapon with its icon, attack and skill name (Rellana's Twin Blades /
  Moon-and-Fire Stance, Buster Sword I); the weapon skill plays (keyboard **Q**; HUD shows the skill icon); the
  equipment survives a save + reload.
- **Paired weapons** (`er_weapons.json` `paired` / `paired_style`): Nightreign's one-handed R1 of a paired weapon
  swings the merged pair. After a give / switch the DLL sets the arm style with the game's own script command
  (RVA 0x410D39 case: chr vfunc 0x248 slot, 0x66B000 / 0x66B030, 0x3D7780, 0x66F8A0, chr + 0x5F8): style 3 (both
  hands, one half in each) for 12 weapons; Death Knight's Twin Axes stay style 1 (their one-handed attacks already
  swing an axe from each hand). Writing the style field directly split the models but broke attacks.
- **Test save repaired:** the old Give had turned the Executor's item 0x80800241 (60710000) into 91010000 inside
  BossLab.sl2; restored in memory (GaItem, inventory entry, copies) and saved by the game (NR0000.sl2 never touched).
- Lab diagnostics added: `watchwrite <ptr off> <off>|off` (DR0 write watch on all threads, logs rip + stack RVAs;
  the read/write variant `watchreadabs` crashed the game - do not use), `memdumpabs`, `mhw trace <s>`, `mhw style<N>`,
  `mhw equip<slot>_<hex handle>`.
- **Second blade missing on some paired weapons** (Backhand Blade, Smithscript Cirque: one blade only, in the right
  hand, even in the two-hand style): their WepAbsorpPosParam rows hang model 1 on dummy poly 426 (ELDEN RING's
  reversed left-hand grip), and Nightreign's player body has no dummy 426. ELDEN RING's c0000 body has 41 dummies
  Nightreign's lacks; `weapon_models.body_dummies` copies the ones whose nodes exist in Nightreign's body (235, 249,
  421-429, 710, 711, 847, 853; nodes mapped by name, NrTool `flver-dummies` "import") into a copy of Nightreign's
  c0000.chrbnd -> `mod/chr/c0000.chrbnd.dcx` (only dummies added). Skipped: 401-403, 610-615, 750, 838-858 (their
  parent node exists only in ELDEN RING's body). A Nightreign patch that changes c0000.chrbnd needs a weapon rebuild.
- Paired style check (agent, 2026-11-29): all 12 style-3 weapons log `arm style 1 -> 3` after a Give and show one
  half in each hand (Backhand Blade, Cirque, perfume bottles, Pata, Claws of Night, Golem Fist, Rellana, Red Bear's
  Claw checked on screen); Dryleaf Arts / Dane's Footwork are fist / foot weapons (nothing visible in the hands).
- **Red Bear's Claw crashed the game on equip** (fast fail 0xC0000409 at RVA 0x269106D, stack cookie of RVA
  0x499D40). That function keeps one slot per SpEffectVfx `playCategory` in an 8-entry stack array; Nightreign uses
  categories 0-7, ELDEN RING also 8 (transforms). The claw's resident effect 20006110 (transformProtectorId 10000)
  is category 8. `build_sekiro_regulation.vfx_category_fix` now maps category >= 8 to 2 (Nightreign's transform
  category) / 0 for every spec (`weapon_params` too); it also fixed ELDEN RING boss row 21203000 (cEldenRing.json).
  The weapon's anibnd / cloth were not the cause (crash reproduced without them).
- **Award occasionally dropped** (the first give after a load, or right after another give): Give now sends the award
  a second time when nothing arrived after 3.5 s (gives up at 8 s).

## Reinstalling after the ER grab receivers (2026-12-22)
`er_weapons.py --install` stops with "changed since the weapon install" when `build_er_grabs.py` ran later. Do NOT use
`--rebase` then: the installed archive still holds the weapons and they would stack. Run
`bash tools/weapons/reinstall_all.sh` (game closed, about 25 minutes, restores everything on failure).
