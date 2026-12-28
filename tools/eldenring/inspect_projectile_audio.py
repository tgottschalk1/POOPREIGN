"""Stage an offline source Bullet/FXR audio dependency inventory for owner notes."""
import json
from pathlib import Path
import subprocess
from local_logging import configure
configure()
from soulstruct.containers import Binder
from audio_projectiles import bullet_sounds

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/eldenring/audio/owner_20261213/projectiles'


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    models = {'fire_giant':'c4760', 'putrescent_knight':'c5020', 'rellana':'c5300'}
    report, wanted = {}, set()
    for boss, model in models.items():
        data = json.loads((ROOT / 'extracted/eldenring/source/encounters' / boss / 'params.json').read_text())
        bullets = {rid: {k:v for k,v in row['fields'].items() if k.startswith(('seId_', 'sfxId_', 'HitBulletID'))}
                   for rid,row in data.get('Bullet',{}).items()}
        for row in bullets.values():
            wanted.update(v for k,v in row.items() if k.startswith('sfxId_') and v > 0)
        tae = json.loads((ROOT / 'extracted/eldenring/source/tae' / (model+'.json')).read_text(encoding='utf-8-sig'))
        casts = []
        for clip in tae:
            for event in clip['events']:
                fields = event.get('params') or {}
                if 'sound' in (event.get('name') or '').lower() and str(fields.get('Sound Type','')).startswith('5('):
                    casts.append(dict(clip=clip['id'], t=event['start'], sound=fields.get('Sound ID')))
        report[boss] = dict(model=model, bullets=bullets, bullet_sounds=bullet_sounds(model), cast_sfx_sounds=casts)
    sources = ROOT / 'extracted/eldenring/source/files/sfx'
    extracted = {}
    banks = [sources / f'sfxbnd_{m}.ffxbnd.dcx' for m in models.values()]
    banks += sorted(sources.glob('sfxbnd_commoneffects*.ffxbnd.dcx'))
    for path in banks:
        if not path.exists():
            continue
        binder = Binder.from_path(path)
        for entry in binder.entries:
            if not entry.name.endswith('.fxr'):
                continue
            effect = int(Path(entry.name.replace('\\','/')).stem.lstrip('f'))
            if effect not in wanted:
                continue
            dest = OUT / (path.stem.split('.')[0] + '_' + Path(entry.name.replace('\\','/')).name)
            dest.write_bytes(entry.get_uncompressed_data())
            extracted[str(dest)] = dict(effect=effect, bank=path.name)
    (OUT / 'inventory.json').write_text(json.dumps(dict(encounters=report, effects=extracted),indent=2)+'\n')
    subprocess.run(['node', str(ROOT / 'tools/eldenring/inspect_projectile_fxr.mjs'),str(OUT / 'inventory.json')],check=True)
    print(f'Source projectile inventory: {len(extracted)} FXRs inspected; {OUT}')


if __name__ == '__main__':
    main()
