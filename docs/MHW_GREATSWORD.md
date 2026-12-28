# MHW Great Sword as a playable Nightreign weapon (started 2026-11-28)

Owner: MHW's starter Great Sword, played exactly like MHW (MHW controls, roll etc., "when you equip it you're playing
MHW"). Work in progress.

## Done
- Source files extracted (`mhw_chunk.py extract`): hunter armor pl001 (skeleton), `hm/wp/wp00` (230 GS motions in
  w00_00.lmt, `wp00_action.fsm` = MHW's GS action FSM (XFS; nodes vslash / sslash / uslash / charge / s_charge / strike /
  kick / guard / dodge_r ...), `wp00_param.w00p`, collision), `hm/common/mot/co*` (shared hunter motions), model
  `wp/swo/swo001` + `saya001` (WRONG: wp/swo is the Long Sword; the Great Sword is `wp/two/bs_two001`, see below).
- `tools/mhw/mhw_hunter.py`: hunter -> c0000 retarget (bone map by MHW function id, T-pose -> A-pose rest matching,
  world-rotation deltas, pelvis scaled by leg length, root travel + yaw -> root motion [x,0,z,yaw]). Verified
  numerically: bone directions identical to the source on real frames. `--png` previews.
- Runtime probe: lab `playeranim <id>` (DLL) - `RequestAnimation` on the player plays any id that has an `Event<id>`
  state (60492, 80000 played); plain attack ids do not. Event states live in `Event_SM` (Event LayerGenerator) of the
  player graph, one StateInfo + CMSG per id.

## Next
1. Name the GS motions (MHW reference lab recording of player actions, or LMT timelines / previews).
2. Clips: encode retargeted motions (`hk_spline_encode`, NrTool nr-anims), add as a000 ids + TAE (hit windows from
   wp00 .col / timelines) + cloned `Event<id>` states in Event_SM (new NrTool graph command).
3. GS model -> NR parts (`mhw_mod3` -> FLVER, then `parts-nr` layout) + weapon row.
4. DLL MHW mode: MHW keyboard/mouse controls, GS state machine (draw/sheathe, charge levels, TCS, tackle, roll),
   suppress Nightreign's own action input while active.

## Status 2026-11-28 night (installed; owner playing ELDEN RING, testing paused)
- **Owner rule:** the sword is never holstered on the back. Switching to it plays MHW's draw (sword hidden by TAE 710
  until the hand reaches the hilt), then the hunter stays drawn; switching away should make it vanish and the next
  weapon's own equip animation play. MHW mode is drawn-only (no sheathe / sheathed run / sprint).
- **Why the first MHW clips never played:** behavior events / states must also be registered in
  `action/eventnameid.txt` + `action/statenameid.txt` (the engine resolves "W_Event<id>" only through these tables).
  `weapon_mhw.action_names` appends them; a000 clips must live in a `c0000_a00_*` division (a00_hi).
- **Giving / equipping:** Lab Weapons tab "Give" for Buster Sword I (MHW) applies the award trigger and writes the sword
  into the right hand (`mhw_weapon::Equip`: [PlayerIns+0x5A0]+0x310+8k right slots, +0x278 active index; writing the
  active slot refreshes the model at once). Only two weapon slots are unlocked on the lab save, so plain awards land
  nowhere visible when both are full.
- **DLL MHW mode** (`src/lab/mhw_weapon.cpp`): MHW PC controls (LMB / RMB / LMB+RMB / Ctrl / Space / WASD, camera
  relative; Nightreign characters face -Z), charge levels 0.55 / 1.1 / 1.65 s with overcharge release at 2.4 s,
  charged -> strong -> true charged slash stages, tackle out of a charge (Ctrl / RMB) or after attacks (Ctrl), side
  blow after an overhead slash (RMB), rising slash, rolls (forward / left / right by input). Native reactions (hits)
  play out, then MHW mode takes the player back. Lab: `mhw equip | state | <lmb|rmb|both|ctrl|space|w|a|s|d> <sec>`.
  Agent-checked in game: draw-charge-slash chain, wide slash, rising slash, walk, roll all play.
