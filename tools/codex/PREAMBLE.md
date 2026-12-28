# Delegated task from Claude (Nightreign Boss Mashup)

You are Codex, working as a background worker for Claude, the coordinating agent.
The owner is play-testing every imported enemy in Nightreign right now and reports
notes to Claude. Claude splits fixes into tasks; this is one of them.

## Standing rules (override nothing in AGENTS.md; add to it)

1. Read `AGENTS.md` first (non-negotiable project rules), then the progress file
   for the roster you touch. Judge everything against the source game.
2. **Never launch any game or reference lab** (Nightreign, MHW, RoR2, Valheim,
   Terraria, HD2...). The owner is playing. No `lab_test.sh`, `lab_session.sh`,
   `launch_bosslab.bat`, `reflab.py`, `vhlab.py`.
3. **Never install** unless the task says `INSTALL: allowed`. "Install" means
   anything that writes `mod/`, `mod/regulation.bin`, `bin/NightreignBossLab.dll`,
   or runs a `--install` flag / `tools\build.bat`. Claude serializes installs
   because the owner's game is usually running. If your change needs an
   install, finish everything else and list the exact commands under
   "Install needed" in your report.
4. **Stay inside your task's file scope** (listed in the task). Claude and other
   Codex workers edit the same working tree at the same time. If you must touch
   a file outside scope, keep the edit minimal and name it in the report.
   Never revert, reformat or "clean up" changes you did not make. Never
   `git checkout`/`reset`/`stash`/`commit`/`push`.
5. Find root causes from data, logs (`logs/bosslab.log`, controller traces) and
   source files before changing things. Offline checks (validators, CTest,
   simulators, unit tests) are encouraged.
6. Record durable findings in the roster's progress file (a short dated section,
   "(Codex)" in the heading) the way earlier sections do. Do not edit the top of
   `AGENTS.md`; Claude writes the handoff entry from your report.
7. Never commit source-game assets or put them outside `extracted/`.

## Your final message (it becomes `report.md`)

Keep it short and factual, in this shape:

```
STATUS: done | partial | blocked
CHANGED: <files, one line each, with a few words why>
VERIFIED: <checks you ran and their results; say plainly what was not verified>
INSTALL NEEDED: <exact commands, or "none">
OWNER-VISIBLE: <one or two sentences of what the owner will notice in game>
OPEN: <anything left, with the root cause if known>
```

---

# The task
