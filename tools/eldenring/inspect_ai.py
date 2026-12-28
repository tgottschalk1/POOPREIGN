"""Inspect every original registered AI bundle without changing executable AI.

Decompiler output is reference material only. Original bytecode hashes and the
instruction parser remain authoritative; decompiled scripts are never compiled
back into the import. Decompilation is sequential because the tool shares a temp.
"""
import hashlib
from pathlib import Path
import re

from lua_chunk import parse, functions, globals_used
from repair_params import ROOT, OUT, WORK, read, write
from soulstruct.base.ai.lua import decompile_lua
from soulstruct.containers import Binder


def main():
    records=[]
    index_path=WORK / 'source_ai/index.json'
    previous={(r['bundle'],r['entry']):r for r in read(index_path)['scripts']} if index_path.exists() else {}
    identities=read(ROOT / 'content/eldenring/runtime_ids.json')
    bundles=[(int(goal),kind) for kind,key in (('battle','battle_goals'),('logic','logic_goals')) for goal in identities[key]]
    for goal,kind in bundles:
        name=f"{goal:06d}_{kind}"
        source=ROOT / 'extracted/eldenring/source/files/script' / (name+'.luabnd.dcx')
        for entry in Binder.from_path(source).entries:
            if not entry.path.endswith('.lua'):
                continue
            raw=entry.get_uncompressed_data()
            node=parse(raw)
            dependencies=globals_used(node)
            folder=WORK / 'source_ai' / name
            folder.mkdir(parents=True,exist_ok=True)
            path=folder / Path(entry.path.replace('\\','/')).name
            row=dict(bundle=name,entry=entry.path,source_sha256=hashlib.sha256(raw).hexdigest(),
                functions=sum(1 for _ in functions(node)),instruction_count=sum(len(f['code']) for f in functions(node)),
                global_reads=sorted(dependencies['reads']),members=sorted(str(v) for v in dependencies['members']))
            try:
                old=previous.get((name,entry.path),{})
                text=path.read_text(encoding='utf-8') if path.exists() and old.get('source_sha256')==row['source_sha256'] else decompile_lua(raw,script_name=entry.path)
                path.write_text(text,encoding='utf-8')
                row.update(decompiled_reference=path.relative_to(ROOT).as_posix(),
                           ai_methods=sorted(set(re.findall(r':([A-Za-z_]\w*)\(',text))))
            except Exception as error:
                row['decompiler_blocker']=str(error)
            records.append(row)
            print(f"{name}: {row['functions']} original functions, {row['instruction_count']} instructions; reference {'blocked' if 'decompiler_blocker' in row else 'decoded'}",flush=True)
        write(WORK / 'source_ai/index.json',dict(bundles=len({r['bundle'] for r in records}),scripts=records,
            note='Decompiler reference only, not execution verification. Original source bytecode is installed through isolated bindings.'))


if __name__=='__main__':
    main()
