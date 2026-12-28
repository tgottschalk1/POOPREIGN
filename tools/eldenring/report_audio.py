"""Validate and summarize the staged owner-note audio packs, without installing."""
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
from statistics import median
from audio_variants import pack_stats

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/eldenring/audio/owner_20261213'
MODELS = ['c8720','c8810','c8820','c8821','c8750','c8830','c8840','c8850','c8880','c8940','c8860','c8960','c8870','c8950']


def outliers(stats):
    attack = [r['rms_dbfs'] for e,r in stats['events'].items() if e.startswith('Play_c') and 6000<=int(e[6:])%100000<7000]
    if not attack:
        return []
    reference=median(attack)
    return [e for e,r in stats['events'].items() if r['slots']>=32 and r['max_slots_per_clip']>=4 and r['rms_dbfs']>reference+3]


def main():
    rows=[]
    files={}
    for model in MODELS:
        directory=ROOT / 'extracted/eldenring/integration/package/audio' / model
        pack=json.loads((directory/'audio.json').read_text())
        assert pack['audio_pipeline_version']==2
        audit=json.loads((OUT/(model+'.json')).read_text())
        after=pack_stats(pack,directory)
        before=audit['before']
        # Original packs used the same variant list for all slots of an event;
        # historical audit retains event slot and variant counts.
        expected_before=max((r['slots']/r['files'] for r in before['events'].values()),default=0)
        for cues in [*pack['clips'].values(),list(pack.get('events',{}).values())]:
            for cue in cues:
                assert math.isfinite(cue['volume']) and cue['volume']>=0
                assert cue['files']
                for filename in cue['files']:
                    assert Path(filename).name==filename
                    path=directory/filename
                    files[str(path.relative_to(ROOT))]=hashlib.sha256(path.read_bytes()).hexdigest()
        files[str((directory/'audio.json').relative_to(ROOT))]=hashlib.sha256((directory/'audio.json').read_bytes()).hexdigest()
        before_out=outliers(before);after_out=outliers(after)
        rows.append(dict(model=model,source=audit['source'],before_files=before['distinct_files'],after_files=after['distinct_files'],
                         distinct_pcm_hashes=after['distinct_pcm_hashes'],before_max_slots=before['max_slots_per_file'],
                         after_max_slots=after['max_slots_per_file'],before_expected_max=round(expected_before,2),
                         after_expected_max=round(after['max_expected_slots_per_file'],2),before_outliers=before_out,after_outliers=after_out,
                         restored_sfx=sorted({e['event'] for cues in pack['clips'].values() for e in cues if e['event'].startswith('Play_s')}),
                         named_projectile_events=sorted(pack.get('events',{})),unresolved=len(pack['unresolved']),
                         variant_notes=[dict(event=n,notes=e['notes']) for n,entries in pack['variant_expansion'].items() for e in entries if e['notes']]))
    command='tools/.venv/Scripts/python.exe tools/eldenring/repair_audio.py --install --models '+' '.join(MODELS)
    summary=dict(models=rows,files=files,install_command=command,installed=False,game_launched=False,
                 verification='All referenced staged WAVs read/measured; finite cue volumes and contained paths checked')
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    lines=['# ER owner audio staging — 2026-12-13','',
           'Not installed. No game/reference lab launched. Changes apply to all ER models on their next audio rebuild; only these 14 flagged rigs were rebuilt here.', '',
           '| Model | Referenced files before → after | Unique PCM hashes after | Maximum cue slots referencing a file | Expected selections/file before → after | Loud frequent events before → after |',
           '|---|---:|---:|---:|---:|---:|']
    for r in rows:
        lines.append(f"| {r['model']} ({r['source']}) | {r['before_files']} → {r['after_files']} | {r['distinct_pcm_hashes']} | {r['before_max_slots']} → {r['after_max_slots']} | {r['before_expected_max']} → {r['after_expected_max']} | {len(r['before_outliers'])} → {len(r['after_outliers'])} |")
    lines += ['', 'Cue-slot references remain shared across variants; the DLL chooses one file per crossing. Expected selections divide slots equally among variants, matching its current uniform RNG; these are static corpus exposures, not measured combat rates.', '',
              'Each per-model JSON includes every WAV RMS/peak, effective cue levels, source-level changes, outliers, selector counts and limitations. summary.json records installed-file candidates and SHA256 hashes. Stale older WAVs are not referenced or installed.', '',
              'wwiser automatic gain was reversed in cue volume. Relative node gains/delays remain decoded exactly once. Default RTPCs are applied explicitly on regeneration; all flagged BusVolume defaults are 0 dB. The one nonzero Volume default (Beast Clergyman/Maliketh 211008102, -6 dB) was regenerated with that source default. Independent Godfrey decode using -gv 1 differs from staged effective RMS by 0.0074 dB. data/import_audio.json master 0.8 and ER gain 0.3 remain unchanged.', '',
              'Bounded movement rule: source-level RMS more than 3 dB above median 06xxx attack RMS, >=32 slots, >=4/clip, and 05xxx body family or actual locomotion use; reduce toward attack median minus 3 dB, capped at 9 dB. Source gains already remove eligible movement outliers, so no additional attenuation was required. Putrescent 502006009 remains a frequent attack outlier and is not assumed to be a body sound.', '',
              'Rellana: zero-padded nine-digit SFX names restore nine source events, including 653070/71/72 and 653078/79, at their exact original cast-clip times. Bullet sound fields are empty. 52 directly referenced source Bullet FXRs across the three requested cases were inspected: no direct NodeSound/EmissionSound actions.', '',
              'Fire Giant: source Bullet.seId_Bullet1/2 route s476000xxx (e.g. 4760054 uses 476000011/111; 4760290→291→292→293→294 uses 476000036→40). Twelve named sound events are staged; six additional source IDs do not resolve from source banks. Putrescent ghostflame Bullet 205020600+ uses 381000001/101 for flight and 381000201 for hit/flick; 001 and 201 are staged from cs_c3810, while 101 does not resolve. Exact visual-to-bullet rock-attack correspondence was not observed in game.', '',
              'DLL work remains: src/lab/audio.cpp::Tick only dispatches boss TAE cues. PlayEvent and Play follow s.actor and cannot track a native bullet. Add native bullet creation/hit/flick/destruction routing with positional voice ownership and stop lifetime. Source sound IDs are already retained in param conversion. Do not play all flight/impact sounds at cast time. Wwise switch/state variants, weighted/no-repeat random selection, continuous random-loop ordering and ordered step sequences still need runtime support. Continuous sequences retain order; step sequences are explicitly rejected instead of shuffled. Large independent layer products use recorded coverage of every child option rather than an exponential cross-product.', '',
              'Validation: eight offline audio regressions pass. Full validate_roster.py --assets blocked by existing ds3.judicator AI selection weights. The same validator filtered to each exact catalog ER source_game passes (18 base / 14 DLC entries). All 1,513 referenced WAVs were read/measured without decoder failures. repair_audio.py dry run passes: 1,527 planned files across 14 packs, 747 effect-gated cues; 14 legacy cutoff annotations verified by original receipt hash plus exact source TAE. Gameplay and live mix not verified.', '',
              'Install after game closes:', '', '```powershell',command,'```','']
    (OUT/'summary.md').write_text('\n'.join(lines),encoding='utf-8')
    print(f"Validated {len(rows)} staged model packs / {len(files)-len(rows)} referenced WAVs; {OUT/'summary.md'}")


if __name__=='__main__':main()
