"""Restore Morgott's original attack effect via private PARAM and typed TAE IDs.

Source attack 3024 applies effect 16208. Its native row has no visual mapping;
native VFX 54340 also points to another FXR. Original dedicated FXR 621325 is
already installed verbatim. Never modify either shared native PARAM row.
"""
import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import shutil
import struct

from binder_layout import aligned_bytes, require_alignment
from effect_relocation import rules, project_effect, relocate_tae
from install_bosslab import closed
from lua50 import relocate_goals
from repair_params import ROOT, OUT, WORK, read, write, digest, tables, main as install_rows
from repair_binder_layout import atomic
from source_data import SourceParams
from soulstruct.containers import Binder


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def plan():
    config = rules()
    source = SourceParams((ROOT / 'extracted/eldenring/inspection/regulation.parambnd.dcx').read_bytes(), ROOT)
    installed = tables(ROOT / 'mod', ('SpEffectParam', 'SpEffectVfxParam'))
    rows, evidence = [], []
    for name, key in (('SpEffectParam', 'effects'), ('SpEffectVfxParam', 'vfx')):
        table = installed[name]
        for old, new in config[key].items():
            old = int(old)
            if new in source.table(name).rows:
                raise ValueError('Private effect ID occupied in original source')
            desired = project_effect(source, table, name, old, config)
            body = table.schema.encode(desired, original=table.rows[old])
            if new in table.rows:
                if table.rows[new] != body:
                    raise ValueError('Private effect row changed outside installer')
            else:
                rows.append(dict(param=name, id=new, copy_from=old, set=desired))
            evidence.append(dict(param=name, source=old, private=new, body_sha256=sha(body),
                                 native_source_body_sha256=sha(table.rows[old])))
    # The two reviewed original rows differ only in visual mapping plus known
    # neutral schema conversions. Refuse a future source/native revision that
    # changes their combat semantics.
    for name, old, allowed in (('SpEffectParam', 16208, {'vfxId'}), ('SpEffectVfxParam', 54340, {'midstSfxId'})):
        table = installed[name]
        values = project_effect(source, table, name, old, config)
        donor = table.schema.decode(table.rows[old])
        different = {field for field, value in values.items() if value != donor[field]}
        if different != allowed:
            raise ValueError('Reviewed native visual conflict changed')
    models = read(OUT / 'model_map.json')
    direct = []
    for model in [*models, 'c9997', 'modifier']:
        hks = ROOT / 'extracted/eldenring/source/files/action/script' / (model + '.hks')
        if hks.exists():
            raw = hks.read_bytes()
            for effect in config['effects']:
                if any(struct.pack(endian + kind, int(effect)) in raw for endian in ('<', '>') for kind in ('f', 'd')):
                    direct.append(str(hks))
    chunks = 0
    for path in (ROOT / 'extracted/eldenring/source/files/script').glob('*.luabnd.dcx'):
        for entry in Binder.from_path(path).entries:
            raw = entry.get_uncompressed_data()
            if not raw.startswith(b'\x1bLua\x50'):
                continue
            chunks += 1
            _, uses = relocate_goals(raw, {}, numeric_goals={int(i): int(i) for i in config['effects']})
            if uses:
                direct.append(str(path) + ':' + str(entry.entry_id))
    if direct:
        raise ValueError('Effect has additional compiled callers: ' + repr(direct))
    # All source TAE fields, not merely this model, must retain exactly the
    # reviewed caller closure before redirecting its parameter row.
    callers = []
    for path in (ROOT / 'extracted/eldenring/source/tae').glob('c[0-9][0-9][0-9][0-9].json'):
        for animation in read(path):
            for event in animation['events']:
                if str(event['params'].get('SpEffect ID')) in config['effects']:
                    callers.append((path.stem, animation.get('id', animation.get('animation')), event['type']))
    if callers != [('c2130', 3024, 66)]:
        raise ValueError('Source TAE caller closure changed: ' + repr(callers))
    source_fx = ROOT / 'extracted/eldenring/source/files/sfx/sfxbnd_c2130.ffxbnd.dcx'
    live_fx = ROOT / 'mod/sfx/sfxbnd_c8740.ffxbnd.dcx'
    def effect_payload(path):
        entries = {Path((e.path or '').replace('\\', '/')).name.lower(): e.get_uncompressed_data()
                   for e in Binder.from_path(path).entries}
        return {name: sha(payload) for name, payload in entries.items() if name in ('f000621325.fxr', 'f000621325.ffxreslist')}
    original_fx = effect_payload(source_fx)
    if len(original_fx) != 2 or effect_payload(live_fx) != original_fx:
        raise ValueError('Required original dedicated effect resources are missing or changed')
    report = dict(rows=rows, expected=[], evidence=evidence, source_fx=original_fx,
                  ai_chunks_scanned=chunks, additional_compiled_callers=direct,
                  input_regulation_sha256=digest(ROOT / 'mod/regulation.bin'))
    write(WORK / 'effect_rows.json', report)
    return report


def repair_tae(install):
    relative = 'mod/chr/c8740.anibnd.dcx'
    target, staged = ROOT / relative, OUT / 'package/chr/c8740.anibnd.dcx'
    manifests = {name: read(OUT / name) for name in ('installed_partial.json', 'bosslab_install.json', 'assets.json')}
    partial, lab, assets = (manifests[name] for name in manifests)
    expected = partial['files'][relative]
    if digest(target) != expected:
        raise ValueError('Morgott animation archive differs from owned installation')
    binder, changes = Binder.from_path(target), []
    for entry in binder.entries:
        raw = entry.get_uncompressed_data()
        if raw.startswith(b'TAE '):
            updated, edited = relocate_tae(raw, 'c2130')
            if edited:
                entry.set_uncompressed_data(updated)
                changes.extend(edited)
    if not changes:
        if digest(staged) != expected:
            raise ValueError('Owned effect relocation differs from staging')
        print('Original Morgott TAE effect relocation already installed')
        return
    raw = aligned_bytes(binder)
    require_alignment(raw)
    if digest(staged) not in (expected, sha(raw)):
        raise ValueError('Morgott animation stage has unrelated changes')
    backup = WORK / ('effects-' + datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    receipt = dict(state='staged', path=relative, before=expected, after=sha(raw), changes=changes,
                   runtime_visual_verification=False)
    for name in manifests:
        shutil.copy2(OUT / name, backup / name)
    for path, name in ((staged, 'stage.anibnd.dcx'), (target, 'installed.anibnd.dcx')):
        if path == target and not install:
            continue
        if path == target:
            closed()
        if digest(path) not in ((expected, sha(raw)) if path == staged else (expected,)):
            raise ValueError('Concurrent animation archive change')
        shutil.copy2(path, backup / name)
        atomic(path, raw)
    if install:
        partial['files'][relative] = sha(raw)
        if relative in lab['files']:
            lab['files'][relative]['installed'] = sha(raw)
        for row in assets['files']:
            if row['destination'] == relative.removeprefix('mod/'):
                row.update(sha256=sha(raw), effect_relocation=1)
        for name, manifest in manifests.items():
            write(OUT / name, manifest)
        receipt['state'] = 'installed_runtime_unverified'
    write(backup / 'receipt.json', receipt)
    write(WORK / 'effect_repair.json', receipt)
    print(f"{receipt['state']}: {len(changes)} typed original effect reference; all other TAE bytes retained")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install', action='store_true')
    args = parser.parse_args()
    if args.install:
        closed()
    report = plan()
    if report['rows']:
        install_rows(args.install, WORK / 'effect_rows.json')
    repair_tae(args.install)
