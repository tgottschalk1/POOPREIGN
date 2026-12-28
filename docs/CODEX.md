# Codex menu

Opens at the Visual Codex in the Roundtable Hold with the interact key (F / Y). A button in it leads to the game's own codex, another ends the run.
F1 is the developer panel: only with a file `developer.on` beside the .bat (never in a copy for others).

- **Switches**: one per game, enemies and weapons apart. State: `state/codex.json` (names, not bits). Bits: `src/poopreign/codex.hpp`, same order in `tools/daybreak/loop_tables.py` (`ENEMY_GROUPS`, `WEAPON_GROUPS`).
- **How a switch works**: `loop_run.cpp` writes the tables in the Hold (`LoopTables::For(..., off)`).
  - night bosses and evergaols: another boss of the same night; camps and field bosses: another variation of the place, at last the game's own
  - raids: units that are off are not bought; pile-up Nightlord fights: a crowd with an off game does not come
  - single enemies on the map (m60): cannot be replaced at run time. The DLL applies effect 99991004, their map event hides them (`HIDE_EFFECT`)
  - weapons: our `EquipParamCustomWeapon` rows become an ordinary weapon of the same rarity; strikes: weight 0 and other goods at the merchants
  - Nightlords and Daybreak's extra bosses are not switched. All off = base game.
- **Co-op**: the leader's choice counts (`coop::Run::off`).
- **Unlocks later**: an unlock is a second mask ORed into the choice before `codex::Use`.
- **Texts** `data/codex/entries.json` (`tools/codex/check_entries.py`), **models** `extracted/codex/models/*.pmdl` (`tools/codex/models.py`), 2D bosses `data/codex/sprites.json` (references only), weapon pictures `data/codex/pics/weapons`.
- **Notes**: "Send" writes `feedback/*.txt` and copies the text. With an address in `data/codex/feedback.json` (`url`) it is also posted there as `{"content": text}`. The report holds only notes, loop, version and switches.
- Tests: `CodexTests <loop_tables.json>`.
