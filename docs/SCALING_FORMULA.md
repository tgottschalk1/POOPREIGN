# Import HP / poise scaling formula (2026-12-08)

Owner request: "develop a scaling formula using the similar existing enemy strategy in combination with where the
enemy appears in the progression of the source game." Replaces the single visual-match HP of 2026-11-10, which made
HP jump around (Bell Gargoyles / Engorged Zombie / Skeleton Beast "no health", Ringed Knights weak, Gwyn too low).

Code: `tools/scaling/formula.py` (called by `tools/scaling/build.py` inside the combined regulation build).
Policy: `data/scaling.json` -> `hp_formula`. Per-import results: `docs/Nightreign_Vanilla_Scaling.csv` and
`data/scaling_runtime.json` (`matchups.<id>.formula`). Tests: `tools/scaling/test_formula.py`.

## Formula

```
tier        = role tier: enemy | elite | miniboss | major | legendary
M           = median native Nightreign HP of that tier (base expedition HP, before day/depth/party)
match       = effective HP of the visually/moveset-similar native enemy (data/scaling_matches.txt)
clamped     = clamp(match, 0.75 M, 4.0 M)
anchor      = exp(0.7 ln(clamped) + 0.3 ln(M))        # the similar enemy leads, the tier pulls outliers in
p           = source progression 0..1 = (progression_rating - 1) / 9   (first area 0, final area / late DLC 1)
fight HP    = anchor * (0.8 + 0.5 p)                   # early-game x0.8 ... endgame x1.3
```

- Tier: explicit `tier_overrides`, else the resolved owner encounter role (Nightlord -> legendary, Night 1/2 ->
  major, field/POI boss or source boss/miniboss -> miniboss), heavy native match -> elite, else enemy. Source bosses at
  p >= 0.95 are legendary.
- Native tier bands come from the extracted Nightreign regulation (one sample per model, nearest-to-median row);
  legendary = the native Nightlord pools.
- Owner anchors bypass the blend: Ringed Knights = Crucible Knight (c2500).
- Multi-body fights get ONE fight budget split as the source splits it (`data/scaling_fights.json` compositions,
  carried pools counted once). Clones, adds and riders (`follow_parent`) keep their old HP x their parent fight's
  new/old ratio, so Crystal Sage illusions stay one-hit and Lothric stays weaker than Lorian.
- Exceptions kept as before: MHW (quest HP x1.832, owner choice), HD2, Hollow Knight, TUNG (1 HP), Granny (46,134),
  Minecraft impact hosts, Mist Noble (source one-hit identity).
- Entries with no researched progression are withheld (old HP kept) rather than guessed: the dormant ds1.cXXXX
  discoveries.

## Poise

Two parts:
1. The NpcParam poise fields (superArmor*, toughness*) come from a native donor of the same tier nearest the anchor.
2. The table controllers (DS1/DS2/DS3/Sekiro, `src/lab/boss_ai.cpp`) stagger on accumulated HP damage within a
   reset window. Thresholds were fixed numbers (DS1: 320 for Capra / Black Knight) that did not grow with HP, so higher
   HP made bosses relatively easier to stun. Now `threshold = max(source threshold, hp_fraction x max HP)` with
   `hp_fraction` defaulting by kind (boss 0.20, miniboss 0.15, others 0); Black Knight sets 0.25 in its ai.json.

## Review notes (Claude, first run by Codex)

The first run (clamp 0.6-1.6, plain geometric mean) halved big-bodied enemies the owner had called good (Crystal
Golem, Ravager, Troll, Bonewheel) and raised clones/adds to full boss HP (Crystal Sage illusion x9, Lothric x12,
Abyss Watcher adds above the boss). Fixed with the 0.75-4.0 clamp, the 0.7 match weight and `follow_parent`.
Remaining large moves are intentional: Kalameet 3.7k -> 13.7k and Gwyn 5.7k -> 13.7k (legendary), Ravenous Crystal
Lizard 154 -> 2.9k (DS3 miniboss), Skeleton Beast 554 -> 968, Engorged Zombie 376 -> 747, Ringed Knights 973 -> 2.2k.
O&S as a duo: Ornstein 1.5k + Smough 2.4k (one major-boss budget, DS1 ratio).

Installed 2026-12-08: receipt `extracted/poopreign/native_package/balance-20261208-155055/`, 857 encounter choices
preserved, launch preflight passes.
