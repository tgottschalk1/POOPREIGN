"""Generate the historical disabled-import report before Boss Lab activation.

After activation, the hand-maintained progress file contains owner feedback and
crash investigations that this initial-state report must never overwrite.
"""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT / "extracted/eldenring/integration"

BLOCKERS={
"malenia":"Transformation event, clone actors and source lifesteal/status differences",
"maliketh":"Beast Clergyman transition and Destined Death parameter differences",
"starscourge_radahn":"Meteor/arena events and original encounter actors/flags",
"morgott":"Phase events and shared holy/projectile/status differences",
"godfrey":"Serosh/Hoarah Loux actor transition, cutscene and event bindings",
"radagon":"Radagon-to-Elden-Beast event, cutscene and arena/actor transition",
"rennala":"Scholar protection puzzle, phase change, summons and arena transition",
"rykard":"Serpent transition and Serpent-Hunter/player encounter dependencies",
"fire_giant":"Limb/part events, phase transition and arena dependencies",
"placidusax":"Teleport/arena event dependencies and shared lightning/laser effects",
"fortissax":"Encounter events and shared lightning/death/status dependencies",
"consort_radahn":"Second-phase event/cutscene/actor bindings and holy effects",
"messmer":"Base Serpent transformation, component actors and attachment events",
"rellana":"Original phase events and shared magic/infusion dependencies",
"bayle":"Second-phase/part events and shared fire/lightning dependencies",
"midra":"Original transformation/encounter events and frenzy dependencies",
"metyr":"Arena/event dependencies and original shared special effects",
"romina":"Original encounter events and shared rot/butterfly dependencies",
"putrescent_knight":"Original encounter/helper events and shared attack dependencies",
"scadutree_avatar":"Original three-stage resurrection and encounter flag execution",
"gaius":"Original encounter events and shared combat/effect differences; Sekiro behavior collision isolated",
}


