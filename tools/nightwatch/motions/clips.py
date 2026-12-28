"""Every Nightwatch motion as key poses (rig.py parameters) or a periodic function. clip(role) -> times, params, root, meta.
Poses are written in the frame of the moving root; feet that must stay planted are written in world space ("w" keys)."""
import numpy as np
from scipy.interpolate import PchipInterpolator
from rig import pose, OFF, DEFAULT, MAGWELL, BOLT
FPS = 30
A = lambda v, k: v[OFF[k]]
def way(u): u = np.clip(u, 0, 1); return 1.4 * u - .4 * u * u      # the controller's own travel curve (gunner_rules.hpp)

IDLE = pose(pel=(0, .925, 0), rot=(-22, 3, 0), chest=(-4, 5, 0), head=(0, 2, 0), fl=(.13, .11, .13), fr=(-.13, .11, -.13), fla=(6, 0), fra=(-32, 0),
            gp=(-.10, -.30, .15), gr=(22, -24, 0))
AIM = pose(pel=(0, .87, 0), rot=(-26, 8, 0), chest=(-8, 6, -2), head=(-2, 3, -7), fl=(.13, .11, .20), fr=(-.14, .11, -.20), fla=(4, 0), fra=(-38, 0),
           gp=(-.115, -.075, .215), gr=(0, 0, 0))
PRONE = pose(pel=(0, .155, 0), rot=(0, 84, 0), chest=(0, -26, 0), head=(0, 4, -4), fl=(.16, .105, -.853), fr=(-.16, .105, -.853), fla=(18, 146), fra=(-18, 146),
             kl=(.3, -1, 0), kr=(-.3, -1, 0), kw=1, gp=(-.10, -.03, .31), gr=(0, 0, 0), el=(.7, -1, .1), er=(-1, -.75, -.1), ew=1)
CROUCH = pose(AIM, pel=(0, .70, -.04), rot=(-12, 34, 0), chest=(0, 8, 0), head=(0, 8, 0), fl=(.13, .11, .20), fr=(-.13, .15, -.24), fra=(-15, 24), toe=(0, 24), gp=(-.08, -.16, .21), gr=(6, -8, 0))

def keys(dur, ks, root=None, loop=False, **meta):
    n = round(dur * FPS); t = np.linspace(0, dur, n + 1); T = np.array([k[0] for k in ks]); Vv = np.array([k[1] for k in ks])
    v = PchipInterpolator(T, Vv, axis=0)(t); r = np.zeros((n + 1, 2)) if root is None else np.array([root(x) for x in t])
    return dict(t=t, v=v, root=r, dur=dur, loop=loop, **meta)
def periodic(dur, f, vel=(0, 0), **meta):
    n = round(dur * FPS); t = np.linspace(0, dur, n + 1); v = np.array([f(x / dur) for x in t]); v[-1] = v[0]
    return dict(t=t, v=v, root=np.outer(t, vel), dur=dur, loop=True, **meta)
s_ = lambda u, k=1, p=0.: np.sin(2 * np.pi * (k * u + p))

def idle(u):
    b = s_(u); return pose(IDLE, pel=(.006 * s_(u, 1, .25), .925 + .004 * b, 0), chest=(-4 + .8 * s_(u, 1, .1), 5 - 1.6 * b, 0), gp=(-.10, -.30 + .006 * b, .15), gr=(22, -24 + 1.2 * s_(u, 1, .9), 0), head=(3 * s_(u, 1, .3), 2, 0))
def aim(u, base=AIM):
    b = s_(u); v = base.copy(); A(v, "pel")[1] += .003 * b; A(v, "chest")[1] -= .8 * b; A(v, "gp")[1] += .0025 * b; A(v, "gr")[1] += .25 * s_(u, 1, .2); return v
def charge(u):
    v = aim(u); A(v, "pel")[1] -= .02; A(v, "gp")[2] -= .012; A(v, "gp")[0] += .0012 * s_(u, 5); A(v, "gp")[1] += .0012 * s_(u, 4, .3); A(v, "head")[1] += 2; return v

def step(u, half, duty, lift):
    """foot along the travel line (-half..half) and its height; stance = ground speed exactly"""
    u = u % 1.
    if u < duty: return half - 2 * half * u / duty, 0., 0.
    q = (u - duty) / (1 - duty); slope = -2 * half / duty * (1 - duty)      # cubic back to the front, leaving and landing at ground speed
    h00, h10, h01, h11 = 2*q**3 - 3*q*q + 1, q**3 - 2*q*q + q, -2*q**3 + 3*q*q, q**3 - q*q
    return h00 * -half + h10 * slope * .6 + h01 * half + h11 * slope * .6, lift * np.sin(np.pi * q) ** .75, q
