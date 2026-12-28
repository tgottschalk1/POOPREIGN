"""Assemble POOPREIGN, a stand-alone mod for the untouched game (docs/SOLO_CONTRACT.md), in POOPREIGN_DST.

    POOPREIGN_DST=<folder> tools/.venv/Scripts/python.exe tools/streams/build_addon.py [--proof] [--skip-regulation]

Model, sound and effect files of ours are hard links to the main package (no extra disk space); files that the game has
too (maps, events, texts, menus, player) come merged from the streams. One me3 package, always offline."""
import argparse, json, os, re, shutil, subprocess, sys, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/streams"))
DB = Path("C:/GameMashups/PoopreignSolo_base/mod")           # files of the untouched game
DST = Path(os.environ.get("POOPREIGN_DST", "C:/GameMashups/PoopreignSolo"))   # test builds: C:/GameMashups/PoopreignSoloTest
DLL = ROOT/"build_hk/RelWithDebInfo/NightreignBossLab.dll"   # this tree's build; bin/ is not touched
# folders whose files are ours alone or only come merged from a stream
STREAM_ONLY = ("map/", "event/", "msg/", "material/", "parts/", "regulation.bin", "chr/c0000", "action/eventnameid", "action/statenameid")
DATA_SKIP = ("poopreign/", "regulation", "lab_regulation_rows.json", "msg_extra", "reference")
STREAMS = ("chr", "weapons", "encounters", "mhw", "hk", "balance", "invasions", "lotf", "loop", "items", "ror2", "terraria", "finales")
RENAME = {"base_damage.json": "run_damage.json"}         # names the DLL looks for
KEYS = {"base_raid": "run_raid", "streams": "run"}      # JSON keys the DLL looks for
VALUES = {("mode", "base_addon"): "endless_run", ("from", "streams"): "game"}   # labels of the build scripts, the DLL reads none of them
FOREIGN = re.compile(r"streams", re.I)


def link(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try: os.link(src, dst)
    except OSError: shutil.copy2(src, dst)


def running():
    """Is a game running from DST? Its files must not be replaced then. A game whose package cannot be told counts as ours."""
    ask = "Get-CimInstance Win32_Process | Where-Object { $_.Name -in 'nightreign.exe','me3.exe' } | ForEach-Object { $_.Name + '|' + $_.CommandLine }"
    out = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True, check=True).stdout.lower().splitlines()
    if not any(x.startswith("nightreign.exe|") for x in out): return False
    used = [m[1].replace("/", "\\") for x in out if x.startswith("me3.exe|") for m in [re.search(r'-p\s+"?([^"]+\.me3)', x)] if m]
    if used and not any(Path(u).resolve().is_relative_to(Path(str(DST).lower()).resolve()) or str(DST.resolve()).lower()+"\\" in u for u in used):
        print("a game is running from another package, not touched:", used); return False
    return True


# --- launcher: one profile, one .bat, always offline
def profile_text(savefile):
    return f"""# POOPREIGN. Offline only, with its own save file. Never set start_online to true: a changed game does not belong on the official servers.
profileVersion = "v1"
savefile = "{savefile}"
start_online = false
disable_arxan = true

[[supports]]
game = "nightreign"

[[natives]]
path = '..\\bin\\NightreignBossLab.dll'

[[packages]]
id = "poopreign"
path = '..\\mod'
"""


BAT_NAME, PROFILE = "Play POOPREIGN.bat", "bosslab.me3"
SOLO_BAT = r"""@echo off
rem POOPREIGN: offline, with its own save file. Needs Mod Engine 3 (me3), either in the folder me3 beside this file or installed.
setlocal
set "ROOT=%~dp0"
set "ME3=%ROOT%me3\bin\me3.exe"
if not exist "%ME3%" set "ME3=%LOCALAPPDATA%\garyttierney\me3\bin\me3.exe"
if not exist "%ME3%" for %%I in (me3.exe) do set "ME3=%%~$PATH:I"
if not defined ME3 (echo Mod Engine 3 is missing: put it into the folder me3 beside this file or install it. & pause & exit /b 1)
if not exist "%ME3%" (echo Mod Engine 3 is missing: put it into the folder me3 beside this file or install it. & pause & exit /b 1)
tasklist | find /i "nightreign.exe" >nul && (echo Nightreign is already running. Close it first. & pause & exit /b 1)
set "BOSSLAB_PAD_READER=%ROOT%bin\ArenaPadReader.exe"
if exist "%BOSSLAB_PAD_READER%" powershell -NoProfile -Command "Start-Process -FilePath $env:BOSSLAB_PAD_READER -ArgumentList '--watch' -WindowStyle Hidden"
"%ME3%" --crash-reporting false --profile-dir "%ROOT%profiles" launch -g nightreign -p "%ROOT%profiles\bosslab.me3"
if errorlevel 1 pause
"""


