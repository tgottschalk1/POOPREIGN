"""Read-only discovery for the DS owner audio audit; outputs only to extracted/."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/ds_audio/owner_20261213'


def inventory():
    rows = []
    for game in ('DarkSouls1', 'DarkSouls2', 'DarkSouls3'):
        for path in sorted((ROOT / 'bosses' / game).glob('*/boss.json')):
            boss = json.loads(path.read_text(encoding='utf-8'))
            model = boss['spawn']['model']
            audio = ROOT / 'mod/audio' / model / 'audio.json'
            pack = json.loads(audio.read_text()) if audio.exists() else {}
            cues = [e for es in pack.get('clips', {}).values() for e in es]
            rows.append(dict(game=game, folder=path.parent.name, model=model,
                             source=boss.get('source', {}).get('chr'), pack_source=pack.get('source'),
                             cues=len(cues), events=len({e['event'] for e in cues}),
                             files=len({f for e in cues for f in e['files']}),
                             single=sum(len(e['files']) == 1 for e in cues), audio_exists=audio.exists()))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'inventory.json').write_text(json.dumps(rows, indent=2))
    for game in ('DarkSouls1', 'DarkSouls2', 'DarkSouls3'):
        selected = [r for r in rows if r['game'] == game]
        print(game, len(selected), 'definitions', len({r['model'] for r in selected}), 'models',
              'missing', [r['folder'] for r in selected if not r['audio_exists']])
    for row in rows:
        if row['folder'] in ('ArmoredHollow','BalderKnightSword','BlackKnightSword','Ornstein','Smough','DemonFiresage','LookingGlassKnight','Rotten'):
            print(row)


if __name__ == '__main__':
    inventory()
