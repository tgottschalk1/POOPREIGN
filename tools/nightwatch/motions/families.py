"""The motions of docs/GUNS_V2.md: new shots and reloads for every long gun, and two families that hold the gun differently:
"pistol" (one hand) and "launcher" (tube on the right shoulder). Built on clips.py: a family's version of a motion is the
long gun's body with other arms, or its own key poses. clips(family) -> role -> clip. rg: right hand off the grip (gun frame)."""
import numpy as np
import clips as base
from clips import keys, kick, s_, AIM, IDLE, PRONE, CROUCH
from rig import pose, OFF, MAGWELL
G = lambda v, k: v[OFF[k]]
mix = lambda a, b, k: a * (1 - k) + b * k
smooth = lambda x: (lambda u: u * u * (3 - 2 * u))(np.clip(x, 0, 1))
POUCH = (.17, .02, .06)
MAG = (MAGWELL[0], MAGWELL[1] - .02, -MAGWELL[2])                          # rig vectors are (x, y, -forward)

# ---- long guns ------------------------------------------------------------------------------------------------------
def pump(b, k=1.):
    """fore end back and forward again, a third of the way to the next shot (kCycleAt in gunner_rules.hpp)"""
    k1 = kick(b, .075 * k, 11 * k, 7 * k); k2 = kick(b, .03 * k, 6 * k, 3 * k)
    back = pose(kick(b, .012 * k, 4 * k, 1.5), lg=(0, .035, .205)); G(back, "gr")[2] += 6
    return keys(.8333333, [(0, b), (.05, k1), (.17, k2), (.29, back), (.33, back), (.46, pose(kick(b, .0, 1.5, 0), lg=(0, .035, .28))), (.8333333, b)], events={"shot": [0.], "pump": .29})
def bolt(b, k=1.):
    """right hand: off the grip, knob up, back, forward, down, on the grip. The left hand and the shoulder hold the gun"""
    k1 = kick(b, .085 * k, 12 * k, 8 * k); k2 = kick(b, .03 * k, 5 * k, 3 * k); h = pose(b); G(h, "gr")[2] += 7 * k; G(h, "gr")[1] += 1.5; G(h, "head")[1] -= 2
    kn = np.array([-.085, .062, .03]); up = np.array([-.075, .115, .03]); rear = np.array([0, 0, -.085])
    at = lambda p, d=0.: pose(h, rf=.6, rg=tuple(p), gp=tuple(np.array(G(h, "gp")) + [0, 0, d]))
    return keys(1.25, [(0, b), (.05, k1), (.17, k2), (.27, at(kn)), (.35, at(up)), (.46, at(up + rear, -.012)), (.50, at(up + rear, -.012)), (.62, at(up, .006)), (.71, at(kn)), (.86, pose(b)), (1.25, b)], events={"shot": [0.], "bolt": .4375})
def revolver(b, k=1.):
    k1 = kick(b, .05 * k, 24 * k, 6 * k); G(k1, "gp")[1] += .035 * k; k2 = kick(b, .022 * k, 11 * k, 3 * k); G(k2, "gp")[1] += .015 * k; G(k2, "gr")[2] -= 5
    return keys(.45, [(0, b), (.05, k1), (.17, k2), (.32, kick(b, .0, -1.2, 0)), (.45, b)], events={"shot": [0.]})
def prone_reload():
    lo = pose(PRONE, gp=(-.09, -.01, .30), gr=(10, 6, 24), head=(6, -2, 0)); at = pose(lo, lg=MAG); out = pose(lo, lg=(.05, MAG[1] - .02, MAG[2] - .02), gr=(10, 8, 30))
    get = pose(lo, lw=1, lh=(.27, .20, .07), lg=MAG, gr=(10, 7, 28), head=(12, -8, 0)); hit = pose(at, gp=(-.09, .002, .30), gr=(9, 4, 22)); bo = (-.075, .10, .05)
    r = lambda d=0.: pose(PRONE, gp=(-.10, -.02, .30), rf=.6, rg=(bo[0], bo[1], bo[2] + d), gr=(0, 0, 8))
    return keys(2.8, [(0, PRONE), (.35, lo), (.58, at), (.78, out), (1.15, get), (1.35, get), (1.75, out), (1.98, hit), (2.10, at), (2.30, r()), (2.42, r(-.08)), (2.52, r()), (2.8, PRONE)], events={"mag_out": .62, "mag_in": 1.98})
