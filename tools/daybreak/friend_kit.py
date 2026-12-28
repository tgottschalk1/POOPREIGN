"""Lay out the folder for a friend's PC (co-op). Only on this PC's disks: it sends nothing anywhere.

    tools/.venv/Scripts/python.exe tools/daybreak/friend_kit.py E:/ForMyFriend             dry run: sizes only
    tools/.venv/Scripts/python.exe tools/daybreak/friend_kit.py E:/ForMyFriend --go        write it
    tools/.venv/Scripts/python.exe tools/daybreak/friend_kit.py --check [our folder]       size and fingerprints, to compare two PCs

--with-2d also takes mod/hollow_knight (25 GB; the 2D bosses, which are off with two players).
Large mod files are hard links on the same drive, copies on another one. Daybreak is never included: the friend downloads it."""
import argparse, hashlib, os, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from build_addon import DB, DST, ROOT, launcher_problems, link, running, write_launchers
ME3 = ROOT/"tools/me3-0.13.0"
PARTS = ("bin", "bosses", "data", "profiles", "mod")     # logs, state, terraria_worker, tools and coop are not part of the comparison
README = """POOPREIGN CO-OP - READ ME FIRST

YOU NEED
- Nightreign on Steam, version 1.3.3.
- Daybreak 2.1.9 Hotfix-1. Download it yourself; it is not in this folder.
- To be Steam friends with the other player.

SET UP (once)
1. Put this POOPREIGN folder in a short place, for example C:\\POOPREIGN. Not in the game folder.
2. Unpack Daybreak so that the folders look exactly like this:
     POOPREIGN\\PoopreignDaybreak\\Play POOPREIGN CO-OP.bat
     POOPREIGN\\Daybreak\\Daybreak 2.1.9 Hotfix-1\\mod
     POOPREIGN\\Daybreak\\Daybreak 2.1.9 Hotfix-1\\dll
   Do not change anything inside the Daybreak folder.
3. Both players run "Check files.bat" (or friend_kit.py --check) and compare the lines. They must be the same,
   except mod/hollow_knight, which may be left out on purpose. If you cannot find each other, make that the same too.

PLAY
1. Close Nightreign. Start Steam.
2. BOTH players start "Play POOPREIGN CO-OP.bat". Never use the normal Steam "Play" button for this.
3. Both go to the Roundtable Hold. Wait until the green link line of the mod shows the other player's name.
   (This only works for Steam friends.)
4. Now invite through Steam, WHILE BOTH GAMES ARE ALREADY RUNNING.
   Accepting an invite with the game closed starts the normal game without the mod, and that does not work.

IMPORTANT
- The co-op game does not use the official servers. It uses the same third-party server as Daybreak.
- If the .bat says NOT STARTED, do not try to get around it. It protects your account from the official servers.
- Do not start profiles\\coop.me3 directly. Always use the .bat.
- Never use this save in the unmodded game.

YOUR SAVE
- Co-op has its own save, PoopreignDaybreakCoop.sl2. The first start makes a new, empty one. Nothing is copied for you.
- To continue your POOPREIGN solo progress: close the game, press Windows+R, open %APPDATA%\\Nightreign and then the
  folder with the long number. Copy PoopreignDaybreak.sl2 and name the copy PoopreignDaybreakCoop.sl2.
  Do not use NR0000.sl2, the save of the unmodded game. If a co-op save is already there, back it up first.
- "Play POOPREIGN + Daybreak.bat" is the solo game. It is offline.
"""
# the same fingerprints as fingerprints() below, for a PC without Python
CHECK_PS1 = r"""$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).ProviderPath.TrimEnd('\')
$groups = @{}
foreach ($part in 'bin','bosses','data','profiles','mod') {
  if (-not (Test-Path -LiteralPath "$root\$part")) { continue }
  foreach ($f in [IO.Directory]::EnumerateFiles("$root\$part", '*', 'AllDirectories')) {
    if ($f.EndsWith('.log', 'OrdinalIgnoreCase')) { continue }
    $rel = $f.Substring($root.Length + 1).Replace('\', '/').ToLowerInvariant()
    $g = $part; if ($rel.StartsWith('mod/')) { $s = $rel.Split('/'); if ($s.Length -gt 2) { $g = 'mod/' + $s[1] } }
    if (-not $groups[$g]) { $groups[$g] = @{ size = [long]0; lines = New-Object Collections.Generic.List[string] } }
    $n = (New-Object IO.FileInfo $f).Length
    $groups[$g].size += $n; $groups[$g].lines.Add("$rel|$n")
  }
}
$names = [string[]]@($groups.Keys); [Array]::Sort($names, [StringComparer]::Ordinal)
foreach ($g in $names) {
  $l = $groups[$g].lines.ToArray(); [Array]::Sort($l, [StringComparer]::Ordinal)
  $h = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($l -join "`n"))
  '{0,-20} {1,7} files {2,15} bytes  {3}' -f $g, $l.Length, $groups[$g].size, ([BitConverter]::ToString($h).Replace('-', '').ToLower().Substring(0, 16))
}
"""
CHECK_BAT = """@echo off
echo Names and sizes of the files. Compare these lines with the other player's.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0coop\\check.ps1"
pause
"""


