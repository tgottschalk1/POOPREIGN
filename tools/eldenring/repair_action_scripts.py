"""Install private original shared HKS, then bind owned ER character projects.

Character numeric graphs and original common animation identities are retained.
Original script bytes are copied from the owner's source files without recompiling.
Nightreign's shared scripts are never replaced. Runtime compatibility is unverified.
"""
import argparse
from datetime import datetime
from pathlib import Path
import shutil

from archive import Archive
from havok import action_script_map
from install_bosslab import closed
from repair_binder_layout import atomic, sha
from repair_params import ROOT, OUT, WORK, read, write
from repair_resource_names import main as repair_projects


def main(install=False):
    if install:
        closed()
    archive=Archive('C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game',
                    'nightreign.exe',ROOT / 'extracted/eldenring/native_headers')
    receipt_path=OUT / 'installed_partial.json'
    owned=read(receipt_path)
    backup=WORK / ('action-scripts-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    shutil.copy2(receipt_path,backup / receipt_path.name)
    receipt=dict(state='preparing',files=[],native_shared_scripts_replaced=False,runtime_compatibility_verified=False)
    planned=[]
    for source,private in action_script_map().items():
        relative='mod/action/script/'+private
        raw=(ROOT / 'extracted/eldenring/source/files/action/script' / source).read_bytes()
        native=archive.read('/action/script/'+source)
        if archive.has('/action/script/'+private):
            raise RuntimeError('Private HKS name collides with a native resource')
        target=ROOT / relative
        if target.exists() and sha(target.read_bytes())!=owned['files'].get(relative):
            raise RuntimeError('Private HKS destination has another owner')
        receipt['files'].append(dict(path=relative,source=source,source_sha256=sha(raw),
            native_shared_sha256=sha(native),source_differs_from_native=raw!=native,
            previous=sha(target.read_bytes()) if target.exists() else None))
        planned.append((relative,raw))
    write(backup / 'receipt.json',receipt)
    for relative,raw in planned:
        staged=OUT / 'package' / relative.removeprefix('mod/')
        staged.parent.mkdir(parents=True,exist_ok=True)
        if staged.exists():
            copy=backup / 'package' / relative.removeprefix('mod/')
            copy.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(staged,copy)
        atomic(staged,raw)
        if install:
            closed()
            target=ROOT / relative
            if target.exists():
                if sha(target.read_bytes())!=owned['files'].get(relative):
                    raise RuntimeError('Concurrent HKS edit')
                copy=backup / relative
                copy.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(target,copy)
            atomic(target,raw)
            owned['files'][relative]=sha(raw)
            write(receipt_path,owned)
    repair_projects(install)
    receipt.update(state='installed_runtime_unverified' if install else 'staged',projects_receipt='extracted/eldenring/integration/resource_names_repair.json')
    write(backup / 'receipt.json',receipt)
    write(WORK / 'action_script_repair.json',receipt)
    print(f"{receipt['state']}: two private original shared HKS scripts; native shared scripts preserved")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--install',action='store_true')
    main(parser.parse_args().install)
