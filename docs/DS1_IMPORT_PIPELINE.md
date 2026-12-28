# DS1 roster and Boss Lab

`data/enemies.json` is the authoritative catalog. Boss Lab reads it, including
references to per-character `boss.json` definitions. It exposes dynamically
discovered game tabs, name/model search, a spawnable filter, and each entry's kind,
origin and status. F1 opens the menu; select a row, then click Spawn or press F2.
F3 despawns, F4 resets the encounter, F6 commands death, F8 restores player HP
every frame, F9 pauses imported AI, and F12 reloads definitions/catalog.
Close the menu before controlling the player. Opening it frees the OS cursor;
world input is still active, so pause AI with F9 when browsing during combat.

The catalog inventories 379 records from physically present Nightreign/DSR
character binders plus reviewed project definitions. These are character assets,
including NPCs and components, not 379 independently verified combat enemies.
Unknown kinds and uncertain identities remain explicit. Elden Ring attribution
uses matching model IDs and names in Smithbox aliases; that is catalog evidence,
not a claim of runtime validation for every asset.

Gaping Dragon (c7700) and Centipede Demon (c7710) already ship in this installed
Nightreign archive. Their DS1 records map to canonical existing entries; no new
imports are built. Their NPC/think rows were inspected, but their lab encounters
have not yet been runtime tested. Artorias has an NR alias/think row c7720, but
the installed archive lacks that character binder: identity/availability remains
uncertain and requires review. Generic shared names do not prove equivalence.

`tools/discover_roster.py` refreshes discovery from
`extracted/nr/character_inventory.txt` and local Smithbox aliases, preserving
curated records, reviews, statuses and evidence. `tools/validate_roster.py`
checks unique IDs, canonical links, definitions and spawn metadata;
`--assets` additionally checks local generated imported binders.

## Add a character

1. Find its catalog record. Review aliases and the actual installed Nightreign
   binders before deciding it is absent. Resolve equivalence candidates first.
2. Export source animation inventory and battle Lua with `ds1_anim_inventory.py`
   and `ds1_ai_export.py`; disassemble with `lua50_dis.py`.
3. Run `scaffold_ds1.py` with the reviewed record, output folder, inventory,
   listing, source NPC/goal/variation IDs, provisional HP and boss/enemy kind.
   `--reviewed-absent` records the engineer's prior identity review. The tool
   rejects unresolved equivalent candidates, shipped model collisions and
   overwriting an existing definition. It extracts conventional initial source
   attack ranges; equal weights/reposition remain explicitly provisional.
4. Review original Activate/act functions and configure distance bands, weights,
   combos, recovery and special movement in `ai.json`. Do not mark accurate AI
   based only on extracted ranges.
5. Build with `tools/.venv/Scripts/python.exe tools/convert/build_boss.py
   bosses/DarkSouls1/CharacterFolder`. The build rejects duplicate imports,
   converts in a fresh workspace, verifies animation decoding/request coverage,
   merges all imported params, verifies encrypted rows and installs only the
   generated character/regulation package. Previous outputs are backed up.
6. Update catalog status and `spawnable` explicitly. PARTIAL entries may be
   spawnable for testing. Restart the game after regulation/package changes;
   F12 suffices for catalog/controller changes. Verify model, movement, incoming
   and outgoing damage, targeting, multiple attacks, death/reset/despawn.

Use `DS1_GAME_DIR` / `NR_GAME_DIR` for alternate installations. Original game
files are read-only. Generated assets and source extracts stay in `extracted/`
and `mod/`, locally ignored. See existing converter requirements and build.ps1
for the pinned Python environment and VS/vcpkg build.

For combat/equipment tuning alone, run
`tools/.venv/Scripts/python.exe tools/convert/build_params.py`. It reuses the same
merged-row collector as the full importer, writes a fresh report, backs up the
previous regulation and verifies every explicit field. Restart after updating
regulation. Source `modelDispMask0..15` selects original weapon/shield meshes;
inheriting donor masks previously hid the Soldier's equipment.

