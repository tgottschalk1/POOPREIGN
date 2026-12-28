"""Unattended reference-lab recording of the MHW roster: for each monster, launch the lab, load a quest with it, record
every action its think tables can issue (plus locomotion, turns, damage reactions, death), record the hit frames of
its attacks, close the lab, and summarise the recordings into extracted/mhw/reflab/<em>_actions.json.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/record_roster.py --plan              # what would be recorded
    tools/.venv/Scripts/python.exe tools/mhw/reflab/record_roster.py [em101 em108 ...]   # record (default: all missing)

OWNER ONLY / UNATTENDED: this launches Monster Hunter: World (the lab copy, never the Steam folder) and drives its
window with key presses for about 15-25 minutes per monster (all 17: roughly 5-6 hours). Start it when the PC is free
(overnight). Nightreign must be closed. Each monster is its own lab start / stop, so the MHW save is backed up and
restored around every run (mhwlab.py). A monster that fails (quest did not load, lab crashed) is logged in
extracted/mhw/reflab/roster_log.json and the batch moves on.
"""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/mhw"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_roster  # noqa: E402

PY = sys.executable
LAB = Path("C:/GameMashups/MHWRefLab")
OUT = ROOT / "extracted/mhw/reflab"
LOG = OUT / "roster_log.json"
# attacks: hit-frame pass (hunter in front); everything else only the motion pass
HITS = re.compile(r"(^|_)(BITE|BREATH|KICK|TAIL|ATTACK|DASH|CHARGE|RUSH|SCRATCH|NAGIHARAI|BODY|CLAW|PUNCH|SLAM|STAMP|TACKLE|"
                  r"PRESS|HEAD|HORN|BEAM|SPIT|SHOT|SWIPE|SPIN|ROLL|BOMB|BLAST|FIRE|JUMP|HUG|PIERCE|SPRAY|SWEEP)(_|$)")


def quest_candidates(game_id, n=4):
    """Quests to try, best first. Some hold their monster still until a story / arena trigger (frozen: Rathalos 66852,
    Great Jagras 241, an Arena challenge quest with preset gear); record_actions.py probes and the batch moves on to the
    next. Order: solo Special Arena (201: Rathalos 533) > solo event Arena (202, id >= 60000: Deviljho 63108) > solo
    field quests > other solo quests > quests with the fewest other large monsters (the lab targets by type)."""
    import find_quests
    found = [(q, st, mons) for q, st, mons in find_quests.quests() if any(t == game_id for t, _ in mons)]

    def rank(item):
        q, st, mons = item
        solo = len(mons) == 1
        if solo and st == 201:
            k = 0
        elif solo and st == 202 and q >= 60000:
            k = 1
        elif solo and 101 <= st <= 109:
            k = 2
        elif solo:
            k = 3
        else:
            k = 4
        return (k, len(mons), q)
    return [q for q, *_ in sorted(found, key=rank)][:n]


# Leshen (em127): its only quest 50910 holds two Leshens (type 23, variant 0 and 1); the first was frozen all session
VARIANTS = {"em127": (50910, [1, 0])}
WAKE = {"em127": 45.0}  # both Leshens stood still for the whole probe: the quest waits for the hunter to come close


def plan(em):
    """(quest id, action ids to record, attack ids for the hit pass, names table) for one monster."""
    e = mhw_roster.entry(em)
    prep = json.loads((ROOT / f"extracted/mhw/prep/{em}.json").read_text())
    quests = quest_candidates(e["game_id"])
    bad = set((json.loads(LOG.read_text()) if LOG.exists() else {}).get(em, {}).get("frozen", []))
    quests = [q for q in quests if q not in bad] or quests
    variants = None
    if em in VARIANTS:  # one quest, several of the monster: try each variant in turn (the first may be held still)
        quests, variants = [VARIANTS[em][0]] * len(VARIANTS[em][1]), VARIANTS[em][1]
    quest = quests[0] if quests else None
    table = mhw_roster.action_table(em)
    import mhw_thk
    names = mhw_thk.action_names(table)
    reach = {int(a) for a in prep["think"]["reachable_actions"]}
    skip = re.compile(mhw_roster.SKIP_COMMON + r"|^(HOLD_EM|IN_GROUND|SEARCH$|ANGER_SEARCH$|COMBAT_SEARCH$)")
    engine = re.compile(mhw_roster.ENGINE)
    ids = sorted(a for a in names if a > 0 and ((a in reach and not skip.search(names[a])) or engine.search(names[a])))
    attacks = [a for a in ids if HITS.search(names[a]) and not engine.search(names[a])]
    return {"em": em, "name": e["name"], "type": e["game_id"], "quest": quest, "quests": quests, "variants": variants,
            "table": table, "ids": ids,
            "attacks": attacks, "minutes": round(3 + len(ids) * 10 / 60 + len(attacks) * 8 / 60, 1)}