def walk(kind, dur, speed=3.0):
    side = kind in "lr"; sg = {"f": 1, "b": -1, "l": 1, "r": -1}[kind]; duty = .5 if side else .46; half = speed * dur * duty / 2
    def f(u):
        v = AIM.copy(); lean = 5 if kind == "f" else -5 if kind == "b" else 0
        v[OFF["pel"]] = (0, (.845 if side else .825) - .018 * np.cos(4 * np.pi * (u - duty / 2)), 0); v[OFF["rot"]] = (-20, 8 + lean, (4 * sg if side else 1.5 * s_(u)))
        for foot, ang, ph, tb in (("fl", "fla", 0., 0), ("fr", "fra", .5, 1)):
            d, h, q = step(u + ph, half, duty, .10 if side else .12); h += 0 if side else .135 * np.sin(np.radians((38 if kind == 'f' else 22) * np.sin(np.pi * q) * (1 - q if kind == 'f' else q))); l0 = .11 if foot == "fl" else -.11
            if side: v[OFF[foot]] = (l0 * .8 + sg * d, .11 + h, .13 if foot == "fl" else -.13)
            else: v[OFF[foot]] = (l0, .11 + h, sg * d)
            v[OFF[ang]] = ((2 if foot == "fl" else -14), (0 if side else (38 if kind == "f" else 22) * np.sin(np.pi * q) ** 1 * (1 - q if kind == "f" else q)))
        v[OFF["gp"]] = np.array(A(AIM, "gp")) + (.004 * s_(u), .006 * s_(u, 2, .1), 0); return v
    vel = {"f": (0, speed), "b": (0, -speed), "l": (speed, 0), "r": (-speed, 0)}[kind]
    return periodic(dur, f, vel, steps=[round(dur * x, 3) for x in ((0, .5))])

def kick(v, back, up, sh):  # recoil: the gun drives back into the shoulder and tips up, the chest takes it
    w = v.copy(); A(w, "gp")[2] -= back; A(w, "gp")[1] += back * .25; A(w, "gr")[1] += up; A(w, "chest")[1] -= sh; A(w, "head")[1] -= sh * .4; return w
def auto(base, shots=3, k=1.):
    d = shots / 9; ks = []
    for i in range(shots): ks += [(i / 9, base), (i / 9 + .034, kick(base, .022 * k, 1.5 * k, 1.6 * k))]
    return keys(d, ks + [(d, base)], loop=True, events={"shot": [round(i / 9, 3) for i in range(shots)]})

