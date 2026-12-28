"""Private NrTool build for the weapons stream (the shared tools/NrTool and its exe stay untouched).

Its hk-dump prints lists in full: the shared one stops after 24 elements, which hid most clips of a player selector from the checks.

the base build player graph has several selectors with the same name, which nr-receiver-graph's own before/after check does
not expect. The copy keys that check by name + occurrence; what the command writes is unchanged."""
import re
import shutil
import subprocess

from weapons_common import ROOT, WORK

SRC, DIR = ROOT / "tools/NrTool", WORK / "NrTool"
EXE = DIR / "out/NrTool.exe"


def exe():
    if EXE.exists() and "Take(1000000)" in (DIR / "HkDump.cs").read_text(encoding="utf-8"):
        return EXE
    DIR.mkdir(parents=True, exist_ok=True)
    for p in [*SRC.glob("*.cs"), SRC / "NrTool.csproj"]:
        shutil.copy2(p, DIR / p.name)
    f = DIR / "NrReceiverGraph.cs"
    s = f.read_text(encoding="utf-8")
    pat = r"\.OfType<CustomManualSelectorGenerator>\(\)\.ToDictionary\(c => c\.m_name \?\? throw new InvalidDataException\(\"Unnamed player slot\"\), Signature\)"
    s, n = re.subn(pat, ".OfType<CustomManualSelectorGenerator>().GroupBy(c => c.m_name ?? throw new InvalidDataException(\"Unnamed player slot\"))"
                        ".SelectMany(g => g.Select((c, i) => (key: $\"{g.Key}#{i}\", c))).ToDictionary(x => x.key, x => Signature(x.c))", s)
    if n != 2:
        raise SystemExit("NrReceiverGraph.cs changed: update weapons_tool.py")
    f.write_text(s, encoding="utf-8")
    f = DIR / "NrGraphEvents.cs"  # the dump: the base build graph also repeats state ids inside one state machine
    s = f.read_text(encoding="utf-8")
    old = ".ToDictionary(s => s!.m_stateId, s => s!.m_name)"
    if old not in s:
        raise SystemExit("NrGraphEvents.cs changed: update weapons_tool.py")
    f.write_text(s.replace(old, ".GroupBy(s => s!.m_stateId).ToDictionary(g => g.Key, g => string.Join('/', g.Select(s => s!.m_name)))"), encoding="utf-8")
    f = DIR / "HkDump.cs"
    s = f.read_text(encoding="utf-8")
    if "items.Take(24)" not in s or "items.Count > 24" not in s:
        raise SystemExit("HkDump.cs changed: update weapons_tool.py")
    f.write_text(s.replace("items.Take(24)", "items.Take(1000000)").replace("items.Count > 24", "items.Count > 1000000"), encoding="utf-8")
    proj = DIR / "NrTool.csproj"
    proj.write_text(proj.read_text(encoding="utf-8").replace("$(MSBuildThisFileDirectory)..\\smithbox\\", f"{ROOT}\\tools\\smithbox\\"), encoding="utf-8")
    r = subprocess.run(["dotnet", "build", "-c", "Release", "-o", str(EXE.parent)], cwd=DIR, capture_output=True, text=True)
    if r.returncode or not EXE.exists():
        raise SystemExit(r.stdout[-2500:])
    return EXE


if __name__ == "__main__":
    print(exe())
