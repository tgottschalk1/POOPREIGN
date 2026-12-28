"""What every button does with the four Valheim melee weapons: their own animation sections, graph entries and hit values.

A weapon keeps its native class (idle, walk, guard, chain length and skills come from there) and gets an own spAtkcategory: the game takes an animation from
that section when it is there, otherwise from the class, as with its own unique weapons (section 210 of 18000000). Every attack of the right hand and of both
hands is in the section, played with our clips (motions.py) and the native events of the same attack, moved to our clips' times.
Off-hand (35xxx) and dual-wield (34xxx) attacks stay native: only the swings of the main weapon are ours."""
import json, os, shutil, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]; OUT = ROOT/"extracted/viking"; MOTIONS = OUT/"motions"; TOOL, OWN = ROOT/"tools/NrTool/bin/out/NrTool.exe", OUT/"bin/VikingTool.exe"
TAE, GRAPH = 5000000, 7000500
# weapon: native class, own section (spAtkcategory), native hit set, own hit set (behaviorVariationId; rows it lacks fall back to its hundred = the native set)
SETS = {"mistwalker": (23, 940, 200, 290), "frostner": (33, 941, 1100, 1190), "stagbreaker": (35, 942, 1200, 1290), "atgeir": (38, 943, 1800, 1890)}
KEYS = {"mc_vh_mistwalker": "mistwalker", "mc_vh_frostner": "frostner", "mc_vh_stagbreaker": "stagbreaker", "mc_vh_atgeir_blackmetal": "atgeir"}
BURST, GLOW = 66990840, 66990841                          # own SpEffectParam / SpEffectVfxParam rows: cold burst on a hit body, Mistwalker's blade

# judge of the one-handed attack (two-handed + 200)
J = dict(light1=0, light2=10, light3=20, tap=100, hold=105, run=120, run2=125, roll=130, back=140, air=150, air2=160, guard=170, counter=180)
def hit(power, stamina=None, push=None, level=None, poise=None, **shape): return dict(power=power, stamina=stamina, push=push, level=level, poise=poise, shape=shape)
# damage in % of the weapon's attack. Chains 100 / 100 / 200, thrust 300, smash 250 are the source game's factors; the rest are our estimates
_area = lambda r: dict(hit0_DmyPoly1=100, hit0_DmyPoly2=-1, hit0_Radius=r)
_turn = dict(hit0_DmyPoly1=100, hit0_DmyPoly2=130, hit0_Radius=.7)
HITS = {
    "mistwalker": dict(light1=hit(100), light2=hit(100), light3=hit(200, 14, 1.4, 2, 200), tap=hit(300, 32, 1.5, 3, 300), hold=hit(340, 38, 1.8, 3, 600), run=hit(130), run2=hit(200, 24, 1.4, 2, 200),
                       roll=hit(110), back=hit(110), air=hit(120), air2=hit(170), counter=hit(250, None, 1.5, 3)),
    "frostner": dict(light1=hit(100), light2=hit(100), light3=hit(200, 15, 2.5, 3, 250), tap=hit(250, 28, 3., 3, 400), hold=hit(290, 34, 3.5, 3, 700), run=hit(130, None, 1.5), run2=hit(190, 24, 2.5, 3, 300),
                     roll=hit(110), back=hit(110), air=hit(120), air2=hit(170, None, 2.), counter=hit(230, None, 2.5, 3)),
    "stagbreaker": dict(light1=hit(145, 22, 3., 3, 350, **_area(3.5)), light2=hit(145, 22, 3., 3, 350, **_area(3.5)), light3=hit(145, 22, 3., 3, 350, **_area(3.5)), tap=hit(190, 32, 3.5, 3, 500, **_area(4.)),
                        hold=hit(220, 40, 4., 3, 800, **_area(4.)), run=hit(145, 24, 3., 3, 350, **_area(3.5)), run2=hit(190, 32, 3.5, 3, 500, **_area(4.)), roll=hit(135, 22, 3., 3, 350, **_area(3.5)), back=hit(135, 22, 3., 3, 350, **_area(3.5)),
                        air=hit(130, None, 2.), air2=hit(170, None, 2.5, 3), counter=hit(190, None, 3.5, 3, 500, **_area(4.))),
    "atgeir": dict(light1=hit(100), light2=hit(100), light3=hit(200, 19, 1.5, 3, 300), tap=hit(110, 30, 3., 3, 600, **_turn), hold=hit(140, 36, 3.5, 3, 900, **_turn), run=hit(140, None, 1.4), run2=hit(200, 24, 1.8, 3, 300),
                   roll=hit(110), back=hit(110), air=hit(120), air2=hit(170), guard=hit(90), counter=hit(200, None, 1.8, 3))}