def main():
    if (OUT / "bosslab_install.json").exists():
        raise RuntimeError("Initial staging report is obsolete after Boss Lab activation; preserve ELDEN_RING_IMPORT_PROGRESS.md")
    recipes=json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    native=json.loads((OUT / "native_package.json").read_text())
    install=json.loads((OUT / "installed_partial.json").read_text())
    shared=json.loads((OUT / "shared_assets.json").read_text())
    receivers=json.loads((OUT / "player_receivers.json").read_text())
    spec=json.loads((OUT / "regulation_spec.json").read_text())
    audio_path=ROOT / "extracted/eldenring/audio/import.json"
    audio=json.loads(audio_path.read_text()) if audio_path.exists() else {"models":[]}
    audio_models=[r for r in audio["models"] if "events" in r]
    lines=["# Elden Ring / Shadow of the Erdtree integration — 2026-10-19", "",
        "**Partial integration: 0/21 complete encounters. All 21 are registered, explicitly disabled, under the two requested menu categories.**",
        "The original resources are real converted game data, not substitute bosses. Registry entries and imported assets alone do not complete an encounter.","",
        "No Nightreign launch/control, gameplay, visual tests, test suites, C++/C# compilation, DLL build or regulation build was performed. Only static source/asset inspection, conversion, audio decoding and isolated file installation were used. No audio was played by the decoder.","",
        "## Installed and staged work", "",
        f"- Installed {len(install['files'])} isolated resource/config files. Exact paths/hashes: `extracted/eldenring/integration/installed_partial.json`.",
        "- Original models, skeletons, textures, mesh geometry, weapons contained in character binders, full available animation divisions, HKS and Havok graphs were reused. Resource families occupy free c8700–c8980 slots; existing native/import models were not replaced.",
        "- Havok conversion retains numeric graph data and SDKV/INDX, relocates indexed resource strings at fixed width, and adds NR's CMSG type member/hash in existing padding. TAE bank/owner identifiers are relocated while preserving original event bytes, groups and timings. Engine acceptance and semantic compatibility remain untested.",
        "- Original compiled Lua battle/logic bundles are cloned to unused goal IDs, including cross-goal references. Instruction bytes, function order and attack-selection code are preserved; numeric player entity 10000 is not changed.",
        "- Original NPC/think rows, source area-scaled HP and attack behavior families are isolated into new IDs. Source behavior row offsets, including aliases whose descriptive judge differs, are preserved. This avoids Gaius overwriting the existing Sekiro behavior family.",
        f"- {spec['rows']} native-format row bodies/specifications are exported to `extracted/sekiro/roster_specs/cEldenRing.json` for the established combined regulation builder. **The active regulation has not been changed.**",
        f"- {len(native['source_throw_rows'])} original throw rows are converted/staged and await combined regulation installation. Original player receiver dependencies are shared c0000 resources: {len(receivers['receivers'])} required TAE IDs, with {len(receivers['missing_native_tae'])} absent from NR (Midra c5051 receiver 70690). Original clip/compendium data is staged for reconciliation; no shared player file is replaced. See `integration/player_receivers.json`.",
        f"- {len(native['effects'])} dedicated original character effect banks are installed under relocated model names. No generic replacement spells or particles were authored.",
        f"- {len(shared['materials'])} original materials and {sum(r['added'] for r in shared['effects'])} missing shared effect/texture entries are staged as append-only merges. Existing entries are retained. These shared banks are **not installed**; {len(shared['conflicts'])} differing shared entries are recorded for reconciliation.",
        f"- Separate original base/DLC material banks resolve the inspected FLVER references: {len(shared['missing_materials'])} missing material filenames remain. This is a static filename inventory, not visual/runtime validation; conflicting shared materials and shaders still require reconciliation.",
        f"- Audio manifest currently contains {sum(r['events'] for r in audio_models)} independent original Wwise events across {len(audio_models)} models. Source cues use original TAE start times and the existing audio player. Conditional Wwise alternatives are omitted rather than randomized across incompatible states. See limitations below.",
        "- Original map placements, EMEVD instructions/parameters, phase/cutscene resources and parameter dependencies remain preserved in ignored `extracted/eldenring/source/`.","",
        "## All 21 requested encounters", "",
        "Every row is **PARTIAL_BLOCKED / NOT SPAWNABLE / UNTESTED**. The model is the allocated starting actor; phase and helper models are also staged where present in the source dependency inventory.","",
        "| Encounter | Starting model | Principal remaining encounter work |", "|---|---|---|"]
    for recipe in recipes:
        key=recipe['id'].split('.')[1]
        definition=json.loads((ROOT / "bosses/EldenRing" / key / "boss.json").read_text(encoding="utf-8"))
        lines.append(f"| {recipe['name']} | {definition['spawn']['model']} | {BLOCKERS[key]} |")
    lines.extend(["", "## Concrete blockers and limitations", "",
        "1. **Original event execution is missing.** The debug spawner gives actors event entity ID 0 and does not execute original map EMEVD. No resolved runtime bridge exists for these original entity/group IDs, flags, regions, NPC parts, cutscenes and actor lifetimes. Malenia event 15002811, for example, includes transformation effects, parts, camera, relocation and animation operations. Preserving its instructions is not executing them. A generic HP/death successor would skip this source logic and was not substituted.",
        "2. **Original shared combat rows differ.** Native NR retains many ER IDs but changes some attack, bullet and status fields. Existing rows have not been overwritten. Non-neutral ER additive defense/damping fields, removed ER-only fields, lifesteal/Destined Death differences and unresolved dynamic references remain in per-encounter parameter reports. NPC/think/behavior isolation resolves their ID conflicts; it does not resolve all shared status/bullet semantics.",
        "3. **Shared visual dependencies remain incomplete.** Original material paths are relocated in complete FLVER string fields without rebuilding geometry. Staged shared merges preserve existing entries, leaving conflicts explicit. Shared FXR/texture IDs and shader compatibility still need reconciliation. One absent source MSB NPC reference (Elden Beast row 22000178) remains unresolved rather than using a fake actor.",
        "4. **Audio is partial.** Only independently resolved source event audio is attached. Stateful/dynamic-offset TAE cues, Wwise game-sync branches, unresolved media, stopping/loop/state behavior, encounter music and phase-linked dialogue need proper source routing. The existing player does not reproduce the complete Wwise sound engine.",
        "5. **Runtime compatibility remains untested.** Original HKS/aicommon function bindings, Havok graph acceptance, TAE bank compatibility, effect loading and combat behavior are not declared working. No controller was substituted to hide missing native functions.",
        "6. **The combined regulation is not installed.** The exported specification is picked up by the existing builder without changing it. The no-build instruction prevents running that builder in this task; it also invokes checks. Do not replace the combined regulation with ER/vanilla data or a standalone append that bypasses other rosters and POOPREIGN fingerprints.","",
        "## Parallel-development boundaries", "",
        "The catalog was clean before the guarded append. `data/enemies.json` now has only the 21 new definition references appended; prior entries are preserved. The installer refuses unrelated catalog edits or replacement of unowned resources and checks that Nightreign is not running before writing `mod/`.","",
        "Dirty shared files (`src/lab/lab.cpp`, `src/app.cpp`, CMake, NrTool dispatch/parameter code and the combined regulation builder) belong to concurrent work and were left untouched. A faithful runtime event bridge requires shared integration; it is deferred under the owner's no-conflict rule. Shared material/effect installation is also deferred. Valheim, Minecraft, paused Hollow Knight, Sekiro and RoR2 implementations were not modified.","",
        "## Files created or changed", "",
        "- Changed: `data/enemies.json` (21 disabled definition references).",
        "- Created: `bosses/EldenRing/<encounter>/boss.json` for every row above.",
        "- Created/extended: `tools/eldenring/{archive,source_data,extract_roster,inspect_assets,stage_audio,param_codec,prepare_params,havok,convert_assets,lua50,package_native,player_receivers,shared_assets,audio,export_regulation,install_partial,write_report}.py` and `tools/eldenring/README.md`.",
        "- Updated: `docs/IMPORTED_BOSSES.md` (clarify disabled ER entries); `docs/IMPORTED_ENEMIES.md` (title encoding).",
        "- Created: `content/eldenring/encounters.json`, `content/eldenring/entry_actors.json`, and this report.",
        "- Local ignored outputs: `extracted/eldenring/`, `extracted/sekiro/roster_specs/cEldenRing.json`, and isolated `mod/chr`, `mod/action/script`, `mod/script`, `mod/sfx`, `mod/audio` additions listed in the install manifest. Original source assets are not committed or redistributed.","",
        "## Resume", "",
        "Read this report, `tools/eldenring/README.md`, `integration/native_package.json`, `params.json`, `shared_assets.json` and the original per-fight event records. Prioritize the real EMEVD/entity/region/flag/part/cutscene bridge and shared combat/effect relocation. Keep entries disabled until actual encounter dependencies are integrated. Do not count registration, conversion or asset presence as completed mechanics. The owner handles gameplay testing.",""])
    (ROOT / "ELDEN_RING_IMPORT_PROGRESS.md").write_text("\n".join(lines),encoding="utf-8")
    print("Updated ELDEN_RING_IMPORT_PROGRESS.md from import manifests; no runtime checks performed")


if __name__=="__main__":main()
