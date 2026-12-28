# Enemy and boss spawn coverage — 2026-11-30

Audited all 1,124 merged registry identities, including 470 imports and 654
existing/native identities. Hollow Knight and Silksong 2D fights are excluded
at the owner's request; they are not included in this audit or the spawning work.
The separate review workbook is [Nightreign_Spawn_Coverage.xlsx](Nightreign_Spawn_Coverage.xlsx).
Existing authoring workbooks and the owner's decisions/notes were not rewritten.

## Fixed and installed

- Imps, Jellyfish and Charred Loyce Knights were excluded as boss companions,
  despite being independently classified ordinary species in approved groups.
  They now have independent ordinary-enemy entries. Their original boss fights
  retain their complete companions; later phases and support-only actors still
  cannot enter an independent lottery.
- Crystal Sage was rejected because its clone's runtime summon dependency points
  back to itself. Runtime summons can now recur while declared phase/companion
  cycles remain errors. The Twisted Woodland POI theme can now be selected.
- God-Devouring Serpent's field role referred to the public encounter alias,
  while the pool retained the canonical source actor. Accepted alias roles now
  transfer to the canonical actor without adding another vote.
- Registry eligibility export now includes phase-entry summons, accounting for
  Pontiff's Phantom and both Abyss Watcher adds in package dependency checks.

Installed with the daytime migration wrapper, retaining seed 201030 and all
478 deferred encounter records / 36 deferred map-event pairs. Receipt:
`extracted/poopreign/native_package/daytime-201030-20261130-153740/`.
857 total installed encounters, 70 map plans, zero unexplained supported gaps.
Crystal Sage, Imps and Jellyfish have actual encounters in this seed; Charred
Loyce Knights and the Serpent are eligible choices, not guaranteed seed picks.
No gameplay was launched or tested in this pass.

## Placement decisions and blocked routes

| Content | Finding |
| --- | --- |
| Sif | Owner assigned Field boss on 2026-11-30. Persistent role override and review workbook updated; PARTIAL source hold and experimental test placement remain. No forest/POI association. |
| Void Jailer | Owner approved the existing two-Jailer approach exclusively before Voidling. Saved in pre-night reservations, encounter/approach data and the placement workbook. This night design remains deferred, not installed. |
| Sulyvahn's Beast | Owner approved Frozen Court castle. Eligible in heavy slots only, quarter selection weight relative to each other heavy species, maximum one per layout. Installed in the daytime candidate system. |
| Grandparent and Parent | Petrichor elders is restricted to Major ruins, but Grandparent's open-arena rule excludes all supported ruins. No theme option can be emitted. Parent has no other active group. Requires a placement/arena decision; clearance was not bypassed. |
| Long-arm Centipede Giraffe | Reserved for pre-night waves; those new approaches remain uninstalled. |
| Ravenous Crystal Lizard | Reserved for pre-night waves; those new approaches remain uninstalled. |
| Pilgrim of the Angel + Angel | Reserved as a source pair for suitable open-air approaches; those approaches remain uninstalled. |
| All 35 active Automatons | Intentionally invasion-only. No enabled authored invasion uses them yet. The disabled example is not a spawn route. |
| Capra Demon | Correct two source dogs still missing from the intended POI recipe. Its standalone test placement does not complete that recipe. |
| Granny | Existing fight/test routes remain, but the separately calibrated weaker POI variant is not authored. |

The installed assignment package from this pass is
`extracted/poopreign/native_package/daytime-201030-20261130-155233/`.
Seed 201030, all 478 deferred records and 36 deferred map/event pairs remain
preserved; all 857 installed encounter records pass launch preflight. The
current seed selected another castle theme, so eligible rare Beasts are not a
guaranteed placement in this particular seed. Backup of changed authoring data
and workbooks: `backups/owner_spawn_assignments_20261130_155154/`.

General pools additionally reject all four pre-boss reservations, including
Void Jailer. This guard affects future compilation; explicit authored
approaches can still use their definitions. Candidate
`daytime-201030-20261130-160458` verifies the restriction. The shared installed
package subsequently became `balance-20261130-160207`; its spawn compositions
match the restricted candidate, with zero ordinary Void Jailers. No extra live
replacement is needed to remove ordinary Jailers. Another Nightreign session
is running, so the redundant candidate remains staged rather than replacing
that session's files. The source guard applies to subsequent rebuilds.

The ruins restriction is a broad compiler rule, not a missing ruins importer:
`compatible()` and `single_script_safe()` permit Grandparent only in area 60
(open world), while the owner's Major-ruins pieces are area 34. No geometry
clearance was measured by that rule. A suitable outdoor ruin may be feasible;
it needs site-specific clearance support instead of assuming every ruin is
unsafe. The existing ruins assignment was retained pending that work.

There are **32 imported root bosses with authored/deferred designs and no
compiled automatic route** in the installed package, including the new DS1
night bosses. Their placement is already chosen; encounter activation is the
remaining work. Their identities and design names are filterable under
`Design only` in the workbook. Source phases, summons and aliases are listed
separately rather than treated as missing independent encounters.

Seventeen PARTIAL imports have dedicated experimental test locations only;
these are explicitly marked `Test placement only`. Unbuilt/held imports remain
held. The 2D fights remain outside this work.

## Workbook and refresh

- **Placement decisions:** the specific ambiguous/blocked assignments above.
- **Flagged imports:** reservations, deferred designs, test-only actors and
  route conflicts requiring follow-up.
- **All imports / Native roster:** one row per identity, with
  groupings, reviewed roles, actual installed maps, eligible routes, parent
  encounters, planning references and exclusions.
- **Group viability:** whether a group has any compatible site option and
  whether this seed selected it. Castle-only Frozen Court uses its actual
  castle theme and leader recipe.

Refresh after installing a package:

```powershell
tools/.venv/Scripts/python.exe tools/poopreign/audit_spawn_coverage.py
```

Machine-readable receipt: `extracted/poopreign/spawn_coverage_audit.json`.
Optional `--plan <path>` audits a staged candidate against installed encounter
membership. A seed can omit an eligible actor; that does not make it an orphan.
Lab availability, draft/disabled invasions, historical revision archives and
uninstalled design references do not count as automatic expedition routes.

## Verification

59 focused Python checks pass (universal pools, eligibility, world spawning and
coverage reporting), all 10 CTests pass, and installed package launch preflight
passes. The daytime migration audit verifies preserved deferred fights/maps and
zero unexplained supported gaps.

Broader workbook checks still have four existing authoring-fixture failures:
three in `PublishedChoiceTests` expect 58 designs / mandatory legacy `source`
metadata, but the owner's current data has 59 designs including Kai Cenat Gaming
Marathon; one POI leader test expects 21 groups while current DS1 additions make
23. These are separate from the focused regression checks and were not changed
to conceal existing authoring differences. Gameplay validation remains pending.