def write_launchers(dst, savefile="PoopreignSolo.sl2"):
    dst = Path(dst); (dst/"profiles").mkdir(parents=True, exist_ok=True)
    (dst/"profiles"/PROFILE).write_text(profile_text(savefile), encoding="utf8", newline="\n")
    (dst/BAT_NAME).write_bytes(SOLO_BAT.replace("\n", "\r\n").encode())


def launcher_problems(dst):
    """One offline profile with our DLL and our package, nothing else. Used by check_addon.py."""
    dst = Path(dst); bad = []; found = sorted(f.name for f in (dst/"profiles").glob("*.me3"))
    if found != [PROFILE]: bad.append(("launcher", "profiles", found))
    for f in (dst/"profiles").glob("*.me3"):
        t = tomllib.loads(f.read_text(encoding="utf8"))
        if t.get("start_online") is not False: bad.append(("launcher", f.name, "MUST BE OFFLINE"))
        if not re.fullmatch(r"Poopreign\w*\.sl2", t.get("savefile", "")) or t["savefile"] == "PoopreignBase.sl2": bad.append(("launcher", f.name, "save file", t.get("savefile")))
        for kind, want in (("natives", ["bin/NightreignBossLab.dll"]), ("packages", ["mod"])):
            paths = [(dst/"profiles"/x["path"].replace("\\", "/")).resolve() for x in t.get(kind, [])]
            if paths != [(dst/w).resolve() for w in want]: bad.append(("launcher", f.name, kind, [str(x) for x in paths]))
            bad += [("launcher", f.name, "missing", str(x)) for x in paths if not x.exists()]
    if not (dst/BAT_NAME).exists() or (dst/BAT_NAME).read_bytes() != SOLO_BAT.replace("\n", "\r\n").encode(): bad.append(("launcher", BAT_NAME, "missing or not the generated text"))
    fine = {BAT_NAME} | ({"launch_test.bat"} if dst.name.endswith("Test") else set())   # the lead's test starter: same profile
    test = dst/"launch_test.bat"
    if test.exists() and "launch_test.bat" in fine and re.findall(r'-p "([^"]+)"', test.read_text(encoding="utf8")) != [r"%ROOT%profiles\bosslab.me3"]: bad.append(("launcher", "launch_test.bat", "another profile"))
    # only our own folders: tools/ of a test package is a junction
    found = [*dst.glob("*.bat"), *dst.glob("coop"), *dst.glob("*redirector*"), *(f for d in ("bin", "profiles", "mod") for f in (dst/d).rglob("*redirector*"))]
    bad += [("launcher", "not allowed here", str(f.relative_to(dst))) for f in found if f.name not in fine]
    return bad


# --- registry: what can be spawned, from the sources, so that finales_stream.py does not need an assembled package
def stream_dirs(enc="encounters"): return [ROOT/"extracted/streams"/(enc if s == "encounters" else s) for s in STREAMS]
def read(p): return json.loads(Path(p).read_text(encoding="utf8"))


def remap():
    f = ROOT/"extracted/streams/chr/remap.json"
    return read(f) if f.exists() else {}


def catalog():
    """data/enemies.json with the renumbered characters, raids, Lords of the Fallen."""
    drop = {r["id"] for r in read(ROOT/"data/streams/content.json")["drop"]}; moved = remap(); cat = read(ROOT/"data/enemies.json")
    keep = [e for e in cat["entries"] if e["id"] not in drop]
    path = ROOT/"extracted/streams/ror2/raids.json"; raids = read(path) if path.exists() else {}; ready = read(ROOT/"data/streams/ready_overrides.json")
    for e in keep:   # characters that had to move to other numbers
        if e["id"] in raids: e["status"] = raids[e["id"]]["status"]
        if e["id"] in ready["ids"]: e["status"] = ready["status"]
        if e.get("origin") == "import" and e.get("model") in moved.get("models", {}): e["model"] = moved["models"][e["model"]]
        if e["id"] in moved.get("catalog_spawn", []): e["spawn"] = {**e.get("spawn", {}), **moved["spawn"][e["id"]]}
    for f in (ROOT/"extracted/streams/invasions/catalog.json", ROOT/"extracted/streams/lotf/catalog.json"):   # Dropship (new) and Gunship (rebuilt); Lords of the Fallen
        if not f.exists(): continue
        more = read(f)["entries"]; keep = [e for e in keep if e["id"] not in {m["id"] for m in more}]+more
    cat["entries"] = keep
    return cat