def turn(l, u, f, yaw): a = np.radians(yaw); return (l * np.cos(a) + f * np.sin(a), u, f * np.cos(a) - l * np.sin(a))   # a grip offset swung to the left
def dive(kind):
    D = 4.5; dirv = {"f": (0, 1), "b": (0, -1), "l": (1, 0), "r": (-1, 0)}[kind]; T = .55; root = lambda t: tuple(D * way(t / T) * np.array(dirv))
    def w(t, p): r = root(t); return (p[0] - r[0], p[1], p[2] - r[1])        # planted in the world -> root frame
    if kind == "f":
        c = CROUCH
        ks = [(0, c),
              (.067, pose(c, pel=(0, .71, -.26), rot=(-4, 58, 0), head=(0, 12, 0), fr=w(.067, (-.12, .20, -.24)), fra=(-10, 58), toe=(0, 40), fl=w(.067, (.12, .24, .02)), fla=(4, 50), gp=(-.09, -.10, .22), gr=(2, -2, 0))),
              (.20, pose(c, pel=(0, .74, -.12), rot=(0, 90, 0), chest=(0, -12, 0), head=(0, 10, 0), fl=(.10, .80, -.98), fr=(-.10, .72, -.985), fla=(5, 150), fra=(-5, 150), kl=(.2, 0, 1), gp=(-.10, -.05, .33), gr=(0, 0, 0), er=(-1, -.7, 0))),
              (.33, pose(PRONE, pel=(0, .47, -.02), rot=(0, 93, 0), chest=(0, -22, 0), fl=(.12, .60, -.875), fr=(-.12, .54, -.875)))]
    elif kind == "b":   # springs back off both feet, legs shoot out behind, the chest drops: still facing the enemy
        c = CROUCH
        ks = [(0, pose(c, rot=(-8, 22, 0), pel=(0, .66, -.06))),
              (.067, pose(c, pel=(0, .72, .30), rot=(-4, 30, 0), fl=w(.067, (.13, .17, .20)), fr=w(.067, (-.13, .13, -.10)), fla=(4, 14), fra=(-10, 6), toe=(14, 6), gp=(-.09, -.10, .22), gr=(0, -4, 0))),
              (.20, pose(c, pel=(0, .76, .14), rot=(0, 72, 0), chest=(0, -10, 0), head=(0, 8, 0), fl=(.13, .60, -.66), fr=(-.13, .68, -.66), fla=(8, 120), fra=(-8, 128), gp=(-.10, -.06, .30), gr=(0, -2, 0), er=(-1, -.7, 0))),
              (.33, pose(PRONE, pel=(0, .47, .04), rot=(0, 86, 0), chest=(0, -24, 0), fl=(.14, .42, -.80), fr=(-.14, .46, -.80)))]
    else:
        s = 1 if kind == "l" else -1; near, far = ("fl", "fr") if s > 0 else ("fr", "fl"); na, fa = near + "a", far + "a"; c = CROUCH
        side = lambda a, b, e: (s * a, b, e)
        ks = [(0, pose(c, pel=side(-.02, .70, -.03), rot=(s * 14, 26, s * 10), head=(s * 14, 8, 0))),
              (.067, pose(c, pel=side(-.36, .70, -.07), rot=(s * 34, 46, s * 24), head=(s * 20, 10, 0), **{far: w(.067, side(-.03, .22, -.12)), fa: (s * 34, 52), near: w(.067, side(.10, .27, -.02)), na: (s * 30, 40)}, toe=(30, 30), gp=(.07, -.06, .30) if s > 0 else turn(-.09, -.10, .24, -30), gr=(27 if s > 0 else -24, 0, 0))),
              (.20, pose(c, pel=side(-.10, .75, -.08), rot=(s * 48, 88, s * 6), chest=(-27 if s > 0 else 0, -10, 0), head=(s * 14, 8, 0), **{near: side(-.67, .74, -.63), far: side(-.78, .80, -.48), na: (s * 48, 150), fa: (s * 48, 150)}, gp=(.08, -.06, .305) if s > 0 else turn(-.10, -.05, .31, -40), gr=(36 if s > 0 else -34, 0, 0), er=(-1, -.7, 0))),
              (.33, pose(PRONE, pel=side(-.02, .47, -.03), rot=(s * 34, 91, s * 8), chest=(-14 if s > 0 else 0, -22, 0), head=(s * 6, 5, 0), **{near: side(-.30, .52, -.80), far: side(-.58, .62, -.66), na: (s * 40, 148), fa: (s * 34, 148)}, gp=(.09, -.06, .30) if s > 0 else turn(-.10, -.04, .31, -27), gr=(29 if s > 0 else -24, 0, 0)))]
    land = pose(PRONE, pel=(0, .185, 0), rot=(0 if kind in "fb" else (10 if kind == "l" else -10), 88, 0), chest=(0, -21, 0), head=(0, 9, -3), gp=(-.10, -.02, .30), gr=(0, 2, 0))
    if kind in "fb": land[OFF["fl"]] = (.15, .30, -.825); land[OFF["fr"]] = (-.15, .27, -.825)
    else: q = 1 if kind == "l" else -1; land[OFF["fl"]] = (.17 - .17 * q, .24, -.82); land[OFF["fr"]] = (-.17 - .17 * q, .24, -.82)
    ks += [(.42, land), (T, PRONE)]
    # knee poles: body frame in flight, world on the ground, both point the same way there
    for t, v in ks: 
        if t < .3: v[OFF["kw"]] = 0
    return keys(T, ks, root, events={"push_off": .067, "safe_from": .05, "safe_to": .35, "land": .42}, distance=D)

