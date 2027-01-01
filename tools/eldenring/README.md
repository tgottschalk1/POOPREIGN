# Original Elden Ring encounter import

This folder imports the owner's original Elden Ring / DLC resources into an
isolated Nightreign package. **26 original actor entries are enabled for manual
Boss Lab spawning as of 2026-10-21**, covering the 21 requested roots plus five
separate phase actors. Status is `IMPORTING`, role `lab-only`; the owner's Beast
Clergyman retries exposed archive alignment and internal Havok resource-name
defects. Subsequent offline probes show original combat and original music;
automatic source phases/helpers and complete encounters remain unfinished. See
[the progress file](../../ELDEN_RING_IMPORT_PROGRESS.md).

Source resources, decoded data, append specifications and conversion manifests
stay in ignored `extracted/eldenring/`. Converted assets are installed only to
ignored `mod/` paths owned by this import. Do not commit or distribute game assets.

## Current activation workflow

The owner now permits necessary gameplay testing. Earlier no-test statements in
the historical preparation workflow below describe those tools' behavior and the
original activation, not current user restrictions. Never build/install while
Nightreign runs. The source-preserving repair workflow is:

- `repair_ai.py --install`: original Lua metadata, private constants and goals.
- `repair_resource_names.py --install`: original HKX semantic labels and paths.
- `repair_action_scripts.py --install`: private original common HKS dependencies.
- `shared_assets.py --materials-only`, then `repair_materials.py --install`: two
  private exact source materials, with original path casing retained.
- `repair_combat.py --install`: private conflicting attacks/projectile closure.
- `repair_map_effects.py --install`: permanent original MSB placement effects.
- `music.py --install`: original event/state/playlist routing, including phases.
- `audio.py`, then `repair_audio.py --install`: original layered TAE sound cues.
- `audit_assets.py`, `audit_roster.py`: static comparisons and observed evidence.
- `inspect_ai.py`, `audit_events.py`: all original AI references and event ABI gaps.
- `runtime_probe.py`: short checks in an already-open agent-owned offline lab.

Current source spec contains 4,371 ER rows. The exact cached native encounter
package is preserved around regulation amendments; do not replace regulation
with an ER-only build. Current status and hashes live in the progress checkpoint.
The entries remain lab-only until source event ownership is complete.
The full continuation and test procedure are in
[ELDEN_RING_NEXT_STEPS.md](../../docs/ELDEN_RING_NEXT_STEPS.md). Source music has
26 actor bindings, 43 decoded playlists and twelve effect-gated phase bindings;
one actual Rellana transition is observed. Complete encounter fidelity is open.

Resource identities: `havok.relocate_resource_strings()` updates indexed char
strings inside the Havok DATA, including project/character/behavior, rig, HKS and
original skeleton names. Renaming binder entry paths alone leaves missing source
references. External-compendium clips use their original compendium type tables.
`repair_resource_names.py --install` repairs already-installed ER-owned archives
and staging with hash guards, backups and receipts. It preserves graph topology,
numeric fields, timings, TYPE/INDX tables and offsets; no game/tests are run.

Archive layout: use `binder_layout.aligned_bytes()` for all edited BND4 files.
The local Soulstruct writer adds ten padding bytes; Nightreign requires entry
starts aligned to 16 bytes and deliberately stops otherwise. To repair the
existing installation, `repair_binder_layout.py --install` corrects ER-owned
staged/installed archives with hash guards, backups and ownership receipt updates.
It leaves embedded resources, registry and regulation intact. See
`integration/binder_alignment_repair.json` for the repair receipt. No games,
builds or tests are dispatched. Never install with Nightreign open.

`install_bosslab.py --install` installs the prepared shared material/effect banks
and enables the original actors using `content/eldenring/lab_actors.json`. It
preserves matching already-installed rows and refuses collisions. If rows must
be appended, it uses the established combined builder around the exact cached
native CRUDREIGN package, preserving the selected encounters without invoking
the controller test executable or selector simulations. Never install with
Nightreign open. It does not launch/control a game or run test suites.

