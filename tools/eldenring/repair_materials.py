"""Install exact private source materials and their parsed model references.

Only the two declared collisions are handled. Existing shared material payloads
must all survive byte-for-byte. No meshes, masks, shaders or textures are replaced.
"""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil

from install_bosslab import closed
from repair_binder_layout import atomic, sha
from shared_assets import leaf, material_paths, source_material_definition, target_material_definition
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'extracted/eldenring/integration'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    atomic(path, (json.dumps(data, indent=2)+'\n').encode())


def main(install=False):
    if install:
        closed()
    aliases = read(ROOT / 'content/eldenring/material_ids.json')['models']
    mapping = read(OUT / 'model_map.json')
    paths = ['mod/material/allmaterial.matbinbnd.dcx'] + [f'mod/chr/{model}.chrbnd.dcx' for model in aliases]
    partial_path, lab_path, assets_path = (OUT / name for name in ('installed_partial.json','bosslab_install.json','assets.json'))
    partial, lab, assets = read(partial_path), read(lab_path), read(assets_path)
    owned = dict(partial['files'])
    owned.update({name: row['installed'] for name, row in lab['files'].items()})
    expected_additions = {private.lower()+'.matbin' for names in aliases.values() for private in names.values()}
    live_material = Binder.from_path(ROOT / paths[0])
    staged_material = Binder.from_path(OUT / 'package' / paths[0].removeprefix('mod/'))
    before = {leaf(e.path): e for e in live_material.entries}
    after = {leaf(e.path): e for e in staged_material.entries}
    if any(name not in after or entry.get_uncompressed_data() != after[name].get_uncompressed_data()
           or entry.entry_id != after[name].entry_id or (name not in expected_additions and entry.path != after[name].path)
           for name, entry in before.items()) or set(after)-set(before) != expected_additions-set(before):
        raise RuntimeError('Shared material stage changes an existing entry or adds undeclared materials')
    source_materials = {}
    for path in sorted((ROOT / 'extracted/eldenring/source/files/material').glob('*.dcx')):
        if '.matbinbnd' not in path.name:
            continue
        source_materials.update({leaf(e.path):e.get_uncompressed_data() for e in Binder.from_path(path).entries})
    for names in aliases.values():
        for original, private in names.items():
            if after[private.lower()+'.matbin'].get_uncompressed_data() != source_materials[original.lower()+'.matbin']:
                raise RuntimeError('Private material payload differs from original: '+original)
    for model in aliases:
        # Normalize the two allowed complete MTD path changes, then compare every
        # byte against the current owned model, including all vertex/bone data.
        live = Binder.from_path(ROOT / f'mod/chr/{model}.chrbnd.dcx')
        staged = Binder.from_path(OUT / f'package/chr/{model}.chrbnd.dcx')
        old_entries = {e.entry_id:e for e in live.entries}
        if set(old_entries) != {e.entry_id for e in staged.entries}:
            raise RuntimeError('Character entry inventory changed')
        for entry in staged.entries:
            old, new = old_entries[entry.entry_id].get_uncompressed_data(),entry.get_uncompressed_data()
            expected = old
            if old.startswith(b'FLVER'):
                for definition in material_paths(old):
                    original = source_material_definition(definition,model,mapping)
                    target = target_material_definition(original,model,mapping)
                    for encoding in ('utf-16-le','shift_jis'):
                        start, end = ((s+'\0').encode(encoding) for s in (definition,target))
                        if len(start)!=len(end):
                            raise RuntimeError('Material path changes string width')
                        expected=expected.replace(start,end)
            if new!=expected:
                raise RuntimeError('Stage changed character bytes outside parsed material paths')
    for relative in paths:
        if sha((ROOT / relative).read_bytes()) != owned.get(relative):
            raise RuntimeError('Unowned/concurrently changed archive: '+relative)
    backup = OUT / ('materials-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    for path in (partial_path,lab_path,assets_path):
        shutil.copy2(path,backup / path.name)
    receipt = dict(state='validated',files=[],existing_shared_entries_preserved=len(before),original_materials=sorted(expected_additions))
    write(backup / 'receipt.json',receipt)
    for relative in paths:
        target, staged = ROOT / relative, OUT / 'package' / relative.removeprefix('mod/')
        raw = staged.read_bytes()
        if sha(raw)==owned[relative]:
            continue
        receipt['files'].append(dict(path=relative,before=owned[relative],after=sha(raw)))
        if install:
            closed()
            if sha(target.read_bytes())!=owned[relative]:
                raise RuntimeError('Concurrent material installation')
            copy = backup / relative
            copy.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(target,copy)
            atomic(target,raw)
            if relative in partial['files']:
                partial['files'][relative]=sha(raw)
                write(partial_path,partial)
            if relative in lab['files']:
                lab['files'][relative]['installed']=sha(raw)
                write(lab_path,lab)
            for row in assets['files']:
                if row['destination']==relative.removeprefix('mod/'):
                    row['sha256']=sha(raw)
            write(assets_path,assets)
        write(backup / 'receipt.json',receipt)
    receipt['state']='installed_rendering_unverified' if install else 'staged'
    write(backup / 'receipt.json',receipt)
    write(ROOT / 'extracted/eldenring/full_repair/material_repair.json',receipt)
    print(f"{receipt['state']}: {len(receipt['files'])} archives, two original materials, {len(before)} existing entries preserved")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    main(parser.parse_args().install)
