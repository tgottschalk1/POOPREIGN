"""DARK SOULS II AI scripts (/ezstate/aiNNNNNN.esd, EzState) -> readable text, through soulstruct's DS2 ChrESD reader.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_esd.py c3180 [...]     -> extracted/ds2/src/<chr>/ai/<script>.esp.txt

DS2's condition / command functions are unnamed in soulstruct (Test CHR_7001, Command_chr_1_5204, ...); their roles
are worked out in tools/ds2/ds2_ai.py from how the scripts use them.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import SRC  # noqa: E402
from soulstruct.base.ezstate.esd.esd_type import ESDType  # noqa: E402
from soulstruct.base.ezstate.esd import command as _command, condition as _condition, ezl_parser  # noqa: E402
from soulstruct.darksouls2.ezstate.esd import ChrESD  # noqa: E402

# soulstruct slices bytearray expressions into bytearray keys its operator tables cannot hash: decompile from bytes.
_decompile = ezl_parser.decompile
ezl_parser.decompile = _command.decompile = _condition.decompile = lambda seq, *a, **k: _decompile(bytes(seq), *a, **k)


def load(path):
    return ChrESD.from_path(path)


def dump(path, out):
    esd = load(path)
    lines = []
    for machine, states in sorted(esd.state_machines.items()):
        lines.append(f"\n######## state machine {machine}")
        for _, state in sorted(states.items()):
            lines.append(state.to_esp(ESDType.CHR))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text("\n".join(lines), encoding="utf-8")
    return esd


if __name__ == "__main__":
    for chr_id in sys.argv[1:]:
        for esd in sorted((SRC / chr_id / "files").glob("ai*.esd")):
            try:
                e = dump(esd, SRC / chr_id / "ai" / (esd.stem + ".esp.txt"))
                print(chr_id, esd.name, len(e.state_machines), "state machines")
            except Exception as error:  # reported, the other scripts still dump
                print(chr_id, esd.name, "FAILED", type(error).__name__, str(error)[:160])