def leftovers():
    """Definitions in the chr stream for a renumbered model that the current remap no longer makes: its script never deletes old output."""
    base = ROOT/"extracted/streams/chr/root"; now = set(remap().get("models", {}).values()); out = set()
    for f in base.rglob("boss.json"):
        m = re.search(r'"model"\s*:\s*"(c\d{4})"', f.read_text(encoding="utf-8-sig"))
        if m and m[1] not in now: out.add(f)
    return out


def source(rel, enc="encounters"):
    """Where the package's <rel> comes from: the last stream that has it, else this tree."""
    old = leftovers()
    return next((s/"root"/rel for s in reversed(stream_dirs(enc)) if (s/"root"/rel).exists() and s/"root"/rel not in old), ROOT/rel)


def own_words(dst):
    """Renames the files and keys the DLL knows by a new name; returns every shipped text that still names the other mod."""
    bad = []
    for old, new in RENAME.items():
        for f in list((dst/"data").rglob(old)): f.replace(f.with_name(new))
    def walk(x):
        if isinstance(x, dict): return {KEYS.get(k, k): VALUES.get((k, v), v) if isinstance(v, str) else walk(v) for k, v in x.items() if not (k in ("comment", "_comment", "generated_by", "tool", "notes") and isinstance(v, str) and FOREIGN.search(v))}
        return [walk(v) for v in x] if isinstance(x, list) else x
    for d in ("data", "bosses", "profiles"):
        for f in (dst/d).rglob("*"):
            if not f.is_file() or f.suffix.lower() not in (".json", ".txt", ".md", ".js", ".me3", ".ini"): continue
            text = f.read_text(encoding="utf-8-sig", errors="replace")
            if not FOREIGN.search(text): continue
            if f.suffix == ".json":
                try: text = json.dumps(walk(json.loads(text)), indent=1, ensure_ascii=False)
                except ValueError: pass
                else: f.unlink(); f.write_text(text+"\n", encoding="utf8", newline="\n")   # unlink first: never write through a hard link
            if m := FOREIGN.search(text): bad.append((str(f.relative_to(dst)), text[max(0, m.start()-60):m.end()+40].replace("\n", " ")))
    return bad