- **Charge hold:** MHW keeps motion 125 on its last frame while Triangle is held; the build pads that clip to 3.2 s
  (`hold_pad_s`). Strong / true charge holds reuse it (their own hold motions are not lab-confirmed).
- **Sword model:** MHW draws the Buster Sword at ~0.52 of its mod3 size (reference-lab screenshot: sword about the
  hunter's height), so `mhw_weapon_model.py --scale 0.593` (x the retarget's 1.14 c0000/hunter ratio). In game the
  blade pointed UP in the drawn idle while MHW holds it hilt-high, blade down: the game's weapon frame is 180 degrees
  from the retarget's R_Weapon prediction. Installed now: `--grip 0 --scale 0.593 --flip x` (untested; if the edge /
  emblem face the wrong way, rebuild with `--flip z`). Hit dummies follow MHW's 200 cm capsule x scale.

## Next
1. In-game check (when the owner is not playing): equip draw with the hidden-until-grab sword, size / orientation vs
   `logs/mhw_zoom.png`, switching away (does the native switch work from inside an MHW Event state? if not, the DLL
   must request the native switch / neutral animation when MHW mode turns off).
2. Strong / true charge hold motions (lab recording of the full combo with correct timings), guard (Ctrl neutral),
   kick, sheathed motions are no longer needed.
3. Hit check against an enemy (AtkParam 9102100+ per attack, motion value x 2).

## Status 2026-11-29 (made; agent-tested in game)
- **Model was the wrong weapon** until now: `wp/swo` is MHW's Long Sword (katana + saya). The Great Sword is
  `wp/two/bs_two001` (MHW table `common/equip/l_sword.wp_dat`). Built with
  `mhw_weapon_model.py wp/two/bs_two001/mod/bs_two001 9100 --grip -42 --scale 0.69 --capsule 242`: grip near the
  pommel and sized against the hunter in a reference-lab quest screenshot of the drawn idle
  (`extracted/mhw/hunter/ref_drawn_idle.png`: hilt at the shoulder, blade down to the ground). No flip: the game draws
  the model's -Y as the blade direction (the earlier Astera screenshots were the SHEATHED pose).
