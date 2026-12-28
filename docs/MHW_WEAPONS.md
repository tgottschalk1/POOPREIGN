# MHW tier-1 weapons (started 2026-11-30)

Owner request 2026-11-30 (after the Great Sword fixes, `docs/MHW_GREATSWORD.md`): import the other tier-1 MHW weapons -
Iron Katana I, Hunter's Knife I, Matched Slicers I, Iron Hammer I, Metal Bagpipe I, Iron Lance I, Iron Gunlance I, Proto
Iron Axe I, Proto Commission Axe I, Iron Blade I, Chain Blitz I, Iron Assault I, Iron Bow I. The Great Sword (Buster
Sword I) keeps its hand-tuned pipeline; the others go through a generic one built from MHW's own data.

## MHW facts used (all from the owner's install)

| wp | class | weapon | wp_dat row | true raw (shown) | model folder | NR item / model / anim ids |
|---|---|---|---|---|---|---|
| 00 | Great Sword | Buster Sword I | l_sword 7 | 80 (384) | wp/two/bs_two001 | 91020000 / 9100 / 70xxxx |
| 01 | Sword and Shield | Hunter's Knife I | sword 8 | 80 (112) | wp/one/bs_one001 + bs_sld001 | 92010000 / 9101 / 71xxxx |
| 02 | Dual Blades | Matched Slicers I | w_sword 8 | 80 (112) | wp/sou/bs_sou001 + bs_sou_r001 | 92020000 / 9102 / 72xxxx |
| 03 | Long Sword | Iron Katana I | tachi 6 | 80 (264) | wp/swo/bs_swo001 | 92030000 / 9103 / 73xxxx |
| 04 | Hammer | Iron Hammer I | hammer 8 | 80 (416) | wp/ham/bs_ham001 | 92040000 / 9104 / 74xxxx |
| 05 | Hunting Horn | Metal Bagpipe I | whistle 6 | 80 (336) | wp/hue/bs_hue001 | 92050000 / 9105 / 75xxxx |
| 06 | Lance | Iron Lance I | lance 7 | 80 (184) | wp/lan/bs_lan001 + bs_sld001 | 92060000 / 9106 / 76xxxx |
| 07 | Gunlance | Iron Gunlance I | g_lance 6 | 80 (184) | wp/gun/bs_gun001 + bs_sld001 | 92070000 / 9107 / 77xxxx |
| 08 | Switch Axe | Proto Iron Axe I | s_axe 7 | 80 (280) | wp/saxe/bs_saxe001 | 92080000 / 9108 / 78xxxx |
| 09 | Charge Blade | Proto Commission Axe I | c_axe 6 | 80 (288) | wp/caxe/bs_caxe001 + bs_sld001 | 92090000 / 9109 / 79xxxx |
| 10 | Insect Glaive | Iron Blade I | rod 7 | 80 (248) | wp/rod/bs_rod001 | 92100000 / 9110 / 80xxxx |
| 11 | Bow | Iron Bow I | bow 13 | 140 (168) | wp/bow/bow001 | later |
| 12 | Heavy Bowgun | Iron Assault I | hbg 12 | 140 (210) | wp/hbg/bs_hbg001 | later |
| 13 | Light Bowgun | Chain Blitz I | lbg 13 | 150 (195) | wp/lbg/bs_lbg001 | later |