## Reused systems and current limits

Model conversion accepts split texture archives or embedded TPFs; optional
`import.texture_sources` supplies shared body textures (Asylum uses c2239).
Entries may also be objects such as `{"tpf":"parts/Common_Body.tpf"}` for
loose original DSR textures. Paths must resolve inside the source installation.
Golden Crystal Golem requires this shared body texture for its rescue meshes.
Missing source material textures fail the build. Source skeleton order,
animations/root motion, TAE attack timing, combat params and ragdoll mappings
are reused. Forced graph requests use event slots then unused attack selectors;
donor variants sharing a request ID are mapped together. Every converted clip
must have a request mapping by default. Larger imports may explicitly configure
`import.required_animations: "controller"`: all controller locomotion, attacks,
combos, reactions and death are prioritized and required, while every source clip
still converts and verifies. Unrequestable extra poses/cinematics remain listed
with `NO REQUEST SLOT` and cannot be played through the lab. The build report
records their IDs; retain this limitation in registry notes and assess it before
certifying COMPLETE. PLAYABLE requires verified controller/combat coverage.

Ragdoll export handles capsules and translated capsules/spheres. Spheres use
a negligible 0.1 mm capsule segment. Boxes use conservative enclosing capsules;
the export/log records this approximation. Other unsupported shapes fail
explicitly. Donor joint limits and Nightreign-specific physics/material fields
remain approximations. Natural stagger/poise needs further work.

Taurus, Capra, Asylum and Undead Soldier are PLAYABLE, not COMPLETE. Asylum and
Soldier now use reviewed source ground attack weights and combos; both passed
sword-only full kills, death, reset and despawn. Soldier's spear/shield meshes
are visible. Their special region/flight, guard, berserk and interrupt decisions
remain incomplete. Bell Gargoyles is PARTIAL with a built testing package and
provisional selection weights; fire, flight, tail cutting and the paired boss
encounter still need work. Audio/VFX, reactions and balance remain separate work.

An attack may set `combo_require_range: false` when its source script queues
the follow-up without checking distance again. The default is true, preserving
Taurus/Capra behavior. This prevents native knockback from cancelling reviewed
queued combos such as Asylum 3000 -> 3010. It does not implement source Lua
interrupts or conditional state transitions.

Weighted queued branches use `combo_branches`, for example
`[{"chance":35,"clips":[3004]},{"chance":45,"clips":[3004,3009]}]`.
The remaining probability ends the attack. Branches cannot coexist with `combo`;
all follow-ups need attack definitions and requestable clips. Armored Hollow's
two triple paths have played in the lab. This does not certify native interrupts.

Scaffolding accepts `--think` independently of `--goal`: lower Sentinel uses
think287010 and battle287001. Source poise is explicitly supplied with `--poise`;
the default is0. Normal enemies default to a4m lab spawn for initial validation.

`reposition_from_root: true` retains the initiating action's spacing odds across
queued follow-ups. Black Knight uses this because its side-step attacks have zero
post-action spacing while the same sword finisher also ends ordinary combos.
The default keeps existing per-finisher behavior.

Scaffolding preflights diffuse/bump references through `ds1_texture_deps.py`,
verifies shared candidates against actual original TPF names, and records
dependencies before conversion. Unknown references remain explicit blockers.
The utility also exports a reviewable JSON dependency report independently.

Build reports now include combat row coverage (melee, unsupported bullet/effect references, missing attack references) and the source TAE event conversion counts. Successful animation conversion does not certify source effects or AI completeness.

Attack keys are action IDs. Optional `animation` selects the physical clip (defaults to the key). Combo and band references name action IDs, which may share a clip while retaining independent follow-ups and spacing. Build request coverage resolves physical clips. Assassin action10003 is single3003; action3003 is the paired3003->3004, preventing a queued final3003 from accidentally extending that combo.
