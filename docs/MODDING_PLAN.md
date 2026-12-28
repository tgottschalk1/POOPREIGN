# ELDEN RING NIGHTREIGN modding plan (recon, 2026-10-04)

- Install: `C:\Program Files (x86)\Steam\steamapps\common\ELDEN RING NIGHTREIGN` (Steam 2622380), exe `Game\nightreign.exe` v1.3.3.0 (2026-07-06)
- Engine: FromSoftware's own engine (same family as ELDEN RING 1.x): native x64 C++, `.bdt/.bhd` archives, `regulation.bin` params, Havok.
  `um scan` says "Unity" - false positive from the bundled `ArtbookOST` (digital artbook app), not the game.
- Anti-cheat / online: EasyAntiCheat (`start_protected_game.exe`, `easyanticheat\`). Online matchmaking with FromSoftware servers.
  Verdict: moddable OFFLINE only, with EAC off; never take modded files or a modded process online (bans).
- Saves: `%APPDATA%\Nightreign\<steamid>\` (back up before any modded launch - assumed path, verify)
- Leftovers: `Game\SeamlessCoop\` holds only crash dumps from 2025-07 - the mod itself is no longer installed.

## Community route
- me3 (Mod Engine 3) supports `--game nightreign`; the copy at `C:\GameMashups\EldenTD\tools\me3-0.13.0` already lists it.
  Launches without EAC and blocks matchmaking by default. Same route EldenTD uses for ELDEN RING.
- Smithbox (github.com/vawser/Smithbox): param / map / model / text editors with Nightreign support (regulation.bin).
- Nexus (nexusmods.com/eldenringnightreign): Seamless Co-op (Yui: duos, own servers, EAC off), offline launcher without EAC,
  solo balance param mods (Fun is Allowed, Better Scaling), uncapped FPS / ultrawide, server redirector.

## Routes, easiest first
1. Data mods: regulation.bin params via Smithbox (balance, items, enemies, scaling), loaded by me3. No code.
2. Native DLL mods via me3 (C++ like EldenTD): hooks, tasks, overlay. EldenTD's ER layer is NOT directly reusable:
   different exe, so every RVA / struct offset / singleton must be re-found (fromsoftware-rs has partial Nightreign work - check).
3. Mashups: Nightreign <-> Elden Ring / BTD6 content via the same EldenTD pieces (sim, BTD6 extraction) once step 2 exists.

## Unknowns to resolve first
- Exact save path and a backup; solo/offline play without the Nightreign servers (expeditions need online?) - test with the offline launcher / me3.
- Which fromsoftware-rs / community structs exist for Nightreign 1.3.3 (WorldChrMan, CSTask, params).
