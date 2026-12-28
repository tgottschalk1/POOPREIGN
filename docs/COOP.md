# Co-op with a friend

Uses Daybreak's own multiplayer (its server redirector) with our own group name `POOPREIGN`. Not yet tested with two PCs;
what may go wrong in a run is in `COOP_AUDIT.md`, section 3.

## Once

1. The co-op files appear in `C:\GameMashups\PoopreignDaybreak` after the next normal `tools/daybreak/build_addon.py`.
2. Make the friend's folder (it is only laid out on your disk, nothing is sent):
   `tools/.venv/Scripts/python.exe tools/daybreak/friend_kit.py E:/ForMyFriend` shows the size, `--go` writes it.
   `--with-2d` adds the 2D bosses (25 GB, off with two players). Without them the two folders differ on that point;
   if you cannot find each other, try the same files on both PCs.
3. The mod contains files made from other games. Whether you hand it on is your decision.
4. The friend downloads Daybreak 2.1.9 Hotfix-1 and follows `READ ME FIRST.txt`. Both need Nightreign 1.3.3.
5. Compare: you run `tools/daybreak/friend_kit.py --check`, the friend runs `Check files.bat`. The lines must match.
   It compares names and sizes, not contents. After every new build, the friend needs the new files too.

## Every time

1. Both start `Play POOPREIGN CO-OP.bat` (not Steam's Play button).
2. Both wait in the Roundtable Hold until the green link line of the mod shows the other player's name. You must be Steam friends.
3. Invite through Steam while both games are already running.

On the first start, look in `PoopreignDaybreak\coop\cl_server_redirector.log`: it should show the redirect URL and the shard `POOPREIGN`.

## Save and safety

- Co-op uses `PoopreignDaybreakCoop.sl2`; the first start makes a new one. To bring your solo progress along: close the game, open
  `%APPDATA%\Nightreign\<long number>`, copy `PoopreignDaybreak.sl2` and name the copy `PoopreignDaybreakCoop.sl2`.
  If a co-op save is already there, back it up first.
- Never use these saves in the unmodded game.
- Always use the `.bat`, never `profiles\coop.me3` directly. The `.bat` refuses to start without the redirector and its server address,
  because the modded game would then go to the official servers.
- The server (`nightreign.fs-emu.net`) belongs to a third party, the same one Daybreak uses.
- The solo `.bat` stays offline.

## What two players share, and what not (2026-12-27; rules tested offline with two simulated PCs, never with two real ones)

Beside Daybreak's session, the two copies of the mod talk to each other through Steam (`src/poopreign/coop.*`), only between Steam
friends who run the same build with the co-op launcher.
With three players all three must be Steam friends of each other. Nobody may be "invisible" or "offline" in Steam.

| | |
|---|---|
| Run | Both play the leader's run (further loop leads): same Nightlord, night bosses, camps, loot, clock. Taken over in the Hold only |
| Damage of guns, strikes, items, MHW weapons | sent to the other game |
| Pile-up Nightlord fights | same crowd in both games, shared health; positions and attacks are each game's own |
| Raids | the leader's game starts them, both get one; every player fights the bodies of his own game |
| Passive items, stronger enemies from loop 2 on | on while linked |
| 2D bosses | never drawn in co-op; 3D ones take their place |
| Imported enemies of the map | steered by both games, both aim at the nearest player. They can stand or swing differently on the two screens |
| Page's Bell | off |

State files: `state/coop_run.json`, `state/coop_clock.json` (the solo run stays untouched).
