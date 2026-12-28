"""Rebuild all configured DS1 combat rows without reconverting character assets.

    tools/.venv/Scripts/python.exe tools/convert/build_params.py
"""
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]

def read(path):
    return json.loads(re.sub(r'^\s*//.*$', '', Path(path).read_text(), flags=re.M))

def collect_spec(root, work, py):
    rows, ids = [], set()
    for boss_file in sorted((root / 'bosses').glob('*/*/boss.json')):
        definition = read(boss_file)
        if 'import' not in definition: continue
        params = boss_file.parent / definition['import'].get('params','params.json')
        tuning = read(params)
        critical = tuning.get('critical', {})
        if critical.get('enabled', False):
            evidence = read(boss_file.parent / 'critical.json')
            permissions = {'neither': set(), 'parryable': {'parry'},
                           'backstabbable': {'backstab'}, 'both': {'parry', 'backstab'}}
            if not permissions[critical['mode']].issubset(permissions[evidence['source_mode']]):
                raise ValueError(f'Critical policy exceeds reviewed source eligibility: {boss_file}')
            source_judges = {judge for clip in evidence['source_parry_windows'] for judge in clip['associated_judges']}
            if not set(critical.get('parry_judges', [])).issubset(source_judges):
                raise ValueError(f'Parry policy references judges without source windows: {boss_file}')
        if tuning['npc_id'] != definition['spawn']['npc_param'] or tuning.get('think_id') != definition['spawn']['think_param']:
            raise ValueError(f'Spawn/params identifiers disagree: {boss_file}')
        model = definition['spawn']['model']
        combat, spec = work / f'{model}_combat.json', work / f'{model}_params.json'
        py('ds1_combat_export.py', definition['source']['npc_param'], definition['source']['behavior_variation'], combat)
        py('ds1_params_spec.py', combat, params, spec)
        for row in read(spec)['rows']:
            key = row['param'], row['id']
            if key in ids: raise ValueError(f'Imported param id collision: {key}')
            ids.add(key); rows.append(row)
    if not rows: raise ValueError('No configured imports')
    output = work / 'params_spec.json'
    output.write_text(json.dumps({'rows':rows},indent=2))
    return output

def main():
    os.chdir(ROOT)
    work = ROOT / 'extracted/build' / f'params-{datetime.now():%Y%m%d-%H%M%S-%f}'
    work.mkdir(parents=True)
    env = {k.upper():v for k,v in os.environ.items()}; env['PYTHONIOENCODING']='utf-8'
    report = {'status':'building','steps':[]}
    def run(*args):
        result = subprocess.run([str(a) for a in args],env=env,capture_output=True,encoding='utf-8',errors='replace')
        log = f"{len(report['steps']):02}.log"
        (work/log).write_text(result.stdout+result.stderr)
        report['steps'].append({'command':[str(a) for a in args],'exit':result.returncode,'log':log})
        if result.returncode: raise RuntimeError((result.stdout+result.stderr)[-2500:])
        print(f'OK {log}',flush=True)
    try:
        spec = collect_spec(ROOT,work,lambda script,*args:run(sys.executable,Path(__file__).parent/script,*args))
        run(ROOT/'tools/NrTool/bin/out/NrTool.exe','param-check',spec)
        output = work/'regulation.bin'
        run(ROOT/'tools/NrTool/bin/out/NrTool.exe','param-build',spec,output)
        target = ROOT/'mod/regulation.bin'
        if target.exists(): shutil.copy2(target,work/'previous_regulation.bin')
        target.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(output,target)
        report['status']='built'; print(f'BUILT all imported combat params: {work}')
    except Exception as error:
        report.update(status='failed',error=str(error)); raise
    finally:
        (work/'build_report.json').write_text(json.dumps(report,indent=2))

if __name__ == '__main__': main()
