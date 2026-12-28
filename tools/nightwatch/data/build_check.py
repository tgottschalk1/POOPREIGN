"""Whole regulation with the guns and strikes of a data folder that is not live yet, built somewhere else.

    tools/.venv/Scripts/python.exe tools/nightwatch/data/build_check.py --out <scratch folder> [--data data]     # default: data/guns_v2
    then: tools/.venv/Scripts/python.exe tools/daybreak/loot_check.py <scratch folder> --data data/guns_v2
Same steps as tools/daybreak/regulation.py; only the stream of guns and strikes and the loot numbers come from the other folder."""
import os, sys
from pathlib import Path
import place
sys.path.insert(0, str(place.ROOT/"tools/daybreak"))
import loot_imports, regulation as R  # noqa: E402
if __name__ == "__main__":
    out = Path(sys.argv[sys.argv.index("--out")+1]).resolve()
    if any(x in out.as_posix() for x in ("GameMashups/Poopreign", "extracted/daybreak")): raise SystemExit("use a scratch folder")
    out.mkdir(parents=True, exist_ok=True); loot_imports.use(place.DATA)
    ours = os.path.relpath(place.ROWS, place.ROOT/"extracted/daybreak").replace(os.sep, "/")
    R.main(streams=tuple(ours if s == "../nightwatch/data" else s for s in R.STREAMS), OUT=out)
