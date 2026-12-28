"""Where the data of guns and strikes is read and written: data/guns_v2 until the lead switches it live, then `--data data`.

DATA/nightwatch_ids.json, DATA/nightwatch_callins.json, DATA/weapons/*.json; LOOT = the loot numbers; ROWS = rows.json, names.json, REPORT.json.
Live: ROWS = extracted/nightwatch/data (the stream regulation.py reads), otherwise extracted/nightwatch/data_v2."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
DATA = (ROOT/(sys.argv[sys.argv.index("--data")+1] if "--data" in sys.argv else "data/guns_v2")).resolve()
LIVE = DATA == (ROOT/"data").resolve()
LOOT = DATA/("daybreak/loot.json" if LIVE else "loot.json")
ROWS = ROOT/"extracted/nightwatch"/("data" if LIVE else "data_v2")
