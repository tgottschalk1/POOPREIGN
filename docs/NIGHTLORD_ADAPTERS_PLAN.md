# Vanilla Nightlords in custom encounters: what blocks them, and the adapter plan (2026-11-06)

Owner request (2026-11-06): "figure out whats blocking the use of nightlords in my custom encounters ... fix it. If it
has to do with their attacks being tied to the arena feel free to just make it so whatever attack it is happens even
though theres no map so it can look like its just floating."

## What blocks them (found)

1. **The designs reference registry ids that do not exist.** Custom designs (`data/poopreign/custom_nightlords.json`,
   e.g. Thanksgiving in Limveld, Don't eat too many chocolates!, Sex Party!, Bugged Out, The Bug Kingdom) hold the
   Nightlords as `{"missing": "... complete fight adapter", "planned_registry": "vanilla.nightlord.<name>"}`;
   `tools/poopreign/nightlord_graph.prepare` refuses any actor with `missing` ("unresolved actor: ...").
2. **`vanilla.nightlord.*` are planning rows only** (`data/poopreign/vanilla_nightlord_bosses.json`, 18 entries,
   `status/integration_status PENDING_ADAPTER`, `spawnable: false`): "Complete vanilla Nightlord
   encounter/phase/arena adapter required; individual bodies are not a complete boss fight."
3. **The bodies themselves work**: `data/poopreign/native_roster.json` has spawnable native-AI entries
   `native.c7500.boss` (Gladius), `c7510` / `c7511` (Adel / Everdark), `c7520` (Gnoster), `c7521` (Animus, Everdark),
   `c7530` (Faurtis), `c7540` / `c7541` (Maris + ?), `c7560` / `c7561` (Libra), `c7580` (Heolstor), `c7600` (Fulghor),
   `c4900` / `c4901` (Caligo); `native_encounters.LAB_NIGHTLORDS` = manual Boss Lab only. Supports in the catalog:
   Maris c4181 / c5110, Libra c7570. Balancers / Straghess (DLC): no source ids yet.
4. **Their phase scripting is arena EMEVD**: the arena maps (m45_51 / 52 / 53 / 55, m53_00 Everdark, m60 field slots)
   only call shared COMMON events (2000[6] = run common event with entity args); the phase logic (HP thresholds ->
   phase SpEffects / animations, Gladius's split, Heolstor's second form, Libra's deals) is in common_func. The arena
   slots are excluded in native_roster `excluded_contracts` ("native Nightlord phase/arena adapter unavailable").
   Tools: `NrTool emevd-dump <file>` gives raw instruction bytes; soulstruct's ER EMEDF lacks Nightreign's new
   instructions (fails on 1003[229]).

## Fix plan (owner allows floating / arena-free attacks)

- Register each `vanilla.nightlord.*` as a COMPLETE portable encounter built from the native bodies: primary body +
  companions (Gnoster = c7520 moth + c7530 Faurtis together; Maris + supports; Libra + c7570; Caligo c4900 + c4901),
  native AI, shared / own HP bars as the source fight shows them, Everdark rows on their Everdark bodies.
- Phase changes: decode the common events the arena calls (HP ratio -> SpEffect / ForceAnimation / enable second body)
  and express them as Boss Lab successor / source-event rules (the ER route: `tools/eldenring/phase_handoffs.py`,
  `content/eldenring/phase_handoffs.json`). Arena-only effects (map objects, terrain, fog walls) are dropped; attacks
  keep their own effects and simply happen in the open ("floating").
- Then: set the planning rows `IMPLEMENTED_PENDING_USER_TEST`, replace the designs' `missing` actors with the ids,
  re-export workbook / lab data (`tools/poopreign/nightlord_lab.py`), regulation + native cycle, validator, CTest.

## Done 2026-11-06 (evening, owner away)

- `native_encounters.check`: Nightlord bodies (`LAB_NIGHTLORDS`, or a `nightlord_encounter` entry) are accepted in the
  owner's AUTHORED custom designs too, not only Boss Lab tests (universal / random placement still excludes them).
- Designs (`custom_nightlords.json`, `pools/encounters.json`): every `missing ... fight adapter` with a body now names
  the native bodies (`vanilla_nightlord` keeps the planning id): Gladius c7500, Adel c7510 (Everdark c7511), Gnoster =
  c7520 + Faurtis c7530 together (Everdark: Animus c7521 + c7530), Maris c7540, Libra c7560 (Everdark c7561), Fulghor
  c7600, Caligo c4900 (Everdark c4901), Heolstor c7580. Planning rows: `integration_status PORTABLE_BODIES`.
- `universal_pools.generate_native_roster` exports the Nightlord arena boss groups as `native.nightlord.<hash>`
  encounters (open arena, custom-only) instead of excluding them (6 groups: Gladius, Gnoster, Maris, 3 Libra).
- Result (`nightlord_lab.py`): 47 / 59 designs ready (was 44); **Bugged Out** and **The Bug Kingdom** ready and
  IMPLEMENTED / enabled as night encounters; native package reinstalled (seed 201030), validator passes.
- ~~Still blocked: DLC Nightlords not in the install~~ **WRONG, corrected 2026-11-07** (owner: "i have the dlc").
- Not carried (accepted by the owner): arena scripting - Gladius's three-way split, Heolstor's second form, Libra's
  deal offers, Maris's water; each body fights with its own native AI in the open.

## DLC Nightlords (2026-11-07)

The DLC (The Forsaken Hollows, Steam depot 3531720) IS installed: `Game/dlc01.bdt` / `.bhd`, read by Andre's VFS
(`BinderArchive.NightreignArchiveNames` + `ArchiveKeys.NightreignKeys["dlc01"]`). My earlier "not installed" came from
`NrTool list`, which only lists paths in Smithbox's file-name dictionary - that dictionary predates the DLC, so DLC
files are **readable by exact path but never listed** (`NrTool extract /chr/c7610.chrbnd.dcx` works; in Git Bash set
`MSYS_NO_PATHCONV=1`). The bodies were already in `native_roster.json` (`native.c7610.boss`, `native.c7620.boss`), just
unnamed.

- **Straghess = c7610** (NPC 76100010 / think 76100000), arena m16_10 (Everdark-ish row 76100020 in m16_11). The arena
  also places 22 scripted adds (c7650 x8, c7651 x11, c7660 x3) that its events enable in waves: not carried.
- **Balancers / Harmonia = c7620 x7**, arena m16_00: group 16005800 = seven Harmonias (NPC 76200010-70, think
  76200000, each its own weapon), plus two more sets (16005850: 762002x0 / think 76200020; 16005860: 762003x0 / think
  76200030). Field dungeons place a single 640 HP Harmonia (76200110) - that is the old `native.c7620.boss`.
- The DLC arenas start their fight through their own common events (90075801 <group> Balancers, 90075751 <entity>
  Straghess), not 90015002: `universal_pools.generate_native_roster` now reads them -> `native.nightlord.dbaf880a7f7d`
  (Balancers, 7 bodies), `native.nightlord.23afbb68ff1f` (third set), `native.nightlord.458f84fc6249` (Straghess).
- Designs: Straghess actors -> `native.c7610.boss`; Balancers actors -> `native.nightlord.dbaf880a7f7d`. Gate:
  `LAB_NIGHTLORDS` += c7610, c7620. Ratings 9.5 (same anchor as the bodies) for the groups, their members and the 6
  earlier `native.nightlord.*` groups; spawn-difficulty workbook exported. Catalog names nr.c7610 / nr.c7620.
- Result: **50 / 59 designs ready**; Thanksgiving in Limveld, Don't eat too many chocolates! and Sex Party! ready in
  the Boss Lab Nightlord tab. Regulation cycle (seed 201030), validator, registry 1072 OK, CTest 7/7.
  `test_poopreign_native` OK; `test_custom_nightlords` has 3 failures that are already in HEAD (design count 58 vs 59,
  "Kai Cenat Gaming Marathon" has no `source` block).