def main(proof=False, skip_regulation=False):
    if running(): raise SystemExit("Nightreign is running: close it before assembling the addon")
    enc = "encounters/proof" if proof else "encounters"
    if not skip_regulation:
        import regulation
        regulation.main(encounters=enc)
    content = json.loads((ROOT/"data/streams/content.json").read_text(encoding="utf8"))
    drop_models = set(content["drop_models"])
    moved = set(remap().get("models", {}))
    streams = stream_dirs(enc)
    theirs = {p.relative_to(DB).as_posix().lower() for p in DB.rglob("*") if p.is_file()}
    for d in ("bin", "data", "bosses", "mod", "profiles"):
        if (DST/d).exists(): shutil.rmtree(DST/d)       # generated folders only; logs and state stay
    for d in ("logs", "state"): (DST/d).mkdir(parents=True, exist_ok=True)
    # --- mod
    n = dict(linked=0, stream=0, skipped_game=[], skipped_dropped=0)
    for p in (ROOT/"mod").rglob("*"):
        if not p.is_file(): continue
        rel = p.relative_to(ROOT/"mod").as_posix(); low = rel.lower()
        if low.startswith(STREAM_ONLY) or (low.startswith("menu/") and "/bosslab/" not in low): continue
        m = re.search(r"c\d{4}", p.name) if low.startswith(("chr/", "action/", "sfx/")) else None
        if m and (m[0] in drop_models or m[0] in moved): n["skipped_dropped"] += 1; continue
        if low in theirs: n["skipped_game"].append(rel); continue
        link(p, DST/"mod"/rel); n["linked"] += 1
    owner = {}
    for s in streams:
        for p in (s/"files").rglob("*") if (s/"files").exists() else []:
            if not p.is_file(): continue
            rel = p.relative_to(s/"files").as_posix()
            if rel.lower() in owner: raise SystemExit(f"{rel} produced by both {owner[rel.lower()]} and {s.name}")
            owner[rel.lower()] = s.name; t = DST/"mod"/rel
            if t.exists(): t.unlink()
            t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t); n["stream"] += 1   # copies: a stream may be rewriting its output
    shutil.copy2(ROOT/"extracted/streams/lead/regulation.bin", DST/"mod/regulation.bin")
    # --- data / bosses
    for p in (ROOT/"data").rglob("*"):
        rel = p.relative_to(ROOT/"data").as_posix()
        if p.is_file() and not rel.startswith(DATA_SKIP) and not rel.startswith("streams/"):
            (DST/"data"/rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, DST/"data"/rel)
    shutil.copytree(ROOT/"bosses", DST/"bosses")
    for p in (ROOT/"extracted/codex/models").glob("*.pmdl"): link(p, DST/"data/codex/models"/p.name)   # the codex menu's models (tools/codex/models.py)
    (DST/"data/poopreign/pools").mkdir(parents=True, exist_ok=True)
    cfg = {"comment": "The endless run (roguelike.json) and invasions (invasions_active.json) have their own switches; the standalone loop is off.", "enabled": False,
           "native_tracking": True, "leveling": {"attribute_cap": 127}}
    (DST/"data/poopreign/config.json").write_text(json.dumps(cfg, indent=1))
    shutil.copy2(ROOT/"data/poopreign/music_status.json", DST/"data/poopreign/music_status.json")   # which boss plays which file in mod/music: DATA_SKIP left it out, every imported boss was silent (found 2026-12-27)
    old = leftovers()
    if old: print("ignored, left over from an earlier numbering:", sorted(f.parent.name for f in old))
    for s in streams:   # changed boss.json / data files / native manifest
        for p in (s/"root").rglob("*") if (s/"root").exists() else []:
            if p.is_file() and p not in old and not (s.name == "balance" and "TUNG" in p.parts):   # owner: TUNG's jumpscare kill is "just perfect", keep it
                t = DST/p.relative_to(s/"root"); t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t)
    cat = catalog()
    (DST/"data/enemies.json").write_text(json.dumps(cat, indent=1, ensure_ascii=False), encoding="utf8")
    # the game's own bosses, so that no invasion starts on top of one (raid_runtime.cpp NearBoss); only the boss roles: the rest belongs to the standalone loop
    vanilla = json.loads((ROOT/"data/poopreign/npc_roles.json").read_text(encoding="utf8"))
    roles = {k: dict(vanilla[k]) for k in ("field_boss", "night_boss", "nightlord")}
    (DST/"data/poopreign/npc_roles.json").write_text(json.dumps(roles, indent=1, ensure_ascii=False), encoding="utf8")
    for f in ("ds2_grabs.json", "ds3_grabs.json", "er_grabs.json"):   # build notes with folder names of this PC: not for the friend's copy
        j = json.loads((DST/"data"/f).read_text(encoding="utf8")); j.pop("work", None); j.pop("backup", None)
        (DST/"data"/f).unlink(); (DST/"data"/f).write_text(json.dumps(j, indent=1, ensure_ascii=False), encoding="utf8")
    # --- program and launcher
    (DST/"bin").mkdir()
    for f in ("NightreignBossLab.dll", "ArenaPadReader.exe"): shutil.copy2(DLL if f.endswith(".dll") else ROOT/"bin"/f, DST/"bin"/f)
    for f in (ROOT/"tools/me3-0.13.0").rglob("*"):   # Mod Engine 3 with its licences: the .bat looks here first
        rel = f.relative_to(ROOT/"tools/me3-0.13.0")
        if f.is_file() and (rel.parts[0] == "bin" or rel.name.startswith("LICENSE")): (DST/"me3"/rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(f, DST/"me3"/rel)
    write_launchers(DST)
    if words := own_words(DST): raise SystemExit("shipped texts name another mod:\n"+"\n".join(f"  {a}: {b}" for a, b in words[:40]))
    lost = [x for x in n["skipped_game"] if x.lower() not in owner]
    print("linked", n["linked"], "stream files", n["stream"], "dropped/moved files", n["skipped_dropped"], "| game files left out, no stream has them:", len(lost), lost[:12])
    print("catalog", len(cat["entries"]), "entries;", "chr remap" if moved else "no chr remap yet")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--proof", action="store_true"); p.add_argument("--skip-regulation", action="store_true")
    a = p.parse_args(); subprocess.run([sys.executable, str(Path(__file__).with_name("death_marks.py"))], check=True); main(a.proof, a.skip_regulation)