def buttons(w):
    """{animation: (clip role, animation its events come from, judge)} of the one-handed ground and air attacks"""
    chain = ("light1", "light2", "light3", "light1", "light2")[:5 if w in ("mistwalker", "frostner") else 4]; out = {}       # as many as the class has
    for i, r in enumerate(chain): out[30000+10*i] = (r, 30000+10*min(i, 2), J[r])
    out |= {30200: ("run", 30200, J["run"]), 30210: ("quick", 30210, J["run2"]), 30300: ("run", 30300, J["roll"]), 30400: ("run", 30400, J["back"])}
    for a in (30500, 30510, 30550, 30560, 30600, 30610, 30620, 30630): out[a] = ("strong_hold", 30500, J["hold"])
    for a in (30505, 30515, 30555, 30565, 30605, 30615, 30625, 30635): out[a] = ("strong_tap", 30505, J["tap"])
    for a in (30501, 30601, 30621): out[a] = ("strong_sub", 30501, None)
    out[30700] = ("quick", 30700, J["counter"])
    if w == "atgeir":
        for a in range(30900, 30905): out[a] = ("guard", 30900, J["guard"])
    for n, (r, j) in enumerate((("light", J["air"]), ("heavy", J["air2"]))):
        o = 200*n
        for a in (31030, 31040, 31050): out[a+o] = (f"air_{r}", 31030+o, j)
        out[31060+o] = ("air_loop", 31060+o, j); out[31070+o] = (f"land_{r}", 31070+o, j)
        for a in (31071, 31072, 31081, 31082): out[a+o] = ("landed", a+o, j)
    return out


def tool(exe, *a):
    r = subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode: raise SystemExit(f"{a[0]} failed: {(r.stdout+r.stderr)[-900:]}")
    return r.stdout.strip()


def build_tool():
    src = max(f.stat().st_mtime for f in (ROOT/"tools/weapons/viking/tool").glob("*.cs*"))
    if OWN.exists() and OWN.stat().st_mtime > src and OWN.with_suffix(".dll").stat().st_mtime > src: return
    dotnet = shutil.which("dotnet") or r"C:\Program Files\dotnet\dotnet.exe"
    print(tool(dotnet, "build", ROOT/"tools/weapons/viking/tool/VikingTool.csproj", "-c", "Release", "-o", OWN.parent, f"-p:BaseIntermediateOutputPath={(OUT/'obj').as_posix()}/", "-v", "q")[-80:])


i32 = lambda h, o=0: int.from_bytes(bytes.fromhex(h)[o:o+4], "little", signed=True)
GONE = {133, 134, 135, 136, 137, 138}          # after some attacks these lead to native in-between swings: never, the chain starts anew
IMPACT = {145, 792}                            # shake and dust of a native heavy hammer: ours are set at the moment of impact


