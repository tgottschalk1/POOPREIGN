"""Inspect original DS1 material references and verify shared texture candidates.

Suggestions are source dependencies, never enemy identity or runtime evidence.
Unresolved names remain explicit; this does not search arbitrary game files.
"""
import argparse
import json
from pathlib import Path, PureWindowsPath
import re

from soulstruct.containers import Binder, TPF
from soulstruct.flver import FLVER


def character_textures(root, character):
    binder = Binder.from_path(root / 'chr' / f'{character}.chrbnd.dcx')
    headers = [e for e in binder.entries if e.name.lower().endswith('.chrtpfbhd')]
    entries = (Binder.from_bytes(headers[0].data, (root / 'chr' / f'{character}.chrtpfbdt').read_bytes()).entries
               if headers else binder.entries)
    names = {t.stem for e in entries if e.name.lower().endswith(('.tpf', '.tpf.dcx'))
             for t in TPF.from_bytes(e.data).textures}
    return binder, names


def discover(root, character):
    root = Path(root)
    binder, available = character_textures(root, character)
    model = FLVER.from_bytes(next(e.data for e in binder.entries if e.name.lower().endswith('.flver')))
    required = {PureWindowsPath(t.path).stem for mesh in model.meshes for t in mesh.material.textures
                if t.path and t.texture_type in ('g_Diffuse', 'g_Bumpmap')}
    missing = required - available
    sources, verified = [], {}
    candidates = sorted({m[1] for name in missing if (m := re.match(r'^(c\d{4})(?:_|$)', name))})
    for candidate in candidates:
        if not (root / 'chr' / f'{candidate}.chrbnd.dcx').is_file(): continue
        _, names = character_textures(root, candidate)
        matches = missing & names
        if matches:
            sources.append(candidate)
            verified[candidate] = sorted(matches)
            missing -= names
    shared = root / 'parts/Common_Body.tpf'
    if missing and shared.is_file():
        names = {t.stem for t in TPF.from_path(shared).textures}
        matches = missing & names
        if matches:
            sources.append({'tpf': 'parts/Common_Body.tpf'})
            verified['parts/Common_Body.tpf'] = sorted(matches)
            missing -= names
    return {'character': character, 'required_textures': sorted(required),
            'texture_sources': sources, 'verified_shared_textures': verified,
            'unresolved': sorted(missing)}


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('installation'); p.add_argument('character'); p.add_argument('output')
    a = p.parse_args()
    result = discover(a.installation, a.character)
    Path(a.output).write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