def run(*args, timeout=None):
    print(">", " ".join(str(a) for a in args), flush=True)
    return subprocess.run([PY, *map(str, args)], timeout=timeout).returncode


def load_quest(quest):
    """From Astera (after `abandon`): start another quest and wait until it has its monsters (mhwlab.boot's check)."""
    import mhwlab
    time.sleep(30)                          # back in Astera after the abandon
    path = max((LAB / "records").glob("session-*.jsonl"), key=lambda p_: p_.stat().st_mtime)
    after = len(path.read_text(encoding="utf8").splitlines())
    mhwlab.cmd(["quest", str(quest)])
    for _ in range(30):
        time.sleep(5)
        mhwlab.cmd(["status"])
        time.sleep(1)
        st = mhwlab.last_status(after)
        if st and st.get("monsters") and st.get("quest") == quest:
            mhwlab.key("0x46", 2)
            return True
    return False


def record(p):
    lab = ROOT / "tools/mhw/reflab"
    start = time.time()
    sessions_before = set((LAB / "records").glob("session-*.jsonl"))
    ok = False
    p["frozen"] = []
    try:
        if run(lab / "mhwlab.py", "start", timeout=300):
            return "lab did not start"
        for i, quest in enumerate(p["quests"]):
            if i == 0:
                if run(lab / "mhwlab.py", "boot", quest, timeout=600):
                    return f"quest {quest} did not load"
            else:
                run(lab / "mhwlab.py", "cmd", "abandon")
                if not load_quest(quest):
                    p["frozen"].append(quest)
                    continue
            p["quest"] = quest
            variant = (p.get("variants") or [None] * (i + 1))[i] if p.get("variants") and i < len(p["variants"]) else None
            run(lab / "mhwlab.py", "cmd", "target", p["type"], *([variant] if variant is not None else []))
            time.sleep(3)
            run(lab / "mhwlab.py", "cmd", "dumpactions")  # the game's own action class names
            time.sleep(15)
            # plan again with the game's names (the Leviathon table guessed by MonsterType is wrong for most monsters)
            import mhw_labnames
            cur = max((LAB / "records").glob("session-*.jsonl"), key=lambda s_: s_.stat().st_mtime)
            if mhw_labnames.write(p["em"], [cur]):
                q = {k: p[k] for k in ("quest", "quests", "frozen", "variants")}
                p.update(plan(p["em"]), **q)
                print(f"{p['em']}: names from the game's dump ({p['table']}): {len(p['ids'])} actions, "
                      f"{len(p['attacks'])} attacks", flush=True)
            if p.get("only"):  # named actions only (the think sim's skipped picks), forced until they really play
                import mhw_thk
                names_ = mhw_thk.action_names(p["table"])
                want = set(p["only"])
                p["ids"] = [a for a in sorted(names_) if names_[a] in want]
                p["attacks"] = [a for a in p["attacks"] if a in p["ids"]]
                print(f"{p['em']}: only {len(p['ids'])} actions {[names_[a] for a in p['ids']]}", flush=True)
            elif p.get("retry"):  # only what the first pass left empty, the hunter straight ahead (attacks need a target)
                done = json.loads((OUT / f"{p['em']}_actions.json").read_text())
                full = {int(k) for k, r in done.items() if k.isdigit() and r.get("sequence")}
                p["ids"] = [a for a in p["ids"] if a not in full]
                p["attacks"] = [a for a in p["attacks"] if a not in full]
                print(f"{p['em']}: retry {len(p['ids'])} empty / missing actions", flush=True)
            code = run(lab / "record_actions.py", "--ids", ",".join(map(str, p["ids"])), "--names", p["table"],
                       *(["--wake", str(WAKE[p["em"]])] if p["em"] in WAKE else []),
                       *(["--place", f"front {p['retry']}"] if p.get("retry") else []),
                       *(["--retry", p["places"]] if p.get("places") else []), timeout=7200)
            if code == 3:  # FROZEN: this quest holds the monster still, try the next one
                p["frozen"].append(quest)
                continue
            if code:
                return "action pass failed"
            if p["attacks"] and run(lab / "record_hits.py", "--ids", ",".join(map(str, p["attacks"])), "--names",
                                    p["table"], timeout=7200):
                return "hit pass failed"
            ok = True
            return None
        return f"monster frozen in every quest tried {p['frozen']}"
    except subprocess.TimeoutExpired as ex:
        return f"timeout: {ex}"
    finally:
        run(lab / "mhwlab.py", "stop", timeout=300)
        new = sorted(set((LAB / "records").glob("session-*.jsonl")) - sessions_before)
        if new:  # one folder per monster: mhw_hits.summarize_hits reads records/<em>/
            dest = LAB / "records" / p["em"]
            dest.mkdir(parents=True, exist_ok=True)
            for s in new:
                shutil.move(str(s), dest / s.name)
            if ok:  # a failed / frozen run writes no summary (it would count as recorded)
                # a retry re-summarises every session of the monster: a later recording of a label replaces the earlier
                paths = sorted(dest.glob("session-*.jsonl"), key=lambda s_: s_.stat().st_mtime) if p.get("retry") or p.get("only") else                     [dest / s.name for s in new]
                run(lab / "summarize.py", *paths, "--names", p["table"], "--hooked-only",
                    "--out", OUT / f"{p['em']}_actions.json")
        print(f"{p['em']} {p['name']}: {(time.time() - start) / 60:.1f} min", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ems", nargs="*")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--redo", action="store_true", help="record even when <em>_actions.json exists")
    ap.add_argument("--retry", type=int, default=0, metavar="CM",
                    help="record again only the actions the first pass left empty, the hunter CM straight ahead")
    ap.add_argument("--only", help="comma-separated action names to (re)record (e.g. the think sim's skipped picks)")
    ap.add_argument("--places", default="front 250;front 500;front 900;warp 1500 0",
                    help="with --only: ';'-separated hunter placements tried until the forced action plays")
    a = ap.parse_args()
    ems = a.ems or [r[2] for r in mhw_roster.ROSTER if r[2] not in ("em002", "em043")]
    plans = [plan(em) for em in ems]
    if a.plan:
        for p in plans:
            print(f"{p['em']} {p['name']:14} type {p['type']:3} quests {p['quests']}: {len(p['ids'])} actions, "
                  f"{len(p['attacks'])} attacks, ~{p['minutes']} min")
        print(f"total ~{sum(p['minutes'] for p in plans) / 60:.1f} h")
        return
    if "nightreign.exe" in subprocess.check_output(["tasklist"], text=True).lower():
        raise SystemExit("Close Nightreign first.")
    log = json.loads(LOG.read_text()) if LOG.exists() else {}
    for p in plans:
        if a.only:  # targeted re-record into the existing summary (the monster's known-good quest first)
            p["only"] = [x.strip() for x in a.only.split(",") if x.strip()]
            p["places"] = a.places
            p["quest"] = log.get(p["em"], {}).get("quest", p["quest"])
            p["quests"] = [p["quest"]] + [q for q in p["quests"] if q != p["quest"]]
        elif a.retry:
            if not (OUT / f"{p['em']}_actions.json").exists():
                continue
            p["retry"] = a.retry
            p["quest"] = log.get(p["em"], {}).get("quest", p["quest"])
            p["quests"] = [p["quest"]] + [q for q in p["quests"] if q != p["quest"]]
        elif (OUT / f"{p['em']}_actions.json").exists() and not a.redo:
            print(f"{p['em']}: already recorded (--redo to record again)")
            continue
        if p["quest"] is None:
            log[p["em"]] = {"error": "no quest with this monster"}
            continue
        err = record(p)
        log[p["em"]] = {"error": err, "at": time.strftime("%Y-%m-%d %H:%M"), "quest": p["quest"], "actions": len(p["ids"]),
                        "frozen": sorted(set(log.get(p["em"], {}).get("frozen", [])) | set(p.get("frozen", [])))}
        LOG.write_text(json.dumps(log, indent=1))


if __name__ == "__main__":
    main()
