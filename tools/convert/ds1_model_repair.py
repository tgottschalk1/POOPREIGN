"""Restore source DS1 skin indices and alpha cutouts in a staged NR binder.

source.chrbnd donor.chrbnd staged.chrbnd work-directory
The source conversion is recomputed before its byte-sized indices are written.
Existing dummy (including death mist) and geometry edits are retained. Source
alpha-blended Edge materials use native cutouts; soft blending is not ported.
"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / 'extracted/ds1_owner_test_20261208/model_tool/ModelRepair.exe'


def main(source, donor, binder, work):
    binder, work = Path(binder).resolve(), Path(work).resolve()
    for path in (binder, work):
        if not path.is_relative_to(ROOT / 'extracted'):
            raise ValueError('DS1 model repair only writes under extracted/')
    work.mkdir(parents=True, exist_ok=True)
    subprocess.run(['dotnet', 'build', str(ROOT / 'tools/ds1/ModelRepair/ModelRepair.csproj'),
                    '-c', 'Release', '-o', str(TOOL.parent), '--no-restore'], cwd=ROOT, check=True,
                   capture_output=True)
    flver, report = work / 'repaired.flver', work / 'skin_indices.json'
    subprocess.run([str(TOOL), str(source), str(donor), str(flver), str(report), str(binder)], cwd=ROOT, check=True)
    subprocess.run([str(ROOT / 'tools/NrTool/bin/out/NrTool.exe'), 'binder-replace', str(binder), '200', str(flver)],
                   cwd=ROOT, check=True)
    # The DS1-only staging hook is also used by future full character builds.
    # Source materials supply the blend mode; names alone are not sufficient.
    source = Path(source).resolve()
    visual_flver = work / 'visuals.flver'
    subprocess.run([str(TOOL), '--visuals', str(source), str(binder),
                    str(binder.with_name(binder.name.replace('.chrbnd.dcx', '_h.texbnd.dcx'))),
                    str(source.parent.parent / 'mtd/Mtd.mtdbnd.dcx'), str(work / 'visuals.json'), str(visual_flver)],
                   cwd=ROOT, check=True)
    subprocess.run([str(ROOT / 'tools/NrTool/bin/out/NrTool.exe'), 'binder-replace', str(binder), '200', str(visual_flver)],
                   cwd=ROOT, check=True)
    return report


if __name__ == '__main__':
    main(*sys.argv[1:])
