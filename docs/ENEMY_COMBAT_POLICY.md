# Enemy damage policy - 2026-11-02

Owner requirement: enemies must never damage each other, including mixed-game
Nightlord groups and future imports. The shared regulation builder enforces:

- Every hostile NPC faction uses Enemy (team 6), including generated encounter
  actors, source phases, summons and imported variants.
- Every `AtkParam_Npc` row has `friendlyTarget=0`.
- Every `Bullet` row has `isHitBothTeam=0`, including secondary/chained bullets.

Attack damage and player attack rows are unchanged. Friendly/neutral NPC factions
are preserved. NPC self-target behavior is separate (e.g. Creeper self-destruction).
Native encounter compilation also authors team 6 instead of copying different
source factions. This covers ordinary enemy attacks without health restoration
or invincibility cheats.

`tools/poopreign/combat_policy.py` merges policy changes into full, append-only
and targeted shared regulation builds. New rows and inherited helper rows are
included. It rejects empty/incompatible parameter dumps. Preserve the combined
regulation and use `tools/convert/build_sekiro_regulation.py`; the older standalone
DS1 vanilla-regulation installer is not a combined-roster build path.

To inspect/build/read back a snapshot while the game is running:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/combat_policy.py --stage
```

Only `extracted/combat_policy/<timestamp>/` is written. The receipt records table
changes, hashes and binary readback. Never copy this staged regulation over later
imports. If an amendment install is needed after the game is closed, the receipt
provides the shared-builder command; that builder reapplies policy to the current
combined regulation and refuses installation if the game is running or the live
file changes during conversion.

The 09:18 snapshot already conformed: 3,148 enemy NPC rows use team 6, all 15,785
NPC attack rows have friendlyTarget 0, and all 14,021 bullets have isHitBothTeam 0.
No policy changes were necessary in that snapshot. Other import builds are active
in the workspace; disk readback does not establish what the running game loaded.
No DLL/mod installation or gameplay test was performed by this continuation.

Four offline regressions cover faction preservation, attack/projectile filtering,
new inherited imports, idempotency and Taurus's excluded source-map jumps.
See `tests/test_combat_policy.py` and `docs/TAURUS_DEMON.md`.