- **Stats** `tools/weapons/mhw_weapon_stats.py` -> `data/weapons/mhw_weapon_stats.json`: `common/equip/<class>.wp_dat`
  (66-byte rows: raw u16 @23, sharpness id @21, name gmd index @58; guns 69 bytes, raw @25), `kireaji.kire` (cumulative
  colour ends of 400, the weapon's own bar is 50 shorter than with Handicraft 5).
- **Motion values** `tools/mhw/mhw_hunter_col.py`: `hm/wp/wpNN/collision/wpNN.col` group list (attack index) + its
  `ATK\0` block (218-byte entries, float MV at +12). The group of a hit window comes from the timeline's group track
  (hash 2996226662), which can change during a motion (GS True Charged Slash: group 18 then 21 at frame 95).
- **Action graphs** `tools/mhw/mhw_fsm.py` -> `extracted/mhw/hunter/wpNN_fsm.json` / `_dump.txt` (all 14). A node is an
  action (number < 1000 = the hunter's logged action id; class names from the lab's `hunterdump`, e.g.
  `nHmAction::Wp03::cStub`) or a LINK motion; links are gated by named FSM properties (△ Y, ○ B, × A, R = RT, レバー
  stick, キープ held, 溜め解放 released) and state flags. Bow / bowguns have tiny graphs (shooting is code-driven).
- **Banks**: motions 1 idle, 2 draw, 3 sheathe, 4 walk are the same in every weapon bank `hm/wp/wpNN/mot/wNN_00`.
- **Icons**: row 15 of `ui/common/tex/cmn_item00_ID.tex`: 0 SnS, 1 GS, 2 LS, 3 DB, 4 Lance, 5 GL, 6 Hammer, 7 HH, 8 SA,
  9 CB, 10 IG, 11 LBG, 12 HBG, 13 Bow.

## Reference lab (MhwRefLab, `tools/mhw/reflab/`)
- `Player:ChangeWeapon` crashes MHW inside a quest: swap in Astera (`mhwlab.py boot 0`, `cmd hunterweapon <wp> 1`),
  then `cmd quest 533`. The boot key sequence can land in the wrong menu (a leftover padfile in `reflab_cmd.txt`
  pressed buttons on the title screen once): clear `reflab_cmd.txt` before `start`, check a screenshot.
- `weapon_explore.py <wp>`: breadth-first over the FSM with the virtual pad; a node's recipe = the exact taps that
  reached it, each just before the observed transition (MHW buffers to the combo point). A link is credited only when
  the logged action is the target's action number (a gated move falling back to another action is not).
- `weapon_fuzz.py <wp>`: random sequences of the weapon's own inputs; keeps every action -> motion seen and times of
  links between consecutive actions (gauge / mode gated parts the explorer cannot reach).
- `explore_all.py <wp...> [--rounds N] [--fuzz N] [--no-explore]`: the batch (Astera swap, quest, hunterdump, both).

## Pipeline
1. `tools/weapons/mhw_weapon_model.py wp/<folder>/bs_<folder>001/mod/bs_<folder>001 <model> --grip 0 --scale 1.14
   --capsule <tip cm> [--left <stem of the shield / second blade>]` -> `extracted/mhw/weapons/wp_a_<model>[_l]`.
   The left piece becomes the item's `_l` part (own texture names, suffix S) and the item is paired
   (`isDualBlade` 1, DLL arm style 3), so the left hand shows it.
2. `tools/weapons/mhw_weapon_moveset.py <key|all>` -> `data/weapons/mhw_<key>.json`: motions (role `m<motion>` or
   `m<motion>_f<entry frame>`), hit windows + MVs, the graph (`graph.nodes`: role, edges {in, at, to}, auto), the
   weapon row. An action that plays a lead-in motion then its attack part-way (LS cStepSlash: 131, then 101 at
   frame 48) uses the motion that hits. Links not timed in the lab: combo point = last hit window + 13 frames.
3. `tools/weapons/er_weapons.py --install` builds every MHW weapon file that has a weapon row and a model
   (`weapon_mhw.datafiles()`): retargeted clips (`mhw_hunter.Retarget(left=True)` for wp01+: L_Weapon follows MHW's
   fn 30), TAE (attack windows, JT 7 Disable Turning, blend, hide), Event states, params, icons, names, parts.
   Then `tools/lab/install_lab_warps.py --install` (award events) and `bash tools/ror2/reinstall_regulation.sh`.
4. DLL (`src/lab/mhw_weapon.cpp`): one config per MHW weapon file, picked by the weapon in the active right slot;
   generic weapons run `GraphTick`. Inputs (pad / mouse+keyboard as for the Great Sword): Y LMB, B RMB, A Space,
   RT Ctrl; tokens Y B YB A RT RT+Y RT+B RT+YB with stick F/B/L/R/S, held (~) and released (^) links. Damage, flask,
   draw / switch-away are shared with the Great Sword.

## Status
- 2026-11-30: stats, graphs, MVs, models (13 primary + 4 left pieces), lab tools, generic compiler, build loop and
  DLL runner written. Long Sword first compiled from a partial exploration (41 nodes, 9 attack moves); lab batch
  running for the other melee weapons. Bow / bowguns not started (projectiles + ammo need their own runtime).

## 2026-12-22 (Codex) Offline melee staging

No game or lab launched. No install. Great Sword data, recordings and runner unchanged.
The existing staging tree already contained all ten primary models and five paired pieces.
The compiler now selects grounded FSM actions by recording and collision label, splits OP17
alternatives, preserves LINK clips and gives finishers explicit returns to drawn idle.
An estimated input uses the last damaging window end + 13 frames, 60% of a nonattack
clip or 0.05 s from idle (GraphTick takes idle presses immediately). Clip-end autos
have no input timing. Full-clip timings past a shortened entry's blend-out are estimated anew.

The generic TIML reader uses sparse motion ids (wp03 motion 170 exists despite the bank
having 164 entries), the actual .col count at +20 (+8 is version 111), and both group
tracks. Dual Blades motion 123 only fires bit 2. Motion 111 has 16 contacts in 13
native windows. Simultaneous contacts add their MVs and overlapping windows end at
the next start because the host accepts one attack behavior at a time.

| Weapon | Parts | Attack actions / clips total | Lab / estimated input links | Runner limits |
|---|---|---|---|---|
| Long Sword | 9103 | 16 / 35 | 30 / 111 | Spirit I–III, Roundslash, Spirit Thrust and Foresight Slash play. No spirit meter, aura tiers, evade-success flag or hit-confirmed Helm Breaker. |
| Dual Blades | 9102 + second blade | 18 / 22 | 25 / 25 | RT enters a demon chain including Y+B dance. No persistent Demon/Archdemon mode, stamina drain, gauge or demon dash. |
| Sword and Shield | 9101 + shield | 17 / 25 | 26 / 63 | Backstep into charged slash, guard slash and rush entry. No blocking, Perfect Rush timing or separate shield hit origin. |
| Hammer | 9104 | 13 / 26 | 0 / 53 | RT starts 132, held RT continues to 133. Early release or timeout gives I, release during 133 gives II, holding into the next combo point gives III. No real charge clock, power charge, stamina or hit confirmation for Big Bang. |

## 2026-12-22 (Claude) Mechanics, guarding, sounds, trails, variants

The runner-limit column of the Codex table above is older than this section.

**Lab.** `explore_all.py wp.. --rounds 6 --params --fuzz 50` maps a weapon (about 7 minutes each). `weapon_explore.py`
starts held inputs 0.2 s after the previous move and follows chains by itself (hold, charge, release). MHW's tutorial
popups block all inputs until pad A confirms them. `dump_params.py wpNN` reads the decrypted wpNN_param object from the
running lab; the wp01 and wp02 dumps so far are the wrong object. `takes.py hammer|db` holds the targeted measurements
that are still to be run. `hmem.py` reads gauges from the weapon object (Long Sword: gauge +0x2368, aura +0x2370, aura
time +0x2374, grace +0x2390).

**Graph.** MHW takes the first link whose conditions hold, so links the runner can judge (`GATES` in
`mhw_melee_routes.py`) are all kept in MHW's order; of the rest one per input stays. `FlagsMet` judges them at runtime.
Link motions enter their target part-way at the frame the lab showed (`lab_entries`).

**Values** are in `data/weapons/weapon_mechanics.json`, each marked param, lab or estimate.

| Weapon | Now carried between moves | Still open |
|---|---|---|
| Long Sword | Spirit Gauge, aura, gated Spirit Blades, free Roundslash after a Foresight hit | gain of most moves is an estimate |
| Hammer | charge levels by hold time, Power Charge, Big Bang only after hits | level times and power multiplier are estimates |
| Lance | guard, counter stance (1.97 s, early release, answers a blocked hit), rush | stamina, guard dash |
| Sword and Shield, Gunlance, Charge Blade | guard, guard moves | shelling, phials, stamina |
| Dual Blades | runner code only | no data or routes yet: Demon Mode does nothing |

**Guard.** While a guard node plays and the nearest enemy is in front, SpEffect 66990700 (90 % cut, no poise damage) is
renewed every 0.1 s. The cut is an estimate. MHW's guard levels, chip rules, stamina cost and knockback are missing.
Not tested in game yet.

**Y+B.** If the first button already started its own move, a second within 0.12 s goes back and takes the Y+B link.

**Sounds and trails.** `mhw_weapon_audio.py` / `mhw_par_bank.py` turn the timeline sound ids into one pack per weapon,
`mhw_weapon_blade.py` gives the blade line for the trail. Lab command `mhw combo:` plays timed inputs.
`YieldTick` hands control back so the map, menus and interactions work with an MHW weapon out.

**Variants.** `mhw_variants.py models|stage|install`: 20 further MHW weapons (two per class except Great Sword) with
their own model, name and stats on the class moveset; list in `data/weapons/variants.json`. Rows: weapon
92000000 + wp*10000 + k*200000, model 9100+wp+20k, trigger 66990600+wp+20k, award 9990600+wp+20k. Damage is the class
weapon's times 1 + 0.6*(rarity-1)/11, a design choice: MHW's own attack would be over four times as high.
MHW's `sou_r` is the right-hand blade and `sou` the left one. No player-archive rebuild is needed.