The current installation already has all 4,328 ER rows. Its regulation was not
changed by activation. `integration/bosslab_install.json` records the installed
files and backups. Existing activation receipts require deliberate reconciliation
before another run. The old `install_partial.py` below belongs to initial staging
and must not be used to overwrite enabled definitions.

Automatic source phases, original EMEVD, helper/cutscene/arena bindings and shared
combat/effect conflicts remain unfinished. The entries provide manual actor
access; the owner has requested no testing while using the computer.

## Source preparation

From the workspace root, using the existing Python environment and prebuilt
NrTool asset reader:

```
tools/.venv/Scripts/python.exe tools/eldenring/extract_roster.py
tools/.venv/Scripts/python.exe tools/eldenring/inspect_assets.py
tools/.venv/Scripts/python.exe tools/eldenring/extract_roster.py
tools/.venv/Scripts/python.exe tools/eldenring/stage_audio.py
```

The second extraction incorporates explicitly indexed TAE SpEffect references
and shared-resource models discovered by source NPC data. These commands read
assets; they do not launch games, run simulations, compile tools, run tests,
write `mod/`, or update the shared registry or regulation.

`extract_roster.py --game-dir PATH` and `stage_audio.py --game-dir PATH` accept a
different source installation. `inspect_assets.py` requires the existing
`tools/NrTool/bin/out/NrTool.exe`; it will not build a replacement.

## Conversion and partial registration

These operations read/convert game data; they never compile tools or launch the
game. The installer checks that Nightreign is closed, rejects unowned resource
replacement and guards the shared catalog against unrelated/concurrent edits.

```
tools/.venv/Scripts/python.exe tools/eldenring/prepare_params.py
tools/.venv/Scripts/python.exe tools/eldenring/convert_assets.py
tools/.venv/Scripts/python.exe tools/eldenring/package_native.py
tools/.venv/Scripts/python.exe tools/eldenring/player_receivers.py
tools/.venv/Scripts/python.exe tools/eldenring/shared_assets.py
tools/.venv/Scripts/python.exe tools/eldenring/audio.py
tools/.venv/Scripts/python.exe tools/eldenring/export_regulation.py
tools/.venv/Scripts/python.exe tools/eldenring/install_partial.py
tools/.venv/Scripts/python.exe tools/eldenring/write_report.py
```

Keep that order: character conversion creates the original binders; shared asset
preparation then relocates parsed FLVER material paths. Re-running character
conversion after this step requires preparing shared assets again. The character
conversion manifest describes that initial stage, while the install manifest
records the final installed file hashes.

`write_report.py` generates only the historical disabled-import report. It
refuses to overwrite the hand-maintained progress file after Boss Lab activation;
preserve the dated owner crash investigations and repair receipts there.

- `param_codec.py`: ER/NR versioned PARAMDEF layouts, packed fields, native row
  projection and append-only row representation. No compilation/tool dispatch.
- `havok.py`: CMSG type metadata conversion and fixed-width indexed resource-name
  relocation; numeric graph DATA and original INDX retained.
- `lua50.py`: fixed-width goal-name/data-constant relocation in original compiled
  Lua. No decompiler/compiler round trip; instruction bytes are retained.
- `package_native.py`: isolated NPC/think/behavior/AI-goal IDs, original grabs
  and dedicated original effects, partial boss definitions.
- `player_receivers.py`: original shared c0000 receiver TAE, clip and compendium
  inventory/staging. Native/source records differ, and Midra receiver 70690 is
  absent from NR. No shared player resources are replaced.
- `shared_assets.py`: source material paths relocated in complete FLVER strings;
  original base/DLC01/DLC02 material banks supply exact definitions. Only missing
  original materials and common FXR/texture entries are appended to
  staged shared banks. Conflicts remain explicit. Existing shared banks are not
  installed by the partial installer.
- `audio.py`: original `sd` bank/media extraction and offline wwiser/vgmstream
  decoding. No audio playback. Stateful/dynamic-offset TAE cues and Wwise
  game-sync alternatives are omitted rather than assigned arbitrary variants.
- `export_regulation.py`: serializes 4,328 native rows to the standard ignored
  `extracted/sekiro/roster_specs/cEldenRing.json`. It does **not** run the combined
  builder, its checks, or a regulation installation.