def belt():
    """cover up, box off, new box on, belt over the feed, cover shut (loaded), charging handle"""
    lo = pose(AIM, gp=(-.10, -.22, .22), gr=(12, 6, 10), head=(6, 28, -2), chest=(-5, 11, 0), rot=(-22, 10, 0)); cov = pose(lo, lf=1, lg=(.02, .15, .17)); up = pose(cov, lg=(.03, .27, .10), gr=(12, 9, 8))
    box = pose(lo, lg=(.075, -.03, .112), gr=(12, 8, 2)); off = pose(box, lg=(.18, -.14, .06), gr=(12, 9, 0)); bag = pose(lo, lw=1, lh=POUCH, lg=(.075, -.03, .112), head=(12, 34, 0), gr=(12, 9, 4))
    laid = pose(lo, lf=1, lg=(.05, .125, .112), gr=(12, 5, 14)); laid2 = pose(laid, lg=(-.01, .13, .12)); shut = pose(cov, lg=(.0, .145, .17), gp=(-.10, -.24, .215), gr=(12, 3, 9))
    ch = lambda d=0.: pose(AIM, gp=(-.108, -.13, .215), gr=(4, 2, 6), rf=.6, rg=(-.08, .10, .05 + d), head=(0, 12, -4))
    return keys(5.2, [(0, AIM), (.42, lo), (.72, cov), (.98, up), (1.35, box), (1.65, off), (2.0, bag), (2.25, bag), (2.65, off), (2.92, box), (3.05, box), (3.35, laid), (3.55, laid2), (3.80, up), (4.0, shut), (4.12, shut), (4.42, ch()), (4.58, ch(-.085)), (4.72, ch()), (5.2, AIM)],
                events={"cover_up": .98, "box_out": 1.4, "box_in": 2.95, "loaded": 4.0, "bolt": 4.58})
def breaks():
    """the muzzle drops, two cases come out of the breech, two go in, a flick shuts it"""
    lo = pose(AIM, gp=(-.10, -.15, .24), gr=(14, -30, 8), head=(6, 26, -2), chest=(-5, 10, 0)); br = pose(lo, lf=1, lg=(.015, .115, .06)); out = pose(br, lg=(.06, .20, -.03), gr=(14, -27, 10))
    bag = pose(lo, lw=1, lh=POUCH, lg=(.015, .115, .06), head=(12, 34, 0)); near = pose(br, lg=(.02, .15, .01)); seat = pose(br, lg=(.01, .11, .075), gp=(-.10, -.165, .24)); fore = pose(lo, gr=(12, -26, 6))
    flick = pose(AIM, gp=(-.10, -.12, .225), gr=(3, 9, 2), head=(0, 12, -4))
    return keys(2.2, [(0, AIM), (.24, lo), (.42, br), (.56, out), (.86, bag), (.96, bag), (1.22, near), (1.34, seat), (1.44, fore), (1.60, flick), (1.74, pose(AIM, gp=(-.112, -.09, .215), gr=(0, 1, 0))), (2.2, AIM)], events={"open": .24, "cases_out": .5, "shells_in": 1.34, "shut": 1.6})
def cylinder(b, one):
    """muzzle up, the cases fall, muzzle down, fresh rounds, cylinder shut. Afterwards the left hand goes back to where b has it"""
    f = dict(lw=0, lf=1) if one else dict(lf=1); up = pose(b, gp=(-.06, -.07, .30), gr=(16, 58, 12), head=(4, 14, 0), lg=(.05, .06, .06), **f); push = pose(up, lg=(.035, .06, .115), gr=(16, 66, 12)); hit = pose(up, lg=(.035, .06, .08))
    dn = pose(b, gp=(-.06, -.17, .36), gr=(16, -14, 14), head=(6, 24, 0), lg=(.045, .075, .02), **f); bag = pose(dn, lw=1, lh=POUCH, head=(12, 34, 0)); near = pose(dn, lg=(.05, .13, -.04)); seat = pose(dn, lg=(.035, .085, .02))
    shut = pose(b, gp=(-.08, -.08, .32), gr=(6, 6, 0), lg=(.045, .06, .06), head=(2, 10, 0), **f)
    return keys(2.7, [(0, b), (.30, pose(up, gr=(14, 30, 10))), (.48, up), (.62, push), (.74, hit), (1.02, pose(bag, gr=(16, -10, 14))), (1.22, bag), (1.60, near), (1.76, seat), (1.88, seat), (2.10, shut), (2.20, pose(shut, gr=(4, 3, 0))), (2.7, b)], events={"cases_out": .62, "rounds_in": 1.76, "loaded": 2.1})

