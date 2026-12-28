"""Assemble POOPREIGN as a Daybreak addon in C:/GameMashups/PoopreignDaybreak (docs/DAYBREAK_ADDON_CONTRACT.md).

    tools/.venv/Scripts/python.exe tools/daybreak/build_addon.py [--proof] [--skip-regulation]

Game files of ours are hard links to the standalone package (no extra disk space); merged files come from the streams.
Daybreak is loaded from its own folder and never changed."""
import argparse, json, os, re, shutil, subprocess, sys, tomllib
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"tools/daybreak"))
DB = Path("C:/GameMashups/Daybreak/Daybreak 2.1.9 Hotfix-1/mod")
DBROOT = "..\\..\\Daybreak\\Daybreak 2.1.9 Hotfix-1"
DST = Path(os.environ.get("POOPREIGN_DST", "C:/GameMashups/PoopreignDaybreak"))   # test builds: C:/GameMashups/PoopreignTest
DLL = ROOT/"build_hk/RelWithDebInfo/NightreignBossLab.dll"   # addon build; the standalone bin/ is not touched
LAB = Path("C:/GameMashups/DaybreakLab/data/enemies.json")
# folders whose files are ours alone or only come merged from a stream
STREAM_ONLY = ("map/", "event/", "msg/", "material/", "parts/", "regulation.bin", "chr/c0000", "action/eventnameid", "action/statenameid")
DATA_SKIP = ("poopreign/", "regulation", "lab_regulation_rows.json", "msg_extra", "reference")


