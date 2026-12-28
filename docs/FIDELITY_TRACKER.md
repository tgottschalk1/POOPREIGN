# Fidelity tracker — ELDEN RING / DLC bosses and Risk of Rain 2 characters

Started 2026-10-22 (Claude, continuing Codex). Evidence levels: **S** = static source comparison (bytes/structure,
Codex's `audit_assets.py`), **G** = observed in game by an agent (session noted), **O** = owner test (pending unless
stated). Nothing here is "complete" until the owner has played it. Details: `docs/CLAUDE_HANDOFF_20261022.md`.

## ELDEN RING / Shadow of the Erdtree (31 registry actors, 21 encounters)

Common to every ER actor: original model, rig, skeleton, cloth and animations (S, all 35 models); original engine AI
(source Lua battle/logic goals, HKS, TAE — no DLL controller); original source music per phase (EMEVD → Wwise);
original sound cues by TAE; dedicated original effect banks (ER-layout FXR renders in NR — G, Malenia 20002).
Encounter integration: `native_ai`, status `IMPLEMENTED_PENDING_USER_TEST`, phase actors `encounter_role: phase`;
installed native package seed 201030 (Night 1 Wither / Night 2 Mithrix unchanged) now places ER bosses in field /
POI slots (1,421 of 8,973 slot alternatives). Open-field-only flag for source capsules ≥ 3 m.

| Actor | Phases / source events | AI + attacks | VFX | Audio | In-game (agent) | Remaining issues |
|---|---|---|---|---|---|---|
| Malenia → Goddess of Rot | hand-off 15002811 (private clone 1121200057 with 18000/18001/18002/18016), 20002 | native; attacks G (Codex) | Scarlet Aeonia bloom + Scarlet Rot G | phase music G | hand-off + bloom G (34272) | Phase-2 phantom clones (15000801–805) not spawned; Waterfowl/clone events |
| Beast Clergyman → Maliketh | hand-off 13002811 at 0.55, shared pool, 20015 | native; attacks + player damage G | dedicated bank | phase music G | hand-off G (36292): 4820/10620 carried | arena-edge event 13002819/27 not reproduced |
| Starscourge Radahn | start effect 13918 | native | dedicated bank | music + phase predicate | natively active in expedition G | meteor relocation phase (13906 → leap/meteor) not reproduced; player effect 13925 omitted |
| Morgott | intro 20000 | native; attacks G (Codex) | Codex private effect 16208 fix | music | — | grab kills test player (lab HP refill) |
| Godfrey → Hoarah Loux | intro 20020; hand-off 11052811 (death), 20020 | native; attacks G | dedicated bank | phase music G | hand-off G (36292) | — |
| Radagon → Elden Beast | intro 20010; hand-off 19002811/12 (death + 7 s), 20000 | native | dedicated bank; golden effects visible G | phase music G | hand-off G (36292) | Elden Beast arena relocation, Elden Stars arena events |
| Rennala (combat phase) | intro 20005 | native | dedicated bank | combat-phase music | — | **textures fixed** (c8701 had none; copied from c2030) — re-check in game; library phase c2030 + students/summons not implemented |
| God-Devouring Serpent → Rykard | intro 20002; hand-off 16002811 at 0.01, 20002 | native | dedicated bank | phase music G | hand-off G (36292); 11902 at 50 % G | Tear meteors (ShootProjectile from map object) missing; lava VFX map objects |
| Fire Giant → second actor | hand-off 1052522811 (death), 20000; 12780 on phase 2 | native | dedicated bank | phase music | hand-off fired G, but **both actors fall through the Sparring Grounds** (29 m × 10 m capsule) | open-field test; limb/part events (12730–12745) |
| Dragonlord Placidusax | intro 20000 | native | shared lightning conflicts | music + predicate | — | open-field test |
| Lichdragon Fortissax | — | native | dedicated bank | music + predicate | natively active + adopted in expedition G | — |
| Promised Consort Radahn → phase 2 | intro 20010; hand-off 20012811 at 0.65, 20011 | native | dedicated bank | phase music G | lab hand-off G (36292); **native expedition hand-off G (40676)** | Miquella clone helpers (20010810–813) not spawned; native 20011 playback unconfirmed |
| Messmer → phase 2 | intro 20025; hand-off 21012811 at 0.5 (+20010612, masks), 20003 | native | dedicated bank | phase music G | hand-off G (36292) | serpent helpers (c5140/c5141) not spawned; phase-1 actor zeroed once on spawn (lab guard restored) |
| Rellana | (AI-driven phase, observed by Codex) | native | dedicated bank | phase transition G (Codex) | Codex G | — |
| Bayle | intro roar 20000 + 7 s | native | shared fire/lightning conflicts | music + predicate | intro G (session 2) | open-field test |
| Midra (boss form) | — | native | dedicated bank | music state 2 predicate | — | weak form not used; player grab receiver 70690 missing |
| Metyr | — | native | dedicated bank | music + predicate | — | open-field test |
| Romina | — | native | dedicated bank | music + predicate | — | remote detonation adaptation (Codex) |
| Putrescent Knight | wake 1.5 s / 20010 / 2.6 s / +20010097 | native | dedicated bank | music + predicate | wake sequence G (session 2) | helper 22000801 not spawned; leaves small arenas |
| Scadutree Avatar (3 bodies) | intro 20010; hand-offs 2050482811/12 (death + 5 s), +20011443 | native | dedicated bank | music states 0/1/2 G | chain G (36292) | 4403 cross-body effect event |
| Commander Gaius | start effect 5000 | native | dedicated bank | Fortress music (source) | 5000 applied G | — |

