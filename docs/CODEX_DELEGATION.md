# Claude -> Codex delegation (owner test phase, from 2026-12-08)

The owner is play-testing every enemy and reporting notes. To spend Claude's
token budget on coordination and the hard fixes, Claude hands self-contained
work to the Codex CLI (`codex exec`, the owner's ChatGPT login, model and effort
from `~/.codex/config.toml`) running in the background in this same working tree.

## Pieces

| File | Purpose |
|---|---|
| `tools/codex/PREAMBLE.md` | Standing rules prepended to every task: read AGENTS.md, never launch a game, never install unless `INSTALL: allowed`, stay in the task's file scope, no git writes, fixed report format |
| `tools/codex/delegate.sh <id> <task.md> [--full\|--ro] [--effort E] [--model M]` | Runs one task; logs in `.codex-tasks/<id>/` (gitignored): `prompt.md`, `events.jsonl`, `report.md`, `status` |
| `tools/codex/status.sh [id]` | Lists tasks / prints one report |
| `tools/codex/tasks/*.md` | Task texts (kept, so a task can be re-run or audited) |

Sandbox: default `workspace-write` (repo only, network on). `--full` removes the
sandbox; use it only for tasks that must build the DLL (vcpkg/MSBuild write
outside the repo). `--ro` for pure investigations.

## Division of work

- **Claude**: takes the owner's notes, files them per enemy, writes task texts,
  reviews Codex reports and diffs, does all installs (regulation, native package,
  DLL, `mod/`) one at a time and only when `nightreign.exe` is not running, writes
  the AGENTS.md handoff entries.
- **Codex**: one enemy or one system per task: root-cause digging in logs/data,
  data and tool edits, rebuilding one character offline, validators/CTest,
  progress-file notes. Ends with a report saying what it changed, what it verified
  and which install it needs.
- Two Codex tasks may run at once only when their file scopes do not overlap
  (shared builders such as `tools/convert/build_sekiro_regulation.py`,
  `src/lab/*.cpp` and the native package are one scope each).

## Task text template

```
TASK: <one line>
SCOPE (files you may create/edit): <paths>. Read anything.
INSTALL: not allowed | allowed (<which>)
OWNER NOTE (verbatim): "<what the owner said>"
<context Claude already knows: registry id, c-id, progress file, suspected cause>
<what done looks like + which offline checks to run>
```
