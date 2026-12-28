"""Extract a battle goal's Lua bytecode from the user's DSR installation (read-only).

    python ds1_ai_export.py <DSR installation> <battle goal id> <output.lua>

No Taurus or map ids are built into this exporter. The listing is produced separately by lua50_dis.py;
runtime decision tables remain curated per boss, rather than claiming automatic Lua-to-Nightreign translation.
"""
from pathlib import Path
import sys
from soulstruct.containers import Binder


def export_named(installation, name, output):
    if Path(name).name != name or not name.endswith('.lua') or '/' in name or '\\' in name:
        raise ValueError('Source script must be a Lua basename')
    matches = []
    for path in sorted((Path(installation) / "script").glob("*.luabnd.dcx")):
        binder = Binder.from_path(path)
        for entry in binder.entries:
            if entry.name.replace(chr(92), "/").split("/")[-1] == name:
                matches.append((path, entry.data))
    if not matches: raise FileNotFoundError(f"No {name} in {installation}/script")
    if any(data != matches[0][1] for _, data in matches):
        raise ValueError(f"Script {name} has differing map variants; choose a source variant explicitly")
    Path(output).write_bytes(matches[0][1])
    print(f"{name}: {len(matches[0][1])} bytes, {len(matches)} identical copies, source {matches[0][0]}")


def main(installation, goal, output):
    name = goal if str(goal).endswith('.lua') else f"{int(goal):06}_battle.lua"
    export_named(installation, name, output)


if __name__ == "__main__": main(*sys.argv[1:4])