- **Equip flow (owner rule, never on the back):** switching to the sword plays MHW's draw with the sword hidden until
  the hand grabs it (TAE 710); switching away (Shift + wheel up, caught by a low-level mouse hook because Event states
  block the game's own switch) writes the next right slot and plays Nightreign's own equip clip for that weapon
  (a000_0290xx by carry position: waist / back / shoulder / spear from the ELDEN RING weapon class).
- **Real item needed for hits:** the model follows the slot's param id, attacks follow the slot's item handle
  (superseded 2026-11-29 afternoon: the handle sits 0x80 before the param id, and Give now awards a real item and
  equips it the menu's way - see the end of this file). Nightreign's item-lot award never creates the weapon when no unlocked slot takes
  it, so `Equip` (lab Weapons tab "Give" / `mhw equip`) converts the item of an unlocked right slot (an unarmed one
  first, else the active weapon) into the Buster Sword: background scan for that item's GaItem {handle, id}, id
  rewritten. Lab: `memfind`, `memwriteabs`, `memdump2` diagnostics.
- **Damage verified** on Risk of Rain 2 targets with AI off: overhead Lv0 158, Lv1 215, wide 86, rising 59,
  side blow chain, charged -> strong charged Lv2 -> true charged Lv2 = 628 total (motion values x 2 on the NR
  greatsword R1 attack row). Tackle plays (no damage row yet; MHW's tackle is a token hit).
- Open: guard (Ctrl in neutral), kick, strong / true charge hold motions (the hold reuses motion 125), MHW hit stop /
  charge-level sparkle effects and sounds, tackle damage + hyper armor.

## 2026-11-29 afternoon: owner test fixes ("stuck in idle", wrong size, no picture)
- **Controller:** the owner plays on an Xbox pad; MHW mode read only keyboard / mouse, so nothing answered and the
  player stood in the drawn idle. It now reads the pad (MHW's Xbox layout, `arena2d::ReadPad`): Y overhead / charge,
  B wide slash, Y+B rising slash, RT tackle, A roll, left stick move, D-pad right switch weapons. Keyboard / mouse
  still work when the window has focus. The pad path is not verified with a physical pad (none on the agent session).
- **Stuck in idle after the sword left the hand any other way** (a Give replacing it, a menu change): MHW mode turned
  off while the player stood in one of its looping Event states. Leaving MHW mode now plays Nightreign's own equip clip
  for the new weapon when the current animation is one of ours (`PlayEquipOf`). Verified in game.
- **Size:** MHW draws weapons 1:1 on a ~170 cm hunter; `ref_drawn_idle.png` was the SHEATHED pose ("Draw Weapon"
  prompt), so the earlier 0.69 scale was wrong. Rebuilt with `--grip -30 --scale 1.14 --flip none --capsule 230`
  (`data/weapons/mhw_greatsword.json` model_source).
- **Never on the back, also when stowed:** a weapon in an inactive slot hangs at its WepAbsorpPosParam *Hang dummy
  polys. The sword has its own row 9100 (copy of greatsword row 25, every leftHang / rightHang = -1): verified, nothing
  is drawn on the body while another weapon is active, and switching back still draws it into the hands.
- **Real item + menu + icon:** given through the same path as the ELDEN RING weapons (`docs/WEAPON_IMPORT.md`,
  2026-11-29 afternoon): it shows in the Equipment menu, persists across a reload. Its icon is MHW's own Great Sword
  class icon (row 15 col 1 of `ui/common/tex/cmn_item00_ID.tex`, white = rarity 1), iconId 29100
  (`weapon_mhw.icon_images`, NrTool `icon-custom` / `tpf-from-dds`, `weapon_icons.py`).

## 2026-11-29 evening: button guide, MHW's combos, fluidity, sounds, effects (owner: "I want the little icons in the top right from mhw that tell you what buttons do what moves", "needs to feel more fluid like mhw", "no sounds or effects")
- **MHW's real combo graph** (it differed from the earlier hand-made one: Side Blow is Y after a charged slash, not B;
  B after a Wide Slash is a Tackle; RT + Y(hold) goes to the next charge stage). Source: MHW's own button guide data,
  `common/ui/buttonGuideWp00.bgwd` (Great Sword action id -> guide set) + `buttonGuide.bgd` (588 sets x 10 lines:
  text, button, join, second button) + `buttonGuide_eng.gmd` (texts). Button ids pinned against the known controls:
  0x0 Circle/B, 0x2 Cross/A, 0x6 Triangle/Y, 0x7 Triangle held, 0x9 R2/RT, 0x22 Triangle released; join 2 = "+".
  Decoded by `tools/weapons/mhw_gs_hud.py` -> `mod/mhw_gs/guide.json`; the DLL's combo graph follows it exactly
  (table at the top of the state section of `src/lab/mhw_weapon.cpp`).
- **Button guide HUD:** top right, MHW's own texts and MHW's own Xbox / mouse+keyboard glyphs
  (`ui/common/tex/button_win_ID.tex`, 64 px cells -> `mod/mhw_gs/pad_*.etdi`, `kbm_*.etdi`); it shows the follow-ups
  of the current action (neutral, charging per stage, after each attack), Xbox glyphs after pad input, mouse/keyboard
  glyphs after keyboard input. Hidden while a menu is open.
- **Fluidity:** (1) the MHW clips had no TAE Blend event, so every action hard-cut; every clip now blends in like the
  native attacks (`blend_s` in `data/weapons/mhw_greatsword.json`: loops 0.25 s, charged-slash releases 0.08 s, rolls
  0.1 s, others 0.15 s; donor = native a000_029020's Blend). (2) Inputs are buffered during an action and run at its
  combo point (last hit frame + 0.1 s from MHW's collision windows; MHW queues the same way; lab: Charged Slash ->
  Side Blow 0.85 s apart). (3) The hunter turns toward the stick over the first 0.18 s of an action instead of
  snapping. (4) Moving the stick cancels an action's recovery 0.35 s after its combo point. (5) The next clip starts
  0.12 s before the current one ends so the blend covers the hand-off.
- **Sounds:** `tools/weapons/mhw_gs_audio.py` -> `mod/audio/mhw_gs` (63 wav, 372 timed events over 35 roles): every
  motion's timeline sound requests (as for the monsters) resolved through the hunter's request tables
  (`sound/pl/hm_wp00_snd_ev` 5000+ weapon handling / swings, `pl_voice` 1000+ hunter shouts (male voice 1),
  `pl_att_fottstep_snd_ev` footsteps, `pl_armor_equip_snd_ev` armour, `pl_prop_cmn_snd_ev` body) and banks
  (`wp_two_cmn`, `wp_two_bs_001`, `wp00_two_epvsp`, `pl_act_vo_*`, `pl_att_cmn`, ...). Charge-level sounds: effect
  sounds 25101-25103 of `hm_wp00_epvsp` (consecutive events, one per level; the level flashes are played from code in
  MHW, not from a motion timeline). The DLL plays them on the clip's own clock.
- **Effects:** the DLL draws a short slash trail along the blade during each attack's hit windows and MHW-style charge
  flashes (glint + glow, a ring at level 3) on the blade at each charge level, with MHW's own light textures
  (`vfx/dds/cm/cm_light` 012 / 002 / 016 -> `mod/mhw_gs/fx_*.etdi`). The player has no dummy-poly lookup, so the
  blade is baked per role from the retarget (`tools/weapons/mhw_gs_blade.py` -> `mod/mhw_gs/blade.json`, R_Weapon +Y =
  blade). Not MHW's .efx particle systems themselves (no .efx -> FXR port yet).
- Open: Jumping Wide Slash (B after a tackle) plays the Wide Slash motion (MHW's own lunge motion not identified);
  guard / kick not implemented (RT in neutral does nothing); physical pad still unverified.
- **Agent-checked in game (muted, 2026-11-29 21:25):** guide shows and changes per action (neutral / charging with
  release arrow / after Charged Slash / after Wide Slash), combos follow MHW's graph (tap = Overhead Slash, Y during it
  buffered into a Side Blow, RT after a Side Blow refused, B after Wide Slash = Tackle, A rolls), slash trail and the
  Lv3 charge ring / glow on the blade (lab `mhw fxspeed 0.08` slows the effect clock for screenshots), no sound decode
  errors (sounds not heard: agent sessions are muted). Not checked: a physical pad, how it feels in the hand.

## 2026-11-29 late: 1:1 with MHW (owner: "the moveset is not perfectly accurate", "the sword does not make contact with the ground sometimes", "the player model does not fully grasp the handle in idle", flask "put it away, heal, take it back out", "I need it to be 1 to 1 with mhw so that I can start importing the other weapons")
**Sources, all from the owner's MHW (reusable for every other weapon):**
- `tools/mhw/mhw_xfs.py` (own XFS reader) decodes MHW's action graph `hm/wp/wp00/wp00_action.fsm` ->
  `extracted/mhw/hunter/wp00_action.json` / `wp00_fsm_dump.txt`: every node (action / LINK motion), every edge with
  its input condition (Japanese labels: 縦斬り etc.; △ / ○ / △+○ / △+レバー / Rキープ ...). MHW plays dedicated
  link motions between moves and enters the target part-way (Rising Slash -B-> link 121 -> Wide Slash at frame 44).
- Reference lab with a **virtual Xbox pad**: MhwRefLab now hooks XInput (`padfile` scripts on the game clock,
  `drawn` step, `hrec` / per-frame `hframe` log of action / motion / frame, `hdumplmts`); scripts
  `tools/mhw/reflab/gs_pad_tests.py` / `gs_pad_tests2.py` / `gs_pad_tests3.py`, viewer `tools/mhw/reflab/hseq.py`,
  results `extracted/mhw/hunter/gs_lab_seq*_20261129.txt` + `lab_gs_session_20261129.jsonl`. Follow-ups are spammed
  from the start of the source action, so the logged start = MHW's combo point. Findings: charge levels (Lv1 0.55,
  Lv2 1.6, Lv3 2.35 s from the wind-up; Lv3 pose at 2.035; auto release at 3.0 s as Lv2 - same for Strong / True);
  a released wind-up = Overhead Slash 128 entered at frame 11; B must be held a few frames to tackle out of a charge;
  rolls are one motion toward the stick, early Y = Tackle (from frame 10), late Y = wind-up; the "triangle + lever"
  edges (Strong / True charge straight after a charged slash) never fired with the virtual pad (guide + FSM list them;
  implemented as listed).
- Charge holds are MHW animation-tree blends (`wp00_tree.at`: node 0x1000+n = 3 motions); the neutral child is used
  (144 / 145 / 245, overcharge 280 / 283 / 286), picked as the one continuing the entry link's pose.
- Hit windows (timeline 0x38FF82EA) and free-to-move frames (0x6FCCD10E) read from each motion's timeline.
`tools/weapons/mhw_gs_moveset.py` compiles all of it into `data/weapons/mhw_greatsword.json` "motions" (73, 11 entered
part-way with their own anim ids 7020xx), "attacks", "moves" (58-node graph); the DLL (`src/lab/mhw_weapon.cpp`,
Mode Node / Windup / Charge / Dodge / Guard / Heal) runs that graph, buffering inputs to the combo points.

**Grip and ground contact (retarget, `tools/mhw/mhw_hunter.py`, RETARGET_VERSION 3):** (1) MHW hangs the sword on the
hunter's weapon bone (function 47, ~10 cm off the palm, its own angle); c0000's R_Weapon kept its static rest offset.
R_Weapon now follows MHW's weapon bone through Nightreign's mount (body dummy 20 / 24 = R_Weapon turned 180 deg about
Z, model Y up / Z forward) and the model's axes; the model keeps MHW's own origin (`--grip 0 --capsule 194`).
(2) c0000's Spine is a sibling of Pelvis (both under RootPos): the upper body never crouched with the pelvis - it now
follows the pelvis. (3) Two-bone arm IK puts both hands where MHW's are (x body ratio 1.14). Result: the planted tip
of the Overhead Slash 0.12 m (MHW 0.12 m x 1.14), worst tip error 0.15-0.18 m over whole swings (was 0.6 m).

**Flask:** X (pad) in MHW mode = MHW's sheathe (sword hidden from half-way: never on the back), the right slot shows
unarmed, the game's own item use is pressed (X through the XInput hook: it heals and spends a charge itself), then
MHW's draw. Keyboard item key not wired (Nightreign's default not confirmed).

## 2026-11-30: owner test fixes (True Charged Slash, mute, lock-on, MHW damage + HP, death mist)
Owner: "the true charged slash does [not] go off, I only see the wind up and then back to idle"; "the game is muted";
"make sure its damage is scaled to how its damage is in mhw"; "radobaan same health as magma wyrm makar and scale the
rest accordingly to how they are relative in mhw"; "the dust that shows up when enemies die ... persists forever";
"when you lock on you can only move backwards and forwards ... just your camera [should lock], not the player".
- **True Charged Slash:** the release (tcs_lv1..3, motion 146 / 189 / 190) played, but MHW's free-to-move flag
  (timeline 0x6FCCD10E) fires at frame 70, BETWEEN its two hits (37-43 and 101-113): any stick input cancelled the
  big slash at 1.17 s (log: tcs_lv2 -> walk_start 1.17 s later, every time). `mhw_gs_moveset.timeline` now never puts
  free_s before the last hit window (TCS 1.883 s; no other move was affected).
- **Mute:** Windows had stored a per-app mute for nightreign.exe on the owner's USB headset (registry
  `PolicyConfig\PropertyStore`, property 5); `game_window.ps1 unmute` only reached sessions on the current default
  device. Cleared; unmute now walks every render device and clears stored nightreign mutes even with no game running.
- **Lock-on = camera only:** Nightreign's lock-on turned the body to face the target every frame. Every MHW clip now
  carries TAE Jump Table 7 "Disable Turning" (1,068 native uses) over its whole length (`weapon_mhw.tae`); the DLL
  already steers the hunter toward the stick (TurnToward / SetYaw), so locked on the hunter moves freely while the
  camera stays on the target.
- **MHW damage:** the DLL deals MHW's own numbers (`DamageTick`): true raw (80, MHW's `l_sword.wp_dat` row 7 = 384
  shown) x motion value / 100 x sharpness (top colour with >= 30 points of bar without Handicraft: green 1.05) x
  hitzone 50 / 100 x the factor the MHW monsters' HP got (1.832, below). The native hit stays (TAE attack window,
  AtkParam: hit reaction, poise, blood) with a token `atkPhysCorrection` 10; when a target's HP drops inside one of
  our windows its HP is set to what MHW's hit leaves (once per target per window). True Charged Slash now has two
  motion values (34 first swing, then 85 / 110 / 135). Stats: `tools/weapons/mhw_weapon_stats.py` ->
  `data/weapons/mhw_weapon_stats.json` (all 14 tier-1 weapons).