# ---- one hand -------------------------------------------------------------------------------------------------------
P_ARM = dict(lw=1, er=(-.7, -1, 0))
P_IDLE = pose(IDLE, rot=(-6, 2, 0), chest=(2, 5, 0), head=(0, 3, 0), gp=(-.20, -.40, .24), gr=(4, -40, 0), lh=(.27, -.03, .07), el=(.5, -.3, -1), **P_ARM)
P_AIM = pose(AIM, rot=(4, 6, 0), chest=(12, 5, 0), head=(0, 3, -3), gp=(-.11, .005, .50), gr=(0, 0, 0), lh=(.13, .22, .20), el=(.8, -1, -.2), **P_ARM)
P_PRONE = pose(PRONE, gp=(-.09, .00, .45), gr=(0, 0, 0), lw=1, lh=(.23, .78, .16), el=(1, -.35, .1))
ARM_KEYS = ("gp", "gr", "er", "el")
def one_hand(c, a, b, da, db, w):
    """clip c with the arms of a family: a, b long-gun base poses and da, db the family's; w(t) goes from pair a to pair b"""
    v = np.array(c["v"], float); out = v.copy()
    for i, t in enumerate(c["t"]):
        k = w(t); d = mix(da - a, db - b, k); own = mix(da, db, k); lw = G(v[i], "lw")[0]
        for n in ("rot", "chest", "head", *ARM_KEYS): out[i][OFF[n]] += G(d, n)
        own[OFF["lh"]] += np.sin(np.pi * k) * np.array([.17, .0, .10])       # round the shoulder, not through it
        out[i][OFF["lh"]] = G(own, "lh") * (1 - lw) + G(v[i], "lh") * lw; out[i][OFF["lw"]] = 1
    return {**c, "v": out}
def pistol():
    L = base.clips(); P = {}; one = lambda t: 1.; nil = lambda t: 0.
    P["idle"] = one_hand(L["idle"], IDLE, IDLE, P_IDLE, P_IDLE, nil); P["throw_beacon"] = one_hand(L["throw_beacon"], IDLE, IDLE, P_IDLE, P_IDLE, nil); P["throw_beacon"]["v"][:, OFF["gr"].start] *= 1.25
    for r in ("aim", "walk_f", "walk_b", "walk_l", "walk_r"): P[r] = one_hand(L[r], AIM, AIM, P_AIM, P_AIM, nil)
    for k in "fblr": P["dive_" + k] = one_hand(L["dive_" + k], AIM, PRONE, P_AIM, P_PRONE, lambda t: smooth(t / .2))
    for k in "fblr": G2 = P["dive_" + k]["v"]; G2[:, OFF["rot"]] -= (P_AIM - AIM)[OFF["rot"]] * (1 - smooth(P["dive_" + k]["t"] / .2))[:, None]; G2[:, OFF["chest"]] -= (P_AIM - AIM)[OFF["chest"]] * (1 - smooth(P["dive_" + k]["t"] / .2))[:, None]
    for r in ("prone_idle", "prone_crawl"): P[r] = one_hand(L[r], PRONE, PRONE, P_PRONE, P_PRONE, one)
    v = P["prone_crawl"]["v"]; u = P["prone_crawl"]["t"] / .9; v[:, OFF["lh"]] += np.stack([0 * u, .07 * np.sin(2 * np.pi * u), -.03 * np.clip(np.cos(2 * np.pi * u), 0, 1)], 1)
    for r in ("prone_roll_l", "prone_roll_r"):
        c = P[r] = one_hand(L[r], PRONE, PRONE, P_PRONE, P_PRONE, one); k = c["tuck"][:, None]
        c["v"][:, OFF["gp"]] -= k * (P_PRONE - PRONE)[OFF["gp"]]; c["v"][:, OFF["lh"]] = c["v"][:, OFF["lh"]] * (1 - k) + k * np.array([.07, .44, .21]); c["v"][:, OFF["el"]] = c["v"][:, OFF["el"]] * (1 - k) + k * np.array([1, -.7, 0])
    P["prone_up"] = one_hand(L["prone_up"], PRONE, AIM, P_PRONE, P_AIM, lambda t: smooth((t - .05) / .4))
    P["fire_revolver"] = revolver(P_AIM); P["reload_revolver"] = cylinder(P_AIM, True)
    P["fire_heavy"] = keys(.4, [(0, P_AIM), (.04, kick(P_AIM, .035, 10, 3)), (.13, kick(P_AIM, .013, 4, 1.2)), (.26, kick(P_AIM, 0, -.6, 0)), (.4, P_AIM)], events={"shot": [0.]})
    P["prone_fire"] = base.auto(P_PRONE, 3, .9)
    def mag(b, lo, pouch, dur, head):
        m = (.0, -.115, -.022); lo = pose(lo, lf=1); at = pose(lo, lw=0, lg=m); out = pose(lo, lw=0, lg=(.03, -.20, -.03)); bag = pose(lo, lh=pouch, lg=m, **head); hit = pose(at, gp=tuple(np.array(G(lo, "gp")) + [0, .015, 0])); sl = lambda d=0.: pose(lo, lw=0, lg=(.03, .085, -.01 + d), gr=(8, 4, 4))
        return keys(dur, [(0, b), (.16 * dur, lo), (.26 * dur, out), (.42 * dur, bag), (.48 * dur, bag), (.63 * dur, out), (.71 * dur, hit), (.75 * dur, at), (.82 * dur, sl()), (.87 * dur, sl(-.035)), (dur, b)], events={"mag_out": .2 * dur, "mag_in": .71 * dur, "slide": .87 * dur})
    P["reload_mag"] = mag(P_AIM, pose(P_AIM, gp=(-.07, -.10, .31), gr=(18, 16, 20), head=(4, 18, -2)), POUCH, 1.25, dict(head=(8, 26, 0)))
    P["prone_reload"] = mag(P_PRONE, pose(P_PRONE, gp=(-.06, .03, .36), gr=(16, 12, 22), head=(6, -2, 0), el=(1, -.6, .1)), (.27, .20, .07), 1.9, dict(head=(10, -6, 0)))
    return P

