"""DARK SOULS III sources (read-only) -> the loose mirror and JSON params under ignored extracted/ds3/.

    tools/.venv/Scripts/python.exe tools/ds3/ds3_source.py mirror          # maps, AI, text, regulation, materials
    tools/.venv/Scripts/python.exe tools/ds3/ds3_source.py params          # source-param-export of the tables read
    tools/.venv/Scripts/python.exe tools/ds3/ds3_source.py chr c5110 ...   # one character's archives + sound banks
    tools/.venv/Scripts/python.exe tools/ds3/ds3_source.py sfx             # every effect binder (large: ~650 MB)

Nothing is written outside extracted/ds3; the Steam folder is only read.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ds3_common import DS3, MIRROR, PARAMS, fetch, listing, nrtool  # noqa: E402

TABLES = ("NpcParam", "NpcThinkParam", "BehaviorParam", "AtkParam_Npc", "Bullet", "SpEffectParam", "SpEffectVfxParam",
          "ThrowParam", "PhantomParam", "BehaviorParam_PC", "AtkParam_Pc")
MIRRORED = (r"^/map/mapstudio/m\d\d_\d\d_00_00\.msb\.dcx$", r"^/script/m\d\d_\d\d_00_00\.luabnd\.dcx$",
            r"^/script/aicommon\.luabnd\.dcx$", r"^/msg/engus/(item|menu)\w*\.msgbnd\.dcx$", r"^/mtd/allmaterialbnd\.mtdbnd\.dcx$",
            r"^/event/m\d\d_\d\d_00_00\.emevd\.dcx$", r"^/parts/common_body\.tpf\.dcx$")


def mirror():
    for pattern in MIRRORED:
        for vfs in listing(pattern):
            fetch(vfs)
    gameparam = MIRROR / "param/gameparam/gameparam.parambnd.dcx"
    if not gameparam.exists():
        gameparam.parent.mkdir(parents=True, exist_ok=True)
        nrtool("ds3-gameparam", DS3 / "Data0.bdt", gameparam)
    print(f"mirror -> {MIRROR}")


def params():
    binder = MIRROR / "param/gameparam/gameparam.parambnd.dcx"
    PARAMS.mkdir(parents=True, exist_ok=True)
    for name in TABLES:
        try:
            nrtool("source-param-export", binder, "DS3", name, ".*", PARAMS / f"{name}.json", log=PARAMS / f"{name}.log")
            print("exported", name)
        except RuntimeError as ex:
            print(f"WARNING {name}: {ex}")


def character(chr_id):
    """chrbnd / anibnd / texbnd / behbnd / hks / FMOD banks of one character (whatever exists)."""
    got = []
    for vfs in listing(rf"^/chr/{chr_id}\.(chrbnd|anibnd|texbnd|behbnd)\.dcx$|^/action/script/{chr_id}\.hks$"
                       rf"|^/sound/fdp_{chr_id}\.(fev|fsb|itl)$"):
        got.append(fetch(vfs))
    return got


def sfx():
    for vfs in listing(r"^/sfx/frpg_sfxbnd_\w+\.ffxbnd\.dcx$"):
        fetch(vfs)
        print("sfx", vfs)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["mirror", "params", "chr", "sfx"])
    p.add_argument("ids", nargs="*")
    a = p.parse_args()
    if a.command == "mirror":
        mirror()
    elif a.command == "params":
        params()
    elif a.command == "sfx":
        sfx()
    else:
        for c in a.ids:
            print(c, [x.name for x in character(c)])


if __name__ == "__main__":
    main()
