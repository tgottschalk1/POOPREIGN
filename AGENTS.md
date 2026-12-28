# Start here (AI agents)

1. C++ mod DLL: `src/` (build: `tools/build.bat`). Import and build tools: `tools/`. Creature definitions: `bosses/`, `data/`. Tests: `tests/`.
2. The public package is made by `tools/public/build_public.py`; its header lists the steps. It uses only this project's own
   work and the untouched game's files. `tools/public/no_foreign_assets.py` must say OK before anything is shared.
3. Never commit game files, converted game files, decompiled code or save files. `extracted/`, `mod/`, `bin/` stay out of Git.
4. Play offline only, with Easy Anti-Cheat off. Never connect to the official servers.
5. Scripts expect this repository at `C:/GameMashups/PoopreignSolo_src` and the game in Steam's default folder. Clone there, or adjust them.
6. New content must be your own: own names, shapes, sounds and texts.
7. Say what you tested in the game and what you did not.