def roll(kind):
    s = 1 if kind == "l" else -1; T = .45; root = lambda t: (s * 2.2 * way(t / T), 0); n = round(T * FPS); t = np.linspace(0, T, n + 1); out = []
    for x in t:
        u = x / T; e = u * u * (3 - 2 * u) * .75 + u * .25; k = np.clip(min(u, 1 - u) / .25, 0, 1); k = k * k * (3 - 2 * k)   # k: how tucked
        a = pose(PRONE, pel=(0, .165, 0), rot=(0, 90, s * 0), chest=(0, -6, 0), head=(0, 35, 0), fl=(.07, .13, -.845), fr=(-.07, .13, -.845), fla=(0, 158), fra=(0, 158), gp=(-.06, -.05, .33), gr=(0, 0, 0), kw=0, kl=(.1, 0, 1), kr=(-.1, 0, 1), el=(1, -.7, 0), er=(-1, -.7, 0))
        v = PRONE * (1 - k) + a * k; v[OFF["kw"]] = 0 if k > .3 else 1; out.append((v, e * 360 * s, k))
    return dict(t=t, v=np.array([o[0] for o in out]), spin=np.array([o[1] for o in out]), tuck=np.array([o[2] for o in out]), root=np.array([root(x) for x in t]), dur=T, loop=False, events={"safe_from": .05, "safe_to": .30}, distance=2.2)

def crawl(u, dur=.9, speed=1.2):
    v = PRONE.copy(); duty = .55; half = speed * dur * duty / 2; b = s_(u)
    v[OFF["pel"]] = (.025 * b, .165 + .008 * s_(u, 2), .0); v[OFF["rot"]] = (7 * b, 84, 7 * b); v[OFF["chest"]] = (-8 * b, -26, -5 * b)
    for foot, ang, ph, sg in (("fl", "fla", 0., 1), ("fr", "fra", .5, -1)):
        d, h, q = step(u + ph, half, duty, .035); bend = (d + half) / (2 * half)   # 1 = knee drawn up
        v[OFF[foot]] = (sg * (.19 + .10 * bend), .105 + h, -.80 + (d + half) * 1.0); v[OFF[ang]] = (sg * (20 + 22 * bend), 140 - 8 * bend)
    v[OFF["kl"]] = (1, -.25, .3); v[OFF["kr"]] = (-1, -.25, .3); v[OFF["gp"]] = (-.10 + .02 * b, -.02 + .012 * s_(u, 2, .2), .320 + .008 * s_(u, 1, .1)); v[OFF["gr"]] = (3 * b, 3, 2 * b); return v

