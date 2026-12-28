# Co-op audit: host + 1 friend (2026-12-27)

Read-only audit of code and files. **Nothing here was ever run with two players.** "Expected" means the code gives a reason,
not that it was seen. `src/lab/lab.cpp` was being edited by someone else during the audit, so its line numbers may drift;
function or variable names are given too. Points marked (general knowledge) do not come from files in this repo.

## Short answer

- Installed build: no co-op. `start_online = false`, no server redirector (`tools/daybreak/build_addon.py:108-131`).
- Plain Daybreak 2.1.9 with its own `.me3` on both PCs is the only route made for two players, and the friend needs about 6.4 GB.
- POOPREIGN in co-op is an experiment. A launcher change can probably get two PCs into one session, but 1,409 of the 1,430 placed
  imported enemies are steered by our DLL separately on each PC, each copy aiming at its own local player.
- The friend also needs our 41 GB folder: about 100 Mbit/s for a full hour. Without `mod/hollow_knight` (25 GB) about 16 GB.

## 1. How Daybreak does multiplayer

Paths are below `C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1`.

- `dll/ServerRedirector/cl_server_redirector.dll` (Church Guard), loaded early by Daybreak's `.me3` with `start_online = true` and
  `savefile = "NR0000.db2"`. The README calls it "our Multiplayer Solution"; without it "solo-play only". Seamless Co-op is
  not supported by Daybreak and cannot be combined with the redirector (ReadMe Q&A).