def files(base):
    for part in PARTS:
        for p in (base/part).rglob("*") if (base/part).exists() else []:
            if p.is_file() and p.suffix.lower() != ".log": yield p, p.relative_to(base).as_posix()


def fingerprints(base):
    """One line per folder: a hash over the sorted list "name|size". File contents are not read (tens of GB)."""
    groups = {}
    for p, rel in files(base):
        low = rel.lower(); s = low.split("/")
        groups.setdefault("mod/"+s[1] if s[0] == "mod" and len(s) > 2 else s[0], []).append((low, p.stat().st_size))
    for g in sorted(groups):
        text = "\n".join(sorted(f"{a}|{b}" for a, b in groups[g]))
        print(f"{g:<20} {len(groups[g]):>7} files {sum(b for _, b in groups[g]):>15} bytes  {hashlib.sha256(text.encode()).hexdigest()[:16]}")
    print(f"total {sum(b for v in groups.values() for _, b in v)/1e9:.2f} GB in {base}")


def same_as_daybreak(p, rel):
    q = DB/rel[4:]
    return rel.startswith("mod/") and q.is_file() and q.stat().st_size == p.stat().st_size and q.read_bytes() == p.read_bytes()


def main(target, go=False, with_2d=False, source=DST):
    top = target.resolve()/"POOPREIGN"; out = top/"PoopreignDaybreak"
    for keep in (source, ROOT, DB.parents[1]):
        if top.is_relative_to(keep.resolve()): raise SystemExit(f"choose a folder outside {keep}")
    if not (source/"mod/regulation.bin").exists(): raise SystemExit(f"no assembled addon in {source}")
    if top.exists(): raise SystemExit(f"{top} already exists: nothing is overwritten. Remove or rename it yourself first")
    take, theirs, size = [], [], {}
    for p, rel in files(source):
        if rel.startswith("profiles/") or (rel.startswith("mod/hollow_knight/") and not with_2d): continue    # profiles are written new
        if same_as_daybreak(p, rel): theirs.append(rel); continue
        take.append((p, rel)); part = "/".join(rel.split("/")[:2]) if rel.count("/") > 1 and rel.startswith("mod/") else rel.split("/")[0]
        size[part] = size.get(part, 0)+p.stat().st_size
    me3 = [p for p in ME3.rglob("*") if p.is_file() and (p.parent.name == "bin" or p.name.startswith("LICENSE"))]
    if not any(p.name == "me3.exe" for p in me3): raise SystemExit(f"no me3 in {ME3}")
    size["me3"] = sum(p.stat().st_size for p in me3); total = sum(size.values())
    for k, v in sorted(size.items(), key=lambda x: -x[1]): print(f"{v/1e6:>10.1f} MB  {k}")
    print(f"{total/1e9:.2f} GB, {len(take)+len(me3)} files", "with" if with_2d else "without", "the 2D bosses; for", top)
    print("longest path inside PoopreignDaybreak:", max(len(r) for _, r in take), "characters (Windows allows about 259 in all)")
    if theirs: print(len(theirs), "files are identical to Daybreak's and stay out:", theirs[:8])
    drive = next(q for q in (top, *top.parents) if q.exists()); same = os.stat(drive).st_dev == os.stat(source).st_dev
    need = sum(v for k, v in size.items() if not (same and k.startswith("mod"))); free = shutil.disk_usage(drive).free
    print(f"{'hard links for mod (same drive)' if same else 'copies (other drive)'}: needs {need/1e9:.2f} GB, free {free/1e9:.1f} GB")
    if not go: print("DRY RUN: nothing written. Add --go to write it."); return
    if running(): raise SystemExit("Nightreign is running: close it first")
    if need > free: raise SystemExit("not enough free space")
    for p, rel in take:
        t = out/rel
        if rel.startswith("mod/"): link(p, t)
        else: t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t)     # small files the mod may rewrite: real copies
    for p in me3:
        t = out/"me3"/p.relative_to(ME3); t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t)
    for d in ("logs", "state"): (out/d).mkdir(exist_ok=True)
    write_launchers(out)
    for name, text in (("Check files.bat", CHECK_BAT), ("coop/check.ps1", CHECK_PS1)): (out/name).write_bytes(text.replace("\n", "\r\n").encode())
    (top/"READ ME FIRST.txt").write_bytes(README.replace("\n", "\r\n").encode())
    if bad := launcher_problems(out): raise SystemExit(f"launcher problems: {bad}")
    print("written:", top)


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("target", nargs="?", type=Path); a.add_argument("--go", action="store_true"); a.add_argument("--with-2d", action="store_true"); a.add_argument("--check", action="store_true")
    a = a.parse_args()
    if a.check: fingerprints((a.target or DST).resolve())
    elif not a.target: raise SystemExit("give a target folder (see --help)")
    else: main(a.target, a.go, a.with_2d)
