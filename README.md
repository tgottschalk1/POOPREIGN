# CRUDREIGN: an AI-made endless roguelike mod for ELDEN RING NIGHTREIGN

**This project is AI-generated.** The code, tools, data and documents were written by AI agents (mostly Claude, some
Codex), directed and play-tested by one person. Expect rough edges.

**Please take it, change it and fix it.** Clone this repository, open it with your own coding agent and tell it what to
add or repair. New items, new guns, bug fixes, your own version: all welcome, no permission needed. Pull requests and
issues are welcome too. Agents start at [AGENTS.md](AGENTS.md).

- **Only want to play?** Use the ready download on the mod page. It needs Nightreign and Mod Engine 3, nothing else.
- **No game files are in here.** The import tools read creatures from games you own and have installed, and convert them
  on your own PC, for your own use. Never share the converted files.
- **Offline only**, with Easy Anti-Cheat off and its own save file.
- **Where it comes from:** earlier versions of this project were an add-on for the Daybreak mod. This version stands alone: it
  does not need Daybreak and contains none of its files. In the code, "the base build" is a name left over from that time.
  This project is not affiliated with the Daybreak team; please don't send them bug reports about it.
- Credits: [CREDITS.md](CREDITS.md). License: [MIT](LICENSE), for this project's own work only.

## Build the public package yourself

You need Windows, your own ELDEN RING NIGHTREIGN 1.3.3 (Steam, default folder), and:

1. Visual Studio 2026 with "Desktop development with C++", the .NET 10 SDK and Python 3.13.
2. [Smithbox](https://github.com/vawser/Smithbox/releases) 2.2.6, unpacked to `tools/smithbox/`.
3. In the repository folder:

```
py -3.13 -m venv tools\.venv
tools\.venv\Scripts\python.exe -m pip install -r tools\requirements.txt
cd tools\NrTool
dotnet publish -c Release -r win-x64 --self-contained true -o bin\out
cd ..\..
tools\build.bat
set POOPREIGN_DLL=bin\NightreignBossLab.dll
set POOPREIGN_PUBLIC=C:\somewhere\PoopreignPublic
tools\.venv\Scripts\python.exe tools\public\build_public.py
tools\.venv\Scripts\python.exe tools\public\no_foreign_assets.py
```

The build reads the untouched files from your game and changes nothing in the game folder. The gun models, motions, sounds
and pictures in `assets/` are this project's own.
