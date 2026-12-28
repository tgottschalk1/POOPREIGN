"""Install only owned ER source sound cues; never rewrite boss registrations."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
from local_logging import configure
configure()

from install_bosslab import closed
from repair_params import ROOT, OUT, WORK, read, write, digest
from repair_binder_layout import atomic


def legacy_cutoff_annotation(target, expected):
    """Recognize the old annotate() pass, which did not update ownership hashes.

    Require the exact owned original bytes after removing only added cutoff/end
    fields, then independently verify those additions against source TAE.
    Arbitrary changed manifests and WAVs still fail the ownership guard.
    """
    if target.name != 'audio.json' or not expected:
        return False
    cues=read(target)
    additions=[]
    for clip,events in cues.get('clips',{}).items():
        for cue in events:
            if 'cutoff' in cue or 'end' in cue:
                additions.append((clip,cue['t'],cue.get('event'),cue.pop('end',None),cue.pop('cutoff',None)))
    raw=(json.dumps(cues,indent=2)+'\n').encode()
    if not additions or hashlib.sha256(raw).hexdigest()!=expected:
        return False
    from audio import number, PREFIX, cutoff_of
    rules={}
    path=ROOT / 'extracted/eldenring/source/tae' / (cues['source_model']+'.json')
    for animation in read(path):
        for event in animation['events']:
            fields=event.get('params') or {}
            kind,sound=number(fields.get('Sound Type')),number(fields.get('Sound ID'))
            if 'sound' not in (event.get('name') or '').lower() or kind is None or sound is None or not 0<=kind<len(PREFIX):
                continue
            # The legacy annotation used unpadded names.
            rules[(str(animation['id']),round(event['start'],4),f'Play_{PREFIX[kind]}{sound}')]=cutoff_of(event)
    return all(cutoff is True and rules.get((clip,round(time,4),name))==(end,True)
               for clip,time,name,end,cutoff in additions)


def main(install=False, selected=None):
    if install:
        closed()
    package = OUT / "package/audio"
    models = read(OUT / "model_map.json")
    if selected:
        unknown=set(selected)-set(models)-set(models.values())
        if unknown:raise ValueError(f"Unknown ER models: {sorted(unknown)}")
        selected={models.get(m,m) for m in selected}
    recipes = read(ROOT / "content/eldenring/encounters.json")["encounters"]
    aliases = {models[model]: models[recipe["resource_models"][0]] for recipe in recipes
               if len(recipe.get("resource_models", [])) == 1 for model in recipe["models"]}
    partial_path = OUT / "installed_partial.json"
    partial = read(partial_path)
    planned, summaries = {}, []
    for model in models.values():
        if selected and model not in selected:continue
        path = package / model / "audio.json"
        if not path.exists() and model in aliases:
            path = package / aliases[model] / "audio.json"
        if not path.exists():
            continue
        cues = read(path)
        cues["model"] = model
        if path.parent.name != model:
            cues["source_resource_alias"] = path.parent.name
        raw = (json.dumps(cues, indent=2) + "\n").encode()
        planned[f"mod/audio/{model}/audio.json"] = dict(raw=raw)
        samples = sorted({f for events in cues["clips"].values() for event in events for f in event["files"]} |
                         {f for event in cues.get('events',{}).values() for f in event['files']})
        for sample in samples:
            if Path(sample).name != sample:
                raise ValueError("Source cue path outside its model directory")
            source = path.parent / sample
            if not source.is_file():
                raise ValueError("Decoded original cue missing: " + str(source))
            planned[f"mod/audio/{model}/{sample}"] = dict(source=source)
        summaries.append(dict(model=model, samples=len(samples),
                              effect_gated_events=sum(bool(event.get("when_effect_any")) for events in cues["clips"].values() for event in events),
                              unresolved=len(cues["unresolved"])))
    changes = []
    for relative, entry in planned.items():
        expected = partial["files"].get(relative)
        target = ROOT / relative
        current = digest(target) if target.exists() else None
        desired = hashlib.sha256(entry["raw"]).hexdigest() if "raw" in entry else digest(entry["source"])
        ownership='receipt'
        if current is not None and current not in (expected, desired):
            if not legacy_cutoff_annotation(target,expected):
                raise ValueError("Source audio destination is unowned or changed: " + relative)
            ownership='verified_legacy_source_cutoff_annotation'
        if current != desired:
            changes.append(dict(path=relative, previous=current, installed=desired,ownership=ownership))
    report = dict(state="staged", models=summaries, changes=changes, game_launched=False)
    if install and changes:
        backup = WORK / ("audio-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        backup.mkdir()
        shutil.copy2(partial_path, backup / partial_path.name)
        report["backup"] = str(backup)
        for row in changes:
            closed()
            relative, expected = row["path"], row["previous"]
            target = ROOT / relative
            if (digest(target) if target.exists() else None) != expected:
                raise ValueError("Concurrent source audio edit: " + relative)
            if target.exists():
                previous = backup / relative
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, previous)
            target.parent.mkdir(parents=True, exist_ok=True)
            entry = planned[relative]
            atomic(target, entry["raw"] if "raw" in entry else entry["source"].read_bytes())
            partial["files"][relative] = row["installed"]
            write(partial_path, partial)
        report["state"] = "installed_runtime_unverified"
        write(backup / "receipt.json", report)
    write(WORK / "audio_repair.json", report)
    print(f"{report['state']}: {len(changes)} ER audio files changed; {len(summaries)} model packs; "
          f"{sum(r['effect_gated_events'] for r in summaries)} source effect-gated cues")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--models", nargs='+', help='Restrict repair to source/target models')
    args=parser.parse_args()
    main(args.install,args.models)
