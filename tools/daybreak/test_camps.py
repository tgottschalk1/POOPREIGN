"""Test copy only, called by test_camps.sh: visit the camps test_camps_rows.py placed and say who engaged and attacked.
    test_camps.py go <site> [--all] [--wait 24]    needs a running expedition by day; --all also stops at the creatures already seen
    test_camps.py plan <site>                      reads the last census only, sends nothing
    test_camps.py report <site> <log> [byte]       reads a log only"""
import collections, json, math, re, shutil, subprocess, sys, time
from pathlib import Path
HERE = Path(__file__).parent; T = Path("C:/GameMashups/PoopreignTest"); LOG = T/"logs/bosslab.log"; CENSUS = T/"logs/poopreign_census.json"
WATCH = Path("C:/Users/you/AppData/Local/Temp/claude/s/286077721642/scratchpad/watch.sh")
NEW = ["lotf."+k for k in ("umbralmama", "strider", "venatorix", "radiantwitch", "plagueknight", "putrid")]   # never seen attacking


def camp(site): return next(c for c in json.loads((HERE/"test_rows/camps.json").read_text(encoding="utf8")) if c["site"] == site)
def send(c, wait):
    n = LOG.stat().st_size; (T/"logs/lab_cmd.txt").write_text(c+"\n"); time.sleep(wait)
    with LOG.open("rb") as f: f.seek(n); return f.read().decode("utf8", "replace")
def census(c, fresh=True):
    """(player position, {slot: character of this camp})"""
    if fresh:
        old = CENSUS.stat().st_mtime if CENSUS.exists() else 0
        for _ in range(4):
            send("poopreign census", 2)
            if CENSUS.exists() and CENSUS.stat().st_mtime > old: break
        else: raise SystemExit("the game does not answer (no new census)")
    q = json.loads(CENSUS.read_text())["chars"]; me = next(k for k in q if k.get("main_player"))["pos"]
    return me, {k["native_slot"]: k for k in q if (k.get("native_slot") or "").startswith(c["prefix"])}
def stops(c, everyone):
    order = sorted(c["creatures"], key=lambda q: NEW.index(q["id"]) if q["id"] in NEW else 99); seen = collections.Counter(); out = []
    for q in order:
        seen[q["id"]] += 1
        if q["id"] in NEW and seen[q["id"]] <= 2 or everyone and seen[q["id"]] == 1: out.append(q)
    return out or [c["creatures"][0], *[q for q in c["creatures"][1:] if q["id"] != c["creatures"][0]["id"]][:2]]
def hop(me, at, side):
    """2.5 m beside the creature: closer than 4 m it notices the player whichever way it looks"""
    dx, dz = at[0]-me[0], at[2]-me[2]; d = math.hypot(dx, dz) or 1
    return dx-side*2.5*dx/d, at[1]-me[1]+1, dz-side*2.5*dz/d


def report(c, log, start=0):
    with Path(log).open("rb") as f: f.seek(start); lines = f.read().decode("utf8", "replace").splitlines()
    engaged, attacks, bad = collections.defaultdict(set), collections.defaultdict(list), collections.Counter()
    for l in lines:
        if m := re.search(r"poopreign: AI (\S+) ENGAGED group=native:(\S+) distance=(\S+)", l):
            if m[2].startswith(c["prefix"]): engaged[m[1]].add(m[2])
        elif m := re.search(r"ai: (lotf\.\w+) attacks: (\S+) at (\S+) m", l): attacks[m[1]].append((m[2], float(m[3])))
        if re.search(r"\[(WARN|ERROR)", l): bad[re.sub(r"0x[0-9a-f]+|\d+(\.\d+)?", "#", l.split("] ", 2)[-1])[:170]] += 1
    lists = {}
    for f in (T/"bosses/LordsOfTheFallen").glob("*/boss.json"):
        v = f.with_name("valheim.json")
        if v.exists(): lists[json.loads(f.read_text(encoding="utf8"))["id"]] = {a["name"] for a in json.loads(v.read_text(encoding="utf8"))["attacks"]}
    there = collections.Counter(q["id"] for q in c["creatures"]); print(f"\n==== {c['site']} {c['name']}: {len(lines)} log lines after arrival")
    for i, n in sorted(there.items(), key=lambda q: q[0] not in NEW):
        got = collections.defaultdict(list)
        for name, d in attacks[i]: got[name].append(d)
        state = "OK" if got else "ENGAGED, NO ATTACK" if engaged[i] else "NOT ENGAGED"
        print(f"  {i}{' (new)' if i in NEW else ''}: {state}; engaged {len(engaged[i])} of {n}; "+(", ".join(f"{k} x{len(d)} ({min(d):.1f}-{max(d):.1f} m)" for k, d in sorted(got.items())) or "-"))
        if got and lists.get(i, set())-set(got): print("      not used:", ", ".join(sorted(lists[i]-set(got))))
    for i in sorted(set(attacks)-set(there)): print("  from outside the camp:", i, len(attacks[i]), "attacks")
    print("  WARN / ERROR:", "none" if not bad else "")
    for l, n in bad.most_common(12): print(f"    x{n} {l}")