def anim(w, man, D, a, role, src, judge, two):
    """one animation: the native events of src, warped to the clip. Returns None where the class has no such attack"""
    base = SETS[w][0]; name = str(a)
    if name not in D or str(src) not in D: return None
    m = man[f"{w}_{role}_{'2h' if two and role != 'guard' else '1h'}"]; E = D[str(src)]["events"]; H = [e for e in E if e[0] == 1]; air, last = role.startswith("air") or role == "landed", role == "light3" and w != "stagbreaker"
    warp = lambda t: t
    if m.get("hit") and not air:
        h0, h1 = min(e[1] for e in H), max(e[2] for e in H); a0, a1 = m["hit"]; after = lambda *ids: [e[1] for e in E if e[0] == 0 and i32(e[3]) in ids and e[1] > h0]
        n, mv = min(after(4, 115)), min(after(11)); nx, go = m["next"], m["move"]; nx = nx if nx else a1+.45*(go-a1); pts = [(0, 0)]
        if role == "strong_hold":                 # letting go counts while SpEffect 100280 is on
            c = next(e for e in E if e[0] == 67 and i32(e[3]) == 100280); pts += [(c[1], c[1]), (c[2], a0-.22)]
        else: pts += [(h0*.5, a0*.5)]
        pts += [(h0, a0), (max(h1, h0+.03), a1), (max(n, h1+.05), nx), (max(mv, n+.1, h1+.15), go), (max(mv, n+.1, h1+.15)+1., go+1.)]
        assert all(p[0] < q[0] and p[1] < q[1] for p, q in zip(pts, pts[1:])), (w, a, pts)
        def warp(t):
            if t >= 90: return t                  # open ends
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if t <= x1: return y0+(t-x0)*(y1-y0)/(x1-x0)
            return pts[-1][1]+t-pts[-1][0]
    out, struck = [], False
    for i, (ty, t0, t1, h) in enumerate(E):
        v, p = i32(h) if len(h) >= 8 else None, {}
        if ty == 608 or ty == 66 and v in GONE or ty in (0, 300) and last and v in (4, 115): continue
        if ty in IMPACT and role in ("light1", "light2", "light3", "run", "quick", "strong_hold", "strong_tap", "land_light", "land_heavy") and w in ("stagbreaker", "frostner"): continue
        s, e = warp(t0), warp(t1)
        if ty == 1 and role != "air_loop" and role != "landed":     # one blow per swing, where our blade passes
            if struck: continue
            struck = True; p = {8: judge+200*two}; s, e = (t0, t1) if air else m["hit"]
        elif ty == 1: p = {8: judge+200*two}
        if ty == 0 and v == 56 and m.get("hit") and not air: s, e = m["hit"][0], max(e, m["hit"][1]+.05)       # a wide blow must not ring off walls
        out.append([f"a{base}", src, i, round(s, 4), round(max(e, s+1/30), 4), p])
    if m.get("hit") and not air and (w == "stagbreaker" or w == "frostner" and role in ("quick", "strong_hold", "strong_tap", "land_heavy", "land_light")):
        t = m["hit"][0]+(.04 if w == "stagbreaker" else .07); ring = [i for i, e in enumerate(D35["30000"]["events"]) if e[0] == 792][0]; quake = [i for i, e in enumerate(D35["30000"]["events"]) if e[0] == 145][0]
        out.append(["a35", 30000, ring, t, t+.1, {}]); out.append(["a35", 30000, quake, t, t+.1, {}])
        if w == "stagbreaker": out.append(["a35", 30000, ring, t, t+.1, {0: 113}])        # the wide ring of the native Ground Slam, at the hammer's head
    out.sort(key=lambda e: e[3]); return dict(clip=m["id"], loop=D[name]["loop"], events=[[*e[:5], {str(k): x for k, x in e[5].items()}] for e in out])