def clips():
    P = {}
    P["dive_f"], P["dive_b"], P["dive_l"], P["dive_r"] = (dive(k) for k in "fblr")
    P["prone_roll_l"], P["prone_roll_r"] = roll("l"), roll("r")
    P["idle"] = periodic(2.4, idle); P["aim"] = periodic(2.0, aim); P["charge_loop"] = periodic(1.2, charge)
    P["prone_idle"] = periodic(2.4, lambda u: aim(u, PRONE)); P["prone_crawl"] = periodic(.9, crawl, (0, 1.2))
    P["walk_f"], P["walk_b"], P["walk_l"], P["walk_r"] = walk("f", .6), walk("b", .6), walk("l", .5333333), walk("r", .5333333)
    P["fire_auto"] = auto(AIM); P["prone_fire"] = auto(PRONE, 3, .6)
    k1 = kick(AIM, .075, 11, 7); A(k1, "pel")[2] -= .035; A(k1, "rot")[1] -= 4; k2 = kick(AIM, .03, 5, 3); A(k2, "pel")[2] -= .02
    P["fire_heavy"] = keys(.6, [(0, AIM), (.05, k1), (.20, k2), (.42, kick(AIM, -.004, -.8, -.5)), (.6, AIM)], events={"shot": [0.0]})
    P["fire_charged"] = P["fire_heavy"]   # same motion, own id: its bullet event carries the charged judge
    P["prone_fire_charged"] = keys(.5, [(0, PRONE), (.05, kick(PRONE, .045, 5, 3)), (.18, kick(PRONE, .02, 2, 1.2)), (.5, PRONE)], events={"shot": [0.0]})
    # magazine: tip the gun, left hand to the well, down to the belt pouch, back up, seat it, work the bolt, shoulder
    lo = pose(AIM, gp=(-.10, -.17, .20), gr=(14, 14, 16), head=(6, 24, -4), chest=(-6, 9, 0)); pouch = (.17, .02, .06); mg = tuple(np.array([MAGWELL[0], MAGWELL[1] - .02, -MAGWELL[2]])); bo = (BOLT[0] + .06, BOLT[1], -BOLT[2])
    pull = pose(lo, gp=(-.10, -.18, .20), gr=(15, 17, 18), lg=(mg[0], mg[1] - .09, mg[2] - .01)); at = pose(lo, lg=mg); hit = pose(at, gp=(-.10, -.155, .20), gr=(13, 11, 15))
    P["reload_mag"] = keys(2.0, [(0, AIM), (.28, lo), (.45, at), (.60, pull), (.90, pose(lo, lg=mg, lw=1, lh=pouch, head=(14, 34, 0), gr=(14, 18, 18))), (1.00, pose(lo, lg=mg, lw=1, lh=pouch, head=(14, 34, 0), gr=(14, 18, 18))),
                             (1.25, pull), (1.36, hit), (1.44, at), (1.58, pose(lo, lg=bo, gr=(10, 8, 8))), (1.68, pose(lo, lg=(bo[0], bo[1], bo[2] - .09), gr=(10, 10, 9), gp=(-.10, -.17, .19))), (1.76, pose(lo, lg=bo, gr=(8, 6, 6), gp=(-.105, -.14, .20))), (2.0, AIM)],
                       events={"mag_out": .52, "mag_in": 1.36, "bolt": 1.68})
    sh = pose(lo, gr=(16, 10, 34), gp=(-.10, -.19, .19)); port = pose(sh, lg=(.0, -.045, .10)); bag = pose(sh, lg=(.0, -.06, .10), lw=1, lh=pouch, head=(10, 30, 0))
    P["reload_shell_in"] = keys(.4, [(0, AIM), (.22, pose(sh, lg=(.02, .0, .2), lw=.35, lh=pouch)), (.4, bag)])
    seat = pose(port, gp=(-.10, -.18, .195), gr=(16, 12, 33), lg=(.0, -.04, .135))
    P["reload_shell_one"] = keys(.5, [(0, bag), (.24, port), (.33, seat), (.38, port), (.5, bag)], loop=True, events={"shell_in": .33})
    P["reload_shell_out"] = keys(.35, [(0, bag), (.16, pose(lo, lg=(0, .02, .22), lw=.15, lh=pouch)), (.35, AIM)])
    # up: hands push, one knee under, rise into the aim stance
    P["prone_up"] = keys(.45, [(0, pose(PRONE, kl=(.5, -.6, .2), kr=(-.4, -.8, .2))), (.12, pose(PRONE, pel=(0, .35, -.05), rot=(-4, 66, 0), chest=(0, -8, 0), fl=(.18, .24, -.42), fr=(-.16, .19, -.79), fla=(14, 70), fra=(-20, 110), kl=(.7, -.2, 1), kr=(-.4, -1, .3), gp=(-.10, -.12, .22), kw=1, ew=.5)),
                              (.25, pose(CROUCH, pel=(0, .53, -.10), rot=(-14, 42, 0), fl=(.14, .13, .12), fr=(-.15, .185, -.48), fla=(6, 0), fra=(-22, 60), toe=(0, 50), kl=(.4, 0, 1), kr=(-.4, -.6, 1), kw=1, gp=(-.10, -.14, .21))),
                              (.45, pose(AIM, kw=1, kl=(.55, 0, 1), kr=(-.6, 0, 1)))])
    # beacon: right hand keeps the gun low, left hand goes to the belt, winds up overhead and throws
    lowr = pose(IDLE, gp=(-.13, -.31, .15), gr=(8, -26, 0), rot=(-10, 4, 0)); feet = dict(pel=(0, .90, .0))
    P["throw_beacon"] = keys(1.1, [(0, IDLE), (.22, pose(lowr, lw=1, el=(.3, -.6, -.6), lh=(.18, .03, .05), head=(8, 14, 0))), (.32, pose(lowr, lw=1, el=(.2, -.4, -1), lh=(.20, .03, .04), head=(6, 10, 0))),
                               (.43, pose(lowr, lw=1, rot=(2, 0, 0), chest=(6, -3, 0), lh=(.46, .30, .02), el=(.1, -.4, -1), head=(2, 2, 0), gp=turn(-.13, -.31, .15, 20), gr=(26, -26, 0))),
                               (.54, pose(lowr, lw=1, pel=(0, .90, -.05), rot=(14, -4, 0), chest=(16, -10, 0), lh=(.42, .66, -.06), gp=turn(-.13, -.31, .15, 40), gr=(44, -26, 0), el=(.2, -1, -.3), head=(0, -4, 0))),
                               (.66, pose(lowr, lw=1, pel=(0, .89, .05), rot=(-16, 10, 0), chest=(-16, 10, 0), lh=(.20, .62, .42), el=(.6, -1, 0), head=(0, 0, 0))),
                               (.80, pose(lowr, lw=1, pel=(0, .88, .06), rot=(-26, 14, 0), chest=(-18, 14, 0), lh=(.02, .20, .42), la=(0, 20, 0), head=(0, 2, 0))), (1.1, IDLE)],
                             events={"take": .27, "release": .66})
    return P