- `cl_server_redirector.ini`: `CL_SERVER_URL=https://nightreign.fs-emu.net` (third-party server), `CL_SERVER_PASSWORD` commented
  out (a password for the *server*, not for a party), `CL_CUSTOM_SHARD_NAME=Daybreak` (max. 16 characters),
  `CL_USE_ALT_SAVE=false` (the ini demands another tool that gives an own save; me3's `savefile` does).
- Joining (ReadMe): a normal Steam invite, but **the friend's modded game must already be running**; accepting an invite with the game
  closed starts the retail game and fails. No party password is described there. The game's own matchmaking password
  would be the alternative (general knowledge, not checked).
- Own shard: the ini says the shard name puts "matchmaking and data into its own category", so for example `POOPREIGN` should
  separate us from normal Daybreak players. Not tested. The DLL also tries to detect different mods and separates those users ("not perfect"),
  method unknown: **both PCs should have byte-identical mod folders**, or they may not find each other.

What our launcher needs:
1. A copy of `cl_server_redirector.dll` in our own folder with our own `.ini` beside it (with Mod Engine 3 the ini is read next to the DLL).
   Do not edit Daybreak's ini. Set `CL_CUSTOM_SHARD_NAME=POOPREIGN`, leave `CL_USE_ALT_SAVE=false`.
2. In a *separate* co-op `.me3`: that DLL as the first `[[natives]]` with `load_early = true`, `start_online = true`, and an own
   `savefile` (for example `PoopreignCoop.sl2`), so the solo save is not used online.
3. The same files on both PCs. ChanceSetter must stay out: its Nightlord odds would work against our Nightlord choice.

**Account warning:** `start_online = true` without a working redirector would take a modded game to the official servers. The ReadMe's
"no ban" answer depends on the redirected URL and a separate save. The online profile must never be made without the
redirector entry, and the redirector's log should show the URL and shard on the first start. Using this third-party server is the owner's decision.

## 2. What our DLL does when the session is not solo

Solo test: event flag 203 = alone, 202 = others (`src/poopreign/loop_run.cpp:320-329`, result in `Progress().solo`). If the flags cannot be read the last
answer stays, and the start value is "solo". There is **no host check, no ownership check and no network message anywhere in `src/`**.

Switches itself off with a second player:

| System | Evidence |
|---|---|
| Invasions / raids, both runtimes | `raid_runtime.cpp:187-188`, `invasion_runtime.cpp:186` |
| Passive items: effects, chest and boss pickups, Nightlord reward | `items.cpp:331-334` (`Allowed`), `:607` |
| Enemy scaling from loop 2 on | `loop_run.cpp:332` |
| 2D fights (Hollow Knight, Silksong, Terraria) | map sets a MULTI effect (`tools/daybreak/hk_stream.py:72`), the state machine stays idle (`hk_run_state.hpp`, `State::Idle`); the map ends the unclaimed host |

Keeps running with no guard:

| System | Evidence | Risk |
|---|---|---|
| Controllers of native map enemies (`nativeOwned=true`) | adoption block "Adopt already-created native map actors", `lab.cpp:~2505`; ticked with `worldPlayer = game::MainPlayer()` | each PC picks its own attacks at its own player and writes animation, position, yaw, HP |
| Aggro range | pause test `!engaged` in the same loop; `game.cpp:628` (12 m default) | measured to the local player: active on one PC, idle on the other |
| Summons, helpers and phase bodies of controllers | `TakeSummons()` -> `worldQueue` -> `spawner.request`, `lab.cpp` | debug-created bodies, once per PC; no replication known |
| Invisible impact host (hits of RoR2, Minecraft, Valheim, HD2 projectiles) | `hostPending`, `lab.cpp:~2650-2680`; `mc_host.cpp:107-119` | one per PC, aimed at the local player. May work by accident, or count twice |
| Boss heals, phase thresholds, armour | `game::SetHp` in `boss_ai.cpp:678,946`, `ror2_ai.cpp:938,959`, `hd2_ai.cpp:183,240`, `vh_ai.cpp:819,886`, `mc_ai.cpp:1043,1063` | both PCs write; health can jump |
| Nightwatch guns | `gunner.cpp` `Deal()` -> `SetHp` | a plain memory write (`game/chr.cpp:119-122`): not a networked hit |
| Strikes | `callins.cpp` `Hurt()` -> `SetHp`; `callins_native.hpp:10` "only this machine sees the bullet" | friend sees nothing; damage may not count |
| MHW weapons (own damage) | `mhw_weapon.cpp:1422,1429,1542,1578` -> `SetHp`; during a swing, a further health loss of the same enemy counts as a double hit and is *undone* (`:1425-1430`) | a partner's hit in that moment can be erased or replaced |
| Endless loop | `loop_run.cpp:256-335`; character-reset hooks in `loop_carry.cpp` | every PC has its own seed, loop, Nightlord |
| Loop tables written into the regulation | `loop_run.cpp:102-150`, `loop_tables.cpp:119-136` (night bosses `bossId1/2`, camps `variationId`, loot, shops) | **different seeds = different map contents** |

The seed is random per PC (`Seed()`, `loop_run.cpp:67-70`) and again after every defeat (`:288`, `:89`). At loop 1 the Nightlord is one of three
(tier 1: Gladius, Adel, Gnoster), so two fresh PCs hide each other's Nightlord in about 2 of 3 cases.

State files (`endless_run.json`, `endless_clock.json`, `endless_invasions.json`) are local to each PC and never synchronised. The save file is separate
(`PoopreignDaybreak.sl2`). A won run keeps the character (`carry`) on that PC only; hero changes are refused while a run is carried (`loop_carry.cpp:48-56`).

How many enemies are affected (installed `native_manifest.json`, 1,131 encounters, 1,430 members): **1,409 are driven by the DLL**, 21 (Elden Ring) use the
engine's own AI. Daybreak's and the game's own enemies are not touched by these controllers.

## 3. Host + 1 friend, same build, with the redirector added

| System | Rating | Reason |
|---|---|---|
| Finding each other | unknown, plausible | same tool as Daybreak; own shard and mod detection untested |
| Daybreak's own enemies, map, weapons | expected to work | engine-driven; Daybreak is made for it |
| Nightlord choice, night bosses, camps, loot, shops | **broken with different seeds**, plausible with equal seeds | tables are a pure function of seed + loop |
| 21 Elden Ring imports (engine AI) | expected to work | placed in the map, engine AI |
| 1,409 DLL-driven imports: existence, death, rewards | plausible | placed by the map and its events, not by the DLL |
| ... their movement and attacks | **unknown, likely visibly out of sync** | two controllers, two targets; which PC the engine lets decide is unknown |
| Their summons, helpers, projectile hits | likely local to one PC | debug-created bodies |
| Ordinary weapons incl. native-swing Minecraft / Valheim weapons | expected to work | engine attacks |
| Guns, strikes, MHW extra damage | likely broken for the guest, uncertain for the host | direct HP writes; the partner sees no effect |
| Co-op health of imports | expected to work | common event 90015012 per body (`tools/daybreak/encounters_stream.py:250`) |
| Invasions, passive items | off | solo gate |
| 2D boss nights | off, night should pass without a fight | the map ends the unclaimed host; its script death pays no runes or reward (`hk_run.cpp`, comment at `kNaturalDeath`) |
| Loops 2+ | possible but too easy | scaling is solo-only; the clock keeps counting |
| After a defeat | broken | both PCs roll new, different seeds |
| Crash risk | unknown, higher than solo | debug spawns and direct writes in a networked session |

## 4. What the friend needs

- The same Nightreign version. The DLL uses fixed addresses of exe 1.3.3 (`callins_native.hpp:5`, `loop_carry.cpp:78-90`); on another version the checked parts
  switch off, including the endless loop, and that alone would make the PCs differ.
- Daybreak 2.1.9 Hotfix-1, downloaded by themselves: `mod` is 6.4 GB.
- Our folder: 41 GB in `mod` (hollow_knight 25, chr 6.3, audio 3.9, music 3.4, sfx 0.75, ror2fx 0.74, menu 0.74, parts 0.51), about 55 MB in `bin`, `bosses`, `data`.
  `logs`, `terraria_worker` and `state` need not be copied. `hollow_knight` is not used while two players are in the session, but leaving it out makes
  the folders differ (mod detection, see 1).
- me3 0.13.0 (17 MB, `tools/me3-0.13.0` of this repo).
- Much of our folder is made from files of other games the owner has installed. Whether to hand it on is the owner's decision.

Hard-coded paths:

| Where | Path | Effect on another PC |
|---|---|---|
| `Play POOPREIGN + Daybreak.bat` (`build_addon.py:142`) | `C:\GameMashups\NightreignBossMashup\tools\me3-0.13.0\bin\me3.exe` | **does not start** |
| same `.bat`, and `profiles/bosslab.me3` | `..\Daybreak\Daybreak 2.1.9 Hotfix-1` | relative: works if both folders are siblings with these exact names |
| `PoopreignDaybreak/tools` | link into this repo | dead link; no runtime use found |
| `data/ds2_grabs.json`, `ds3_grabs.json`, `er_grabs.json` | `C:\GameMashups\...`, `C:\Users\you` in `work` / `backup` | build notes, the DLL does not read `work`; they do reveal a user name |
| `src/lab/terraria.cpp:116` | Steam's default folder | looked up through the registry first; 2D only |
| `src/platform/d3d12_overlay.cpp:198,205` | `C:/Windows/Fonts` | normal on Windows |

The simplest answer is the same layout on the friend's PC: `C:\GameMashups\Daybreak`, `C:\GameMashups\PoopreignDaybreak`, and
`C:\GameMashups\NightreignBossMashup\tools\me3-0.13.0`.

## 5. Smallest set of changes, by value (not made)

| # | File, function | What | Risk |
|---|---|---|---|
| 1 | `tools/daybreak/build_addon.py`, `main()` | Write a second, separate co-op profile + `.bat` (section 1), me3 path relative with a copy of me3 in our folder. Solo launcher unchanged | low for the mod; server and account points above |
| 2 | no code: copy `state/endless_run.json` and `endless_clock.json` | With both games closed, copy the host's two files to the friend before each start. Same seed + loop = same Nightlord and tables. Repeat after every defeat | low |
| 3 | `loop_run.cpp`, `Seed()` and its callers `OnReturnToHold`, `Tick` | Derive the next seed from the old one (fixed mixing) instead of random, so equal files stay equal after a defeat. First run stays random | low |
| 4 | `lab.cpp`, summons / helper queue / impact host; `loop_run.cpp` | One shared `Multi()` helper (202 on or 203 off, unknown = multi). In multi no debug-created summons and helpers. Keep the impact host at first: without it projectile enemies do no damage | low to medium; some bosses lose adds |
| 5 | `gunner.cpp` `Deal`, `callins.cpp` `Hurt` / `Tick`, `mhw_weapon.cpp` HP writes | In multi: no strikes, no guns, no MHW health correction (or a "solo only" notice) | low; costs content |
| 6 | `lab.cpp`, world actor loop (`worldPlayer`) | Drive each enemy on one PC only and aim at the nearest player of the session | **high**: needs a proven "who owns this enemy" read, which we do not have. If animations are not passed on by the engine, enemies stand still for the other player. Not blind, not today |
| 7 | `loop_run.cpp:332` | Allow scaling in multi | medium: both PCs would apply it; only after a test |

### A 10 minute test that decides whether 6 is worth it (needs 1 and 2)

1. Both start, same shard, invite while both games run. Compare the seed in both `endless_run.json` and the Nightlord row.
2. At one imported camp: do both see the same attacks? Does its health agree?
3. The friend switches the DLL AI off (F1 menu, button "Boss AI"; the F9 key only works in test mode, `lab.cpp` `Hotkeys`, `Cmd::ToggleAi`). If the enemies still move correctly for the friend and still attack them, the engine passes the
   host's control on, and "host drives, guest does not" is right. If they freeze, both must drive.
4. The guest fires one gun shot: does the health drop on the host's screen?