def link(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    try: os.link(src, dst)
    except OSError: shutil.copy2(src, dst)


def running():
    return "nightreign.exe" in subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe"], capture_output=True, text=True).stdout.lower()

# --- launchers: solo (offline) and co-op (online, only through Daybreak's server redirector)
def profile_text(savefile, head, online):
    redirector = "[[natives]]\npath = '..\\coop\\cl_server_redirector.dll'\nload_early = true\n\n" if online else ""
    return f"""{head}
profileVersion = "v1"
savefile = "{savefile}"
start_online = {str(online).lower()}
disable_arxan = true

[[supports]]
game = "nightreign"

{redirector}[[natives]]
path = '{DBROOT}\\dll\\custom_drop_fxrs.dll'
load_early = true

[[natives]]
path = '{DBROOT}\\dll\\unlock_wwise_states_nr.dll'
load_early = true

[[natives]]
path = '..\\bin\\NightreignBossLab.dll'

[[packages]]
id = "daybreak"
path = '{DBROOT}\\mod'

[[packages]]
id = "poopreign"
path = '..\\mod'
load_after = [{{ id = "daybreak", optional = false }}]
"""


FIND_ME3 = r"""set "ME3=%ROOT%me3\bin\me3.exe"
if not exist "%ME3%" set "ME3=C:\GameMashups\NightreignBossMashup\tools\me3-0.13.0\bin\me3.exe"
if not exist "%ME3%" (echo Mod Engine 3 is missing: there is no me3\bin\me3.exe in this folder. & pause & exit /b 1)
"""
SOLO_BAT = r"""@echo off
rem POOPREIGN with Daybreak (required, in C:\GameMashups\Daybreak). Offline, own save file PoopreignDaybreak.sl2.
setlocal
set "ROOT=%~dp0"
""" + FIND_ME3 + r"""if not exist "%ROOT%..\Daybreak\Daybreak 2.1.9 Hotfix-1\mod\regulation.bin" (echo Daybreak 2.1.9 Hotfix-1 is missing. & pause & exit /b 1)
tasklist | find /i "nightreign.exe" >nul && (echo Nightreign is already running. Close it first. & pause & exit /b 1)
set "BOSSLAB_PAD_READER=%ROOT%bin\ArenaPadReader.exe"
powershell -NoProfile -Command "Start-Process -FilePath $env:BOSSLAB_PAD_READER -ArgumentList '--watch' -WindowStyle Hidden"
"%ME3%" --crash-reporting false --profile-dir "%ROOT%profiles" launch -g nightreign -p "%ROOT%profiles\bosslab.me3"
if errorlevel 1 pause
"""
COOP_BAT = r"""@echo off
rem POOPREIGN co-op: online through Daybreak's server redirector, never the official servers. Own save file.
rem Every check below must stay: an online start without the redirector would take a modded game to the official servers.
setlocal
set "ROOT=%~dp0"
set "SYS=%SystemRoot%\System32"
set "REDIR=%ROOT%..\Daybreak\Daybreak 2.1.9 Hotfix-1\dll\ServerRedirector\cl_server_redirector.dll"
set "OURS=%ROOT%coop\cl_server_redirector.dll"
set "INI=%ROOT%coop\cl_server_redirector.ini"
""" + FIND_ME3 + r"""if not exist "%ROOT%..\Daybreak\Daybreak 2.1.9 Hotfix-1\mod\regulation.bin" (echo Daybreak 2.1.9 Hotfix-1 is missing. & pause & exit /b 1)
"%SYS%\tasklist.exe" | "%SYS%\find.exe" /i "nightreign.exe" >nul && (echo Nightreign is already running. Close it first. & pause & exit /b 1)
if not exist "%REDIR%" (echo NOT STARTED: Daybreak's cl_server_redirector.dll is missing. Without it the game would go to the official servers. & pause & exit /b 1)
if not exist "%INI%" (echo NOT STARTED: coop\cl_server_redirector.ini is missing. Without it the game would go to the official servers. & pause & exit /b 1)
"%SYS%\findstr.exe" /r /i /b /c:"CL_SERVER_URL=https*://[a-z0-9]" "%INI%" >nul || (echo NOT STARTED: coop\cl_server_redirector.ini has no CL_SERVER_URL. Without it the game would go to the official servers. & pause & exit /b 1)
"%SYS%\findstr.exe" /b /c:"path = '..\coop\cl_server_redirector.dll'" "%ROOT%profiles\coop.me3" >nul || (echo NOT STARTED: profiles\coop.me3 is missing or does not load the redirector. & pause & exit /b 1)
"%SYS%\fc.exe" /b "%REDIR%" "%OURS%" >nul 2>&1 || copy /b /y "%REDIR%" "%OURS%" >nul 2>&1
"%SYS%\fc.exe" /b "%REDIR%" "%OURS%" >nul 2>&1 || (echo NOT STARTED: the redirector could not be copied into the coop folder. Check your antivirus and that the folder can be written. & pause & exit /b 1)
set "BOSSLAB_PAD_READER=%ROOT%bin\ArenaPadReader.exe"
powershell -NoProfile -Command "Start-Process -FilePath $env:BOSSLAB_PAD_READER -ArgumentList '--watch' -WindowStyle Hidden"
"%ME3%" --crash-reporting false --profile-dir "%ROOT%profiles" launch -g nightreign -p "%ROOT%profiles\coop.me3"
if errorlevel 1 pause
"""


def coop_ini():
    """Our own redirector settings: Daybreak's server, our own shard. Daybreak's ini is only read."""
    theirs = (DB.parent/"dll/ServerRedirector/cl_server_redirector.ini").read_text(encoding="utf-8-sig")
    url = re.search(r"^CL_SERVER_URL=(https?://\S+)", theirs, re.M)
    if not url: raise SystemExit("Daybreak's cl_server_redirector.ini has no CL_SERVER_URL")
    return f"""; POOPREIGN co-op: read by cl_server_redirector.dll (made by Church Guard, part of Daybreak) in this folder.
; Both players need the same file. The save file is set in profiles\\coop.me3.
[cl_server_redirector]
CL_SERVER_URL={url[1]}
CL_CUSTOM_SHARD_NAME=POOPREIGN
CL_USE_ALT_SAVE=false
"""


def write_launchers(dst):
    """Profiles, .bat files and the redirector's ini. The redirector DLL is Daybreak's: the co-op .bat copies it when it starts."""
    dst = Path(dst); ini = coop_ini()
    for d in ("profiles", "coop"): (dst/d).mkdir(parents=True, exist_ok=True)
    (dst/"profiles/bosslab.me3").write_text(profile_text(f"{dst.name}.sl2", "# POOPREIGN on Daybreak. Daybreak is a separate, required download and is used unchanged.\n"
        "# Its server redirector (multiplayer) and ChanceSetter are not loaded. Offline, own save file.", False))
    (dst/"profiles/coop.me3").write_text(profile_text(f"{dst.name}Coop.sl2", "# POOPREIGN co-op. ONLY start it with \"Play POOPREIGN CO-OP.bat\", which first checks the server redirector.\n"
        "# Never remove the redirector entry: start_online without it takes a modded game to the official servers.", True))
    for name, text in (("Play POOPREIGN + Daybreak.bat", SOLO_BAT), ("Play POOPREIGN CO-OP.bat", COOP_BAT), ("coop/cl_server_redirector.ini", ini)):
        (dst/name).write_bytes(text.replace("\n", "\r\n").encode())


def launcher_problems(dst):
    """Online only with the redirector as the first native; solo always offline. Used by check_addon.py."""
    dst = Path(dst); bad = []; saves = {}
    for name in ("bosslab.me3", "coop.me3"):
        if not (dst/"profiles"/name).exists(): bad.append(("launcher", name, "missing"))
    for f in (dst/"profiles").glob("*.me3"):
        t = tomllib.loads(f.read_text(encoding="utf8")); online = t.get("start_online", False); saves[f.name] = t.get("savefile")
        if f.name == "bosslab.me3" and online is not False: bad.append(("launcher", f.name, "solo must be offline"))
        if f.name == "coop.me3" and online is not True: bad.append(("launcher", f.name, "co-op must be online"))
        if online is False: continue
        first = (t.get("natives") or [{}])[0]
        if (dst/"profiles"/first.get("path", "").replace("\\", "/")).resolve() != (dst/"coop/cl_server_redirector.dll").resolve() or first.get("load_early") is not True or first.get("optional"):
            bad.append(("launcher", f.name, "ONLINE WITHOUT THE REDIRECTOR as first early native"))
    if not all(saves.values()) or len(set(saves.values())) != len(saves): bad.append(("launcher", "save files must be named and different", saves))
    ini = dst/"coop/cl_server_redirector.ini"; text = ini.read_text(encoding="utf8") if ini.exists() else ""
    for want in (r"CL_SERVER_URL=https?://\S+", r"CL_CUSTOM_SHARD_NAME=POOPREIGN\s*$", r"CL_USE_ALT_SAVE=false\s*$"):
        if not re.search("^"+want, text, re.M): bad.append(("launcher", "coop ini", want))
    for name, keep in (("Play POOPREIGN + Daybreak.bat", SOLO_BAT), ("Play POOPREIGN CO-OP.bat", COOP_BAT)):
        if not (dst/name).exists() or (dst/name).read_bytes() != keep.replace("\n", "\r\n").encode(): bad.append(("launcher", name, "missing or not the generated text"))
    return bad



def main(proof=False, skip_regulation=False):
    if running(): raise SystemExit("Nightreign is running: close it before assembling the addon")
    enc = "encounters/proof" if proof else "encounters"
    if not skip_regulation:
        import regulation
        regulation.main(encounters=enc)
    content = json.loads((ROOT/"data/daybreak/content.json").read_text(encoding="utf8"))
    drop_ids, drop_models = {r["id"] for r in content["drop"]}, set(content["drop_models"])
    remap_file = ROOT/"extracted/daybreak/chr/remap.json"
    remap = json.loads(remap_file.read_text(encoding="utf8")) if remap_file.exists() else {}
    moved = set(remap.get("models", {}))
    streams = [ROOT/"extracted/daybreak"/s for s in ("chr", "weapons", enc, "mhw", "hk", "balance", "invasions", "lotf", "loop", "items", "ror2", "terraria", "finales")]
    theirs = {p.relative_to(DB).as_posix().lower() for p in DB.rglob("*") if p.is_file()}
    for d in ("bin", "data", "bosses", "mod", "profiles"):
        if (DST/d).exists(): shutil.rmtree(DST/d)       # generated folders only; logs and state stay
    for d in ("logs", "state"): (DST/d).mkdir(parents=True, exist_ok=True)
    # --- mod
    n = dict(linked=0, stream=0, skipped_daybreak=[], skipped_dropped=0)
    for p in (ROOT/"mod").rglob("*"):
        if not p.is_file(): continue
        rel = p.relative_to(ROOT/"mod").as_posix(); low = rel.lower()
        if low.startswith(STREAM_ONLY) or (low.startswith("menu/") and "/bosslab/" not in low): continue
        m = re.search(r"c\d{4}", p.name) if low.startswith(("chr/", "action/", "sfx/")) else None
        if m and (m[0] in drop_models or m[0] in moved): n["skipped_dropped"] += 1; continue
        if low in theirs: n["skipped_daybreak"].append(rel); continue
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
    shutil.copy2(ROOT/"extracted/daybreak/lead/regulation.bin", DST/"mod/regulation.bin")
    # --- data / bosses
    for p in (ROOT/"data").rglob("*"):
        rel = p.relative_to(ROOT/"data").as_posix()
        if p.is_file() and not rel.startswith(DATA_SKIP) and not rel.startswith("daybreak/"):
            (DST/"data"/rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, DST/"data"/rel)
    shutil.copytree(ROOT/"bosses", DST/"bosses")
    for p in (ROOT/"extracted/codex/models").glob("*.pmdl"): link(p, DST/"data/codex/models"/p.name)   # the codex menu's models (tools/codex/models.py)
    (DST/"data/poopreign/pools").mkdir(parents=True, exist_ok=True)
    cfg = {"comment": "Daybreak addon: Daybreak owns the run; the endless run (roguelike.json) and invasions (invasions_active.json) have their own switches; the standalone loop is off.", "enabled": False,
           "native_tracking": True, "leveling": {"attribute_cap": 127}}
    (DST/"data/poopreign/config.json").write_text(json.dumps(cfg, indent=1))
    shutil.copy2(ROOT/"data/poopreign/music_status.json", DST/"data/poopreign/music_status.json")   # which boss plays which file in mod/music: DATA_SKIP left it out, every imported boss was silent (found 2026-12-27)
    for s in streams:   # changed boss.json / data files / native manifest
        for p in (s/"root").rglob("*") if (s/"root").exists() else []:
            if p.is_file() and not (s.name == "balance" and "TUNG" in p.parts):   # owner: TUNG's jumpscare kill is "just perfect", keep it
                t = DST/p.relative_to(s/"root"); t.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(p, t)
    cat = json.loads((ROOT/"data/enemies.json").read_text(encoding="utf8"))
    keep = [e for e in cat["entries"] if e["id"] not in drop_ids]
    raids_path = ROOT/"extracted/daybreak/ror2/raids.json"
    raids = json.loads(raids_path.read_text(encoding="utf8")) if raids_path.exists() else {}
    ready = json.loads((ROOT/"data/daybreak/ready_overrides.json").read_text(encoding="utf8"))
    for e in keep:   # characters that had to move off Daybreak's numbers
        if e["id"] in raids: e["status"] = raids[e["id"]]["status"]
        if e["id"] in ready["ids"]: e["status"] = ready["status"]
        if e.get("origin") == "import" and e.get("model") in moved: e["model"] = remap["models"][e["model"]]
        if e["id"] in remap.get("catalog_spawn", []): e["spawn"] = {**e.get("spawn", {}), **remap["spawn"][e["id"]]}
    for f in (ROOT/"extracted/daybreak/invasions/catalog.json", ROOT/"extracted/daybreak/lotf/catalog.json"):   # Dropship (new) and Gunship (rebuilt); Lords of the Fallen
        if not f.exists(): continue
        more = json.loads(f.read_text(encoding="utf8"))["entries"]; keep = [e for e in keep if e["id"] not in {m["id"] for m in more}]+more
    ids = {e["id"] for e in keep}
    lab = [e for e in json.loads(LAB.read_text(encoding="utf8"))["entries"] if e["id"] not in ids] if LAB.exists() else []
    cat["entries"] = lab+keep
    (DST/"data/enemies.json").write_text(json.dumps(cat, indent=1, ensure_ascii=False), encoding="utf8")
    # the game's and Daybreak's own bosses, so that no invasion starts on top of one (raid_runtime.cpp NearBoss); only the boss roles: the rest belongs to the standalone loop
    vanilla = json.loads((ROOT/"data/poopreign/npc_roles.json").read_text(encoding="utf8"))
    roles = {k: dict(vanilla[k]) for k in ("field_boss", "night_boss", "nightlord")}
    for e in lab:
        if e.get("kind") == "boss" and e.get("spawn", {}).get("npc_param", 0) > 0: roles["field_boss"].setdefault(str(e["spawn"]["npc_param"]), e["display_name"])
    (DST/"data/poopreign/npc_roles.json").write_text(json.dumps(roles, indent=1, ensure_ascii=False), encoding="utf8")
    for f in ("ds2_grabs.json", "ds3_grabs.json", "er_grabs.json"):   # build notes with folder names of this PC: not for the friend's copy
        j = json.loads((DST/"data"/f).read_text(encoding="utf8")); j.pop("work", None); j.pop("backup", None)
        (DST/"data"/f).unlink(); (DST/"data"/f).write_text(json.dumps(j, indent=1, ensure_ascii=False), encoding="utf8")
    # --- program and launcher
    (DST/"bin").mkdir()
    for f in ("NightreignBossLab.dll", "ArenaPadReader.exe"): shutil.copy2(DLL if f.endswith(".dll") else ROOT/"bin"/f, DST/"bin"/f)
    write_launchers(DST)
    print("linked", n["linked"], "stream files", n["stream"], "dropped/moved files", n["skipped_dropped"], "| left to Daybreak:", len(n["skipped_daybreak"]), n["skipped_daybreak"][:12])
    print("catalog", len(cat["entries"]), "entries;", "chr remap" if remap else "no chr remap yet")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__); p.add_argument("--proof", action="store_true"); p.add_argument("--skip-regulation", action="store_true")
    a = p.parse_args(); subprocess.run([sys.executable, str(Path(__file__).with_name("death_marks.py"))], check=True); main(a.proof, a.skip_regulation)