## Risk of Rain 2 (22 characters, False Son shelved)

**Closed 2026-10-22: final build of all 22 installed; pending only the owner's play test.** Details:
`ROR2_BATCH_PROGRESS.md` ("Effect accuracy pass"). Common to all: Codex's 10-21 timing/behaviour repairs (state budgets,
Voidling missile waves, independent eye attacks, Imp layered clock), re-extracted effects (post-Steam-update loader
fixes), meshes drawn from their real geometry, built-in Unity meshes, 512 px textures, noise -> random turns, particle
trails -> streaks. Combined regulation rebuilt (only the RoR2 rows changed), POOPREIGN seed 201030 regenerated
(Night 1 Wither / Night 2 Mithrix, 242 maps / 8,973 alternatives), validators and tests pass.

In game (agent, 2026-10-22): Lemurian ChargeFireball flame renders large and bright on the mouth like the RefLab
reference; fireball and bite hit the player (20 / 39). The bite crescent flash (0.6 s, 0.15 s long) was not caught on
a screenshot; its TAE event (96 -> 870000000 at 0.6 s) and the new crescent texture 98320 are verified in the installed
binder. Not compared in game: every other character (owner test).

Columns: effects used by the character's skills / death / projectiles; parts converted as approximations; mesh parts
still baked as round shell / rock chunk (real spheres, built-in Sphere meshes, Dunestrider's 3D shatter cells);
remaining gaps. Cloud Remap ramps (521 parts) keep the erosion approximation everywhere.

| Character | Effects | Approximated | Shell / chunk | Remaining gaps |
|---|---|---|---|---|
| Beetle (`beetle`) | 1 | noise 3, trails 1 | 2 / 0 | 1 distortion skipped |
| BeetleGuard (`beetleguard`) | 4 | noise 7, trails 1 | 2 / 5 | 1 distortion skipped |
| BeetleQueen (`beetlequeen`) | 7 | noise 8, trails 1 | 2 / 0 | 4 distortion skipped |
| Mithrix (`brother`) | 8 | noise 2 | 1 / 2 | 3 distortion skipped |
| MithrixPhase4 (`brotherhurt`) | 6 | trails 1 | 0 / 2 | - |
| ClayDunestrider (`clayboss`) | 9 | noise 3, trails 2 | 12 / 0 | 1 texture > 512 px |
| ClayTemplar (`claybruiser`) | 6 | noise 3, trails 2 | 2 / 0 | 2 distortion skipped, 1 texture > 512 px |
| StoneGolem (`golem`) | 6 | noise 1, trails 1 | 0 / 1 | 1 distortion skipped |
| Grandparent (`grandparent`) | 7 | noise 3, trails 3 | 10 / 1 | 1 distortion skipped |
| GreaterWisp (`greaterwisp`) | 4 | noise 2, trails 1 | 2 / 0 | 1 distortion skipped |
| Imp (`imp`) | 3 | noise 2 | 0 / 0 | 2 distortion skipped |
| ImpOverlord (`impboss`) | 6 | noise 7, trails 1 | 2 / 0 | 4 distortion skipped |
| Jellyfish (`jellyfish`) | 3 | - | 2 / 0 | - |
| Lemurian (`lemurian`) | 6 | noise 3, trails 1 | 2 / 0 | 1 distortion skipped |
| ElderLemurian (`lemurianbruiser`) | 6 | noise 3, trails 2 | 2 / 0 | 2 distortion skipped |
| MagmaWorm (`magmaworm`) | 5 | - | 2 / 2 | 1 distortion skipped |
| Parent (`parent`) | 2 | - | 1 / 1 | 1 distortion skipped |
| StoneTitan (`titan`) | 12 | noise 11, trails 4 | 1 / 4 | 2 distortion skipped, 1 texture > 512 px |
| WanderingVagrant (`vagrant`) | 10 | noise 3, trails 3 | 11 / 0 | 2 distortion skipped |
| VoidJailer (`voidjailer`) | 7 | trails 1 | 3 / 0 | 1 distortion skipped |
| Voidling (`voidraidcrab`) | 19 | noise 7, trails 1 | 13 / 0 | 5 distortion skipped |
| LesserWisp (`wisp`) | 6 | - | 0 / 0 | - |