- **MHW monster HP** (`tools/mhw/mhw_quest_hp.py`, `tools/mhw/mhw_hp_scaling.py`): owner chose each monster's real
  quest HP (first quest, solo, poedb quest pages) over base HP. Radobaan (3,540) = Magma Wyrm NpcParam 49100120
  (6,485.6 effective) -> x1.8321: Great Jagras 2,580, Jyuratodus 4,514, Tobi-Kadachi 4,675, Paolumu 6,378, Anjanath
  6,464, Radobaan 6,486, Rathalos / Diablos 8,992, Dodogama 10,443, Nergigante 13,026, Teostra 15,914, Deviljho 16,284,
  Bazelgeuse 16,839, Vaal Hazak 17,394, Xeno'jiiva 27,756, Rajang 34,627, Barioth 35,176, Behemoth 64,123, Fatalis
  120,918 (`data/scaling.json` characters). ai.json `hp_base` = the quest HP (so flinch / break / anger values stay
  MHW's absolute damage) and new `part_hp_mult` = the quest's PartHP multiplier (DLL boss_ai part thresholds).
- **Death mist that never ends:** `NrDeathMist` ended the Spawn One Shot FFX 203 event 5.1 s after its start, past the
  end of short death clips; the TAE timeline stops at the clip's end, so the event's end never came and the mist never
  stopped. The mist now ends at the fade's end inside the clip (vanilla ends it at the clip end); rerunning
  `tools/death_mist.py` moved 531 existing mist ends.
- **MHW's own motion values** (later the same day): `hm/wp/wp00/collision/wp00.col` has an `ATK\0` block (218-byte
  entries, float MV at +12) indexed by each collision group's attack index (`tools/mhw/mhw_hunter_col.py`).
  `mhw_gs_moveset` now writes those per hit window (community table only as fallback): Overhead 48, Wide 26, Rising
  38 (was 18), Side Blow 16, Charged Lv1-3 48 / 77 / 110, Strong Charged 82 / 111 / 131, Strong Wide 59 / 66 / 78,
  Jumping Wide 75, True Charged Slash first hit 15 / 20 / 22 + finisher 120 / 175 / 211.
- **Agent-checked in game (muted, 2026-11-30 ~15:00):** Radobaan spawns with 6,485 HP; Overhead Slash 37 per hit
  (native token hit 16 replaced), Strong Lv3 101, True Charged Slash Lv3 17 + 162 and it plays to the end with the
  stick held (walk only after 1.885 s); locked on (new lab `pad 0080` = R3) holding left walks the hunter sideways at
  90 deg to the boss while the camera circles it; the death mist is gone by 17 s after death. New lab commands:
  `pad <hex> [ms]` (the game's own pad input), `mhw state` now logs player position / yaw and the boss direction.