# ---- on the shoulder --------------------------------------------------------------------------------------------------
SUP = (0, .01, .20)
L_AIM = pose(AIM, rot=(-14, 6, 0), chest=(-4, 4, 0), head=(-2, 3, 6), gp=(-.18, -.005, .185), er=(-.9, -1, 0), lg=SUP, el=(.35, -1, .1))
L_IDLE = pose(IDLE, rot=(-12, 3, 0), chest=(-3, 4, 0), head=(4, 2, 4), gp=(-.185, -.015, .165), gr=(4, 14, 0), lg=SUP, el=(.35, -1, .1))
L_PRONE = pose(PRONE, gp=(-.20, -.005, .27), lg=SUP, head=(0, 4, -2))
def launcher():
    L = base.clips(); P = {}
    def fam(c, a, b, da, db, w):
        v = np.array(c["v"], float)
        for i, t in enumerate(c["t"]):
            d = mix(da - a, db - b, w(t))
            for n in ("rot", "chest", "head", "lg", *ARM_KEYS): v[i][OFF[n]] += G(d, n)
        return {**c, "v": v}
    one = lambda t: 1.; nil = lambda t: 0.
    P["idle"] = fam(L["idle"], IDLE, IDLE, L_IDLE, L_IDLE, nil); P["throw_beacon"] = fam(L["throw_beacon"], IDLE, IDLE, L_IDLE, L_IDLE, nil)
    for v in P["throw_beacon"]["v"]:                                      # the tube stays on the shoulder and turns with it
        y = G(v, "rot")[0] + G(v, "chest")[0] - (-15); v[OFF["gp"]] = base.turn(*G(L_IDLE, "gp"), y); v[OFF["gr"]] = (G(L_IDLE, "gr")[0] + y, 14, 0)
    for r in ("aim", "walk_f", "walk_b", "walk_l", "walk_r"): P[r] = fam(L[r], AIM, AIM, L_AIM, L_AIM, nil)
    for k in "fblr": P["dive_" + k] = fam(L["dive_" + k], PRONE, PRONE, L_PRONE, L_PRONE, one)
    for r in ("prone_idle", "prone_crawl"): P[r] = fam(L[r], PRONE, PRONE, L_PRONE, L_PRONE, one)
    for r in ("prone_roll_l", "prone_roll_r"):
        c = P[r] = fam(L[r], PRONE, PRONE, L_PRONE, L_PRONE, one); c["v"][:, OFF["gp"]] -= c["tuck"][:, None] * (L_PRONE - PRONE)[OFF["gp"]]
    P["prone_up"] = fam(L["prone_up"], PRONE, AIM, L_PRONE, L_AIM, lambda t: smooth((t - .05) / .4))
    def shove(b, k):
        k1 = kick(b, .035 * k, 7 * k, 6 * k); G(k1, "pel")[2] -= .03 * (k == 1); k2 = kick(b, .024 * k, 5 * k, 4 * k); return k1, k2
    k1, k2 = shove(L_AIM, 1); P["fire_heavy"] = keys(.75, [(0, L_AIM), (.06, k1), (.22, k2), (.5, kick(L_AIM, 0, -.6, 0)), (.75, L_AIM)], events={"shot": [0.]})
    k1, k2 = shove(L_PRONE, .6); P["prone_fire"] = keys(.6, [(0, L_PRONE), (.05, k1), (.18, k2), (.42, L_PRONE), (.6, L_PRONE)], loop=True, events={"shot": [0.]})
    # loading from the front: tube off the shoulder, mouth up and close, round out of the bag, into the mouth, pushed home
    def load(b, low, pouch, mouth, dur, head):
        low = pose(low, lf=1); q = pose(low, lg=(mouth[0], mouth[1], mouth[2] + .10)); far = pose(low, lg=(mouth[0] + .10, mouth[1] - .02, mouth[2] + .06)); home = pose(low, lg=mouth); bag = pose(low, lw=1, lh=pouch, lg=(mouth[0], mouth[1], mouth[2] + .10), **head)
        return keys(dur, [(0, b), (.13 * dur, low), (.31 * dur, bag), (.37 * dur, bag), (.52 * dur, far), (.61 * dur, q), (.75 * dur, home), (.79 * dur, home), (.87 * dur, low), (dur, b)], events={"in": .75 * dur})
    P["reload_mag"] = load(L_AIM, pose(L_AIM, gp=(-.10, -.34, .13), gr=(16, 40, 10), head=(4, 22, 0), chest=(-6, 10, 0)), (.20, .04, -.02), (.02, .13, .36), 3.6, dict(head=(14, 32, 0)))
    P["prone_reload"] = load(L_PRONE, pose(L_PRONE, gp=(-.12, .00, .22), gr=(14, 6, 20), head=(6, 0, 0)), (.42, .66, .14), (.05, .13, .30), 3.6, dict(head=(12, -6, 0)))
    for r in ("reload_shell_in", "reload_shell_one", "reload_shell_out"): P[r] = fam(L[r], AIM, AIM, L_AIM, L_AIM, nil)     # no launcher loads single shells: spare ids
    return P