D35 = {}
def sections(files, work):
    """writes <work>/a94x.tae and graph.json out of the class sections in files"""
    man = json.loads((MOTIONS/"manifest.json").read_text()); dumps = {}; copies = []
    for base, *_ in SETS.values():
        tool(TOOL, "binder-get", files/"chr/c0000.anibnd.dcx", TAE+base, work/f"a{base}.tae"); tool(OWN, "dump", work/f"a{base}.tae", work/f"a{base}.json"); dumps[base] = json.loads((work/f"a{base}.json").read_text())
    D35.clear(); D35.update(dumps[35]); specs = {}
    for w, (base, sec, *_) in SETS.items():
        D, anims = dumps[base], {}
        for a, (role, src, judge) in buttons(w).items():
            for two in (0, 1) if role != "guard" else (0,):
                o = 2000*two; x = anim(w, man, D, a+o, role, src+o, judge, two)
                if x: anims[a+o] = x
        specs[w] = anims; f = work/f"a{sec}.spec.json"; f.write_text(json.dumps(dict(donors={"a35": str(work/"a35.tae"), f"a{base}": str(work/f"a{base}.tae")}, anims=anims)))
        print(w, tool(OWN, "section", work/f"a{base}.tae", f, work/f"a{sec}.tae")); copies.append({"from": base, "to": sec, "anims": sorted(anims)})
    (work/"graph.json").write_text(json.dumps(dict(copies=copies))); return specs


def install(files, work):
    """sections, graph entries and clips into the stream folder `files`; does nothing when they are already in"""
    work.mkdir(parents=True, exist_ok=True); build_tool(); ani, beh, hi = (files/"chr"/n for n in ("c0000.anibnd.dcx", "c0000.behbnd.dcx", "c0000_a00_hi.anibnd.dcx"))
    tool(TOOL, "binder-get", beh, GRAPH, work/"graph_in.hkx"); have = tool(OWN, "clips", work/"graph_in.hkx", *(f"a{s[1]}_" for s in SETS.values())).split()
    n = [int(x) for x in have[1::2]]; assert not any(n) or all(n), have
    specs = sections(files, work)
    def put(): [tool(TOOL, "binder-set", ani, TAE+s[1], f"a{s[1]}.tae", work/f"a{s[1]}.tae") for s in SETS.values()]
    if any(n): put()
    if any(n): print("graph entries and clips are already in this stream (new clips need a fresh one: tools/weapons/block/stage.py)"); return specs
    print(tool(OWN, "graph", work/"graph_in.hkx", work/"graph.json", work/"graph.hkx")); tool(TOOL, "binder-replace", beh, GRAPH, work/"graph.hkx")
    shutil.copy2(hi, work/"hi_in.dcx"); print(tool(TOOL, "nr-append-anims", work/"hi_in.dcx", MOTIONS/"hkx", hi, work/"append.json")[-120:]); put(); return specs


def hit_rows(add, atk, beh):
    """own hit sets: copies of the native rows with our values; the frost weapons put the cold burst on what they hit"""
    n = 0
    for w, (_, _, native, own) in SETS.items():
        assert not any(100000000+own*1000 <= i < 100000000+own*1000+1000 for i in beh) and not any(own*1000 <= i < own*1000+1000 for i in atk), (w, "hit set taken")
        for name, h in HITS[w].items():
            for two in (0, 200):
                j = J[name]+two; src = 100000000+native*1000+j
                if src not in beh: assert name == "guard" and two, (w, name, two); continue
                ref = beh[src]["refId"]; assert ref in atk, (w, src); v = {f"atk{t}Correction": round(h["power"]*(1.08 if two else 1)) for t in ("Phys", "Mag", "Fire", "Thun", "Dark")}
                if h["push"]: v["knockbackDist"] = h["push"]
                if h["level"]: v["dmgLevel"] = h["level"]
                if h["poise"]: v["atkSuperArmorCorrection"] = float(h["poise"])
                if w in ("mistwalker", "frostner"): v["spEffectId1"] = BURST; assert atk[ref]["spEffectId1"] == -1, (w, name)
                add("AtkParam_Pc", own*1000+j, ref, **v, **h["shape"]); add("BehaviorParam_PC", 100000000+own*1000+j, src, variationId=own, refId=own*1000+j, **({"stamina": h["stamina"]} if h["stamina"] else {})); n += 1
    print(n, "hits of our own")