- `install_partial.py`: installs isolated models/animations/HKS/AI,
  dedicated effects and available source audio, plus 21 **disabled** definitions
  and catalog references. Explicit resource-family audio reuse covers Fortissax.
  It does not install common material/effect banks or regulation.bin, enable
  spawning, or implement EMEVD phases.

The existing combined builder already picks up `c*.json` specifications. Its
normal later workflow remains `tools/convert/build_sekiro_regulation.py --install`;
**this was not run**, under the owner's no-build/no-test instruction. Do not use
a standalone ER/vanilla regulation replacement or rebase the frozen combined
base. Concurrent CRUDREIGN uses fingerprints maintained by that combined workflow.

`shared_assets.py` extracts missing original ER common-effect banks into
`source/files/sfx/`, including DLC02. Original DLC02 entries are staged into NR's
loaded DLC01 common bank, preserving all existing entries. No conflicting native
effect is replaced. The current local extraction already has these banks.

## Output and known gaps

- `source/files/`: original character, animation, Havok behavior, HKS, Lua AI,
  effect, material, cutscene, sound metadata, map and event resources.
- `source/encounters/<key>/manifest.json`: source placements, exact NPC/think
  rows, original AI goal IDs, file hashes, native path collisions and blockers.
- `source/encounters/<key>/events.json` and `events/*.numeric.txt`: original
  event instructions and parameter substitutions. No instruction is executed.
- `source/encounters/<key>/params.json`: original source fields from selected
  NPC families, attack behaviors and conservative PARAMMETA dependency closure.
- `source/encounters/<key>/unresolved_param_references.json`: source references
  that cannot be followed, including unused source behavior rows and unsupported
  reference expressions. These are retained rather than replaced with guesses.
- `source/tae/`: decoded source animation events and explicit effect/audio IDs.
- `source/audio_archives/`: original base/DLC `sd` archives and their hashes.
- `source/manifest.json`: aggregate source inventory.

The source graph is deliberately conservative. Shared helper actors and
alternate source uses of the same character can add unrelated rows. This is a
source archive, **not** a minimal dependency closure. Lua/HKS dynamic references,
cutscene actor/resource binding, common-event parameter substitution, conflicting
shared combat/effect dependencies and full Wwise routing still require work.

`integration/` contains:

- `model_map.json`, `assets.json`: free-family allocation and conversion records.
- `params.json`: projected rows, source/native differences and field losses.
- `native_delta.json`, `regulation_spec.json`: native row bodies and append-spec inventory.
- `native_package.json`: cloned AI goals, NPC/think/behavior maps, source throws,
  unresolved actors and encounter definitions.
- `player_receivers.json`: original shared player grab dependencies and native differences.
- `shared_assets.json`: preserved shared-bank fingerprints, additions and conflicts.
- `package/`: converted assets and staged shared merges.
- `installed_partial.json`: exact installed paths/hashes and deferred shared files.

**The debug spawner does not execute original map EMEVD.** Source phase scripts,
flags, helpers, cutscenes, parts and arena regions need an actual engine bridge.
Death-successor replacements or simplified controllers were not substituted.
Native AI/HKS, Havok, TAE and effect behavior is untested. Keep definitions disabled
until those mechanics and dependencies are actually integrated.

## Format references

The reader uses installed source assets and the local SoulsFormats/Soulstruct
definitions. MSBE layout and regulation-key reference: Smithbox commit
`cbd477a8fd6d436b3e011c8548e1de8fd8876918`,
[PartsParam.cs](https://github.com/vawser/Smithbox/blob/cbd477a8fd6d436b3e011c8548e1de8fd8876918/src/Andre/SoulsFormats/SoulsFormats/Formats/MSB/MSBE/PartsParam.cs)
and
[Keys.cs](https://github.com/vawser/Smithbox/blob/cbd477a8fd6d436b3e011c8548e1de8fd8876918/src/Andre/SoulsFormats/SoulsFormats/Util/Keys.cs).

The MSB reader only inspects original character placement records. It neither
rewrites source version headers nor claims full map-format conversion support.