def clips(family="long"):
    if family == "pistol": return {k: {**c, "gun": "pistol"} for k, c in pistol().items()}
    if family == "launcher": return {k: {**c, "gun": "launcher"} for k, c in launcher().items()}
    P = base.clips(); P["fire_pump"], P["prone_pump"] = pump(AIM), pump(PRONE, .6); P["fire_bolt"], P["prone_bolt"] = bolt(AIM), bolt(PRONE, .6)
    P["fire_revolver"] = revolver(AIM, .6); P["prone_reload"], P["reload_belt"], P["reload_break"], P["reload_revolver"] = prone_reload(), belt(), breaks(), cylinder(AIM, False)
    return P

def jobs(doc):
    """data/nightwatch_ids.json -> key: (family or None, role, id). Data of the first version has no fire_bolt: its two sets keep the
    long guns' poses with another place for the left hand (make.py HANDLE)."""
    out = {r: (None, r, i) for r, i in doc.get("clips", {}).items()}; seen = {i: r for r, i in doc.get("clips", {}).items()}
    for gun, own in doc.get("gun_clips", {}).items():
        fam = gun if "fire_bolt" not in doc["clips"] else "pistol" if gun in ("ar_curfew", "ar_ironvow") else "launcher"
        for r, i in own.items():
            k = f"{r}@{fam}"
            if i in seen and seen[i] != k: raise SystemExit(f"{gun}: {r} has id {i}, which is {seen[i]}")
            if k in out and out[k][2] != i: raise SystemExit(f"{gun}: {r} has id {i}, the other gun of its family {out[k][2]}")
            seen[i] = k; out[k] = (fam, r, i)
    return out