def go(c, everyone, wait):
    send("test", 1); subprocess.run([sys.executable, str(HERE/"test_goto.py"), str(c["x"]), str(c["z"])], check=True)
    start = LOG.stat().st_size; time.sleep(6)
    me, folk = census(c); near = [k for k in folk.values() if math.dist(k["pos"], me) < 110]
    print(f"{c['site']} {c['name']}: {len(folk)} of {len(c['creatures'])} creatures exist, {len(near)} within 110 m, {sum(k['hp'] > 0 for k in near)} alive")
    if not folk: print("  this camp is not on the map: were its rows given to test_regulation.py before the game was started?"); return
    for _ in range(3):   # the planned centre can be off: go to where the creatures really are
        if near: break
        k = min(folk.values(), key=lambda q: math.dist(q["pos"], me)); print(f"  {math.dist(k['pos'], me):.0f} m off, hopping over"); d = hop(me, k["pos"], 1)
        send("tprel %.1f %.1f %.1f" % d, 6); me, folk = census(c); near = [k for k in folk.values() if math.dist(k["pos"], me) < 60]
    if not near: print("  the player did not arrive"); return
    for q in stops(c, everyone):
        for side in (1, -1):
            me, folk = census(c); k = folk.get(q["slot"])
            if not k or k["hp"] <= 0: print(" ", q["id"], q["slot"], "is dead or missing"); break
            before = LOG.stat().st_size; dx, dy, dz = hop(me, k["pos"], side)
            if "test travel" not in send(f"tprel {dx:.1f} {dy:.1f} {dz:.1f}", 4): print("  no travel: test mode off?")
            with LOG.open("rb") as f: f.seek(start); s = f.read().decode("utf8", "replace")
            if re.search(rf"AI {re.escape(q['id'])} ENGAGED group=native:{re.escape(q['slot'])} ", s): break
        else: print(" ", q["id"], q["slot"], "did not notice the player at 2.5 m on two sides")
        name = f"camp{c['site']}_{q['id'].split('.')[1]}_{q['slot'].split('/')[-1]}"; end = time.time()+wait
        if WATCH.exists(): subprocess.run([shutil.which("bash"), WATCH.as_posix(), name, "6", "2"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); print("  picture", WATCH.with_name(name+".png").as_posix())
        time.sleep(max(0, end-time.time()))
    report(c, LOG, start)


if __name__ == "__main__":
    a = sys.argv[1:]; c = camp(int(a[1]))
    if a[0] == "go": go(c, "--all" in a, float(a[a.index("--wait")+1]) if "--wait" in a else 24)
    elif a[0] == "report": report(c, a[2], int(a[3]) if len(a) > 3 else 0)
    else:
        me, folk = census(c, False); print("stops", [(q["id"], q["slot"], [round(v, 1) for v in hop(me, folk[q["slot"]]["pos"], 1)] if q["slot"] in folk else "not in the last census") for q in stops(c, "--all" in a)])
