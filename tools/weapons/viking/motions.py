"""Own motions of the four Valheim melee weapons, authored from numbers on the Nightwatch rig (nothing is read from any game's animation files;
only the player's bind skeleton and our own weapon meshes).

    tools/.venv/Scripts/python.exe tools/weapons/viking/motions.py [--sheets] [--hkx] [weapon or clip ...]
Clips are a000_862xxx: 862000 + 200 * weapon + 100 * two-handed + role. moves.py says which button plays which clip.
Space: metres, (left, up, forward), the character faces forward. Weapon turn gr = (yaw left, pitch up, roll): the cutting edge / hammer face / knuckles point
left at roll 0 (a cut to the left), down at 90 (a chop), right at 180 (a backhand cut). Feet are planted in the world, so they cannot slide."""
import importlib.util, json, subprocess, sys
from pathlib import Path
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation
ROOT = Path(__file__).resolve().parents[3]; OUT = ROOT/"extracted/viking/motions"; MODELS = ROOT/"extracted/viking/models"; FPS = 30


def load_rig():
    """a private copy of the Nightwatch rig with a sword grip: weapon turn = yaw, pitch, then roll about the weapon itself"""
    f = ROOT/"tools/nightwatch/motions/rig.py"; s = f.read_text(encoding="utf-8"); old = 'G = F @ body(*(g("gr") * [1, -1, 1]))'; assert s.count(old) == 1, "rig.py changed"
    m = importlib.util.module_from_spec(importlib.util.spec_from_loader("viking_rig", None)); m.__file__ = str(f)
    exec(compile(s.replace(old, 'G = F @ ry(-g("gr")[0]) @ rx(g("gr")[1]) @ rz(-g("gr")[2])'), str(f), "exec"), m.__dict__); return m


rig = load_rig(); pose, OFF, IX, V = rig.pose, rig.OFF, rig.IX, rig.V
G2B = rig.GUN_TO_BONE
TILT = (-25., 55.)      # how far the handle turns inside the fist before the wrist has to bend


def solve(v):
    """rig.solve with both fists closed around the handle, thumbs towards the head of the weapon; the handle turns in the fist to spare the wrist"""
    tr = 0.; hl = np.stack([V(0, -1, 0), V(0, 0, -1), np.cross(V(0, -1, 0), V(0, 0, -1))], 1)
    for _ in range(5):
        rig.R_HAND_IN_GUN = G2B @ rig.rz(tr); rig.L_HAND_IN_GUN = hl; P, Q, info = rig.solve(v); G = info["gun"][1]
        f = (G @ G2B).T @ Q[IX["R_Forearm"]][:, 0]; tr = .5*tr+.5*float(np.clip(np.degrees(np.arctan2(f[1], f[0])), *TILT))
        f = G.T @ Q[IX["L_Forearm"]][:, 0]; b = V(0, 0, 1); x = f-b*(f @ b); n = np.linalg.norm(x)
        if n > .15: x /= n; a = np.radians(np.clip(np.degrees(np.arctan2(f @ b, n)), *TILT)); x = x*np.cos(a)+b*np.sin(a); z = np.cross(x, -b); z /= np.linalg.norm(z); hl = np.stack([x, np.cross(z, x), z], 1)
    return P, Q, info


# ---------------------------------------------------------------- weapons
class Weapon:
    def __init__(s, n, key, lg, **k): s.n, s.key, s.lg = n, key, lg; s.__dict__.update(k)


WEAPONS = {"mistwalker": Weapon(0, "vh_mistwalker", (0, 0, -.10)), "frostner": Weapon(1, "vh_frostner", (0, 0, -.13)),
           "stagbreaker": Weapon(2, "vh_stagbreaker", (0, 0, -.30)), "atgeir": Weapon(3, "vh_atgeir_blackmetal", (0, 0, .40))}
ROLES = ("light1", "light2", "light3", "run", "strong_hold", "strong_tap", "strong_sub", "quick", "air_light", "air_heavy", "air_loop", "land_light", "land_heavy", "landed", "guard")
def clip_id(w, two, role): return 862000+200*WEAPONS[w].n+100*two+10+ROLES.index(role)


L0, R0 = (.13, .15), (-.13, -.17)       # feet of the ready stance (left, forward)
READY = pose(pel=(0, .90, 0), rot=(-20, 4, 0), chest=(-4, 5, 0), head=(-2, 3, 0), gp=(-.19, -.34, .24), gr=(4, 42, 60), lw=1, lh=(.27, .02, .12), el=(.6, -.7, -.5), er=(-.8, -.9, -.3))
TWO = {"stagbreaker": dict(gp=(-.16, -.36, .30), gr=(-26, 46, 70)), "atgeir": dict(gp=(-.20, -.36, .04), gr=(6, 12, 80), rot=(-34, 5, 0))}
ease = lambda u: float(np.clip(u, 0, 1)**2*(3-2*np.clip(u, 0, 1)))


def ready(w, two):
    v = pose(READY, lg=WEAPONS[w].lg, **TWO.get(w, {}))
    if w == "atgeir" and not two: v = pose(v, gp=(-.24, -.36, .10), gr=(2, 24, 80))
    return v


def two_hands(v, two):
    """a key with lw between 0 and 1 lets the left hand off the shaft for a moment (to change its place)"""
    off = v[OFF["lw"]][0]; return pose(v, lw=off if off < 1 else 0., el=(.9, -.9, -.1)) if two else pose(v, lw=1.)


def ground(w, v):
    """lowers the weapon until its head touches the ground (the antler spikes of Stagbreaker dig in)"""
    depth = .11 if w == "stagbreaker" else .03
    lo, hi = -75., 30.
    for _ in range(14):
        m = (lo+hi)/2; q = v.copy(); q[OFF["gr"]][1] = m; lo, hi = (m, hi) if weapon_world(w, solve(heel(q))[2])[:, 1].min() < -depth else (lo, m)
    return pose(v, gr=(v[OFF["gr"]][0], hi, v[OFF["gr"]][2]))


def build(w, two, dur, ks, step=(), left=(), right=(), loop=False, hop=None, **ev):
    """ks = [(time, pose)]; step = [(from, to, metres forward)]; left / right = [(lift-off, landing, left, forward, yaw)] in the world; hop = (from, to, height)"""
    n = round(dur*FPS); t = np.linspace(0, n/FPS, n+1); T = [k[0] for k in ks]; assert all(b > a for a, b in zip(T, T[1:])), T
    if T[-1] < t[-1]-1e-6: ks = [*ks, (t[-1], ks[-1][1])]; T = [k[0] for k in ks]
    v = PchipInterpolator(T, np.array([two_hands(k[1], two) for k in ks]), axis=0)(np.minimum(t, T[-1]))
    go = lambda x: sum(d*ease((x-a)/(b-a)) for a, b, d in step); root = np.array([(0., go(x)) for x in t])
    for foot, ang, tb, first, y0, moves in (("fl", "fla", 0, L0, 4., left), ("fr", "fra", 1, R0, -34., right)):
        for i, x in enumerate(t):
            p, y, lift = np.array(first, float), y0, 0.
            for a, b, l, f, yaw in moves:
                if x < a: break
                u = ease((x-a)/(b-a)); lift = .09*np.sin(np.pi*np.clip((x-a)/(b-a), 0, 1)); p = p+(np.array((l, f))-p)*u; y = y+(yaw-y)*u
            h = 0.
            if hop and hop[0] < x < hop[1]: q = (x-hop[0])/(hop[1]-hop[0]); h = 4*hop[2]*q*(1-q); lift = 0.
            v[i, OFF["pel"]][1] += 0; v[i][OFF[foot]] = (p[0], .11+lift+h*1.25, p[1]-root[i][1]); v[i][OFF[ang]] = (y, 70*lift+30*h); v[i][OFF["toe"].start+tb] = 0
            if h: v[i][OFF["pel"].start+1] += h/2          # both feet pass here once each
    return dict(t=t, v=v, root=root, dur=t[-1], loop=loop, w=w, two=two, events=ev)


def heel(v):
    """a leg that would be too short stands on the ball of its foot: the heel rises about the ball"""
    B = rig.body(*v[OFF["rot"]]); hipc = V(*v[OFF["pel"]]); v = v.copy()
    for s, foot, ang, tb in (("L", "fl", "fla", 0), ("R", "fr", "fra", 1)):
        hip = hipc+B @ (rig.RESTP[IX[f"{s}_Thigh"]]-rig.RESTP[IX["Pelvis"]]); a, yaw, p0 = v[OFF[foot]].copy(), v[OFF[ang]][0], v[OFF[ang]][1]
        def at(p): F0, F1 = rig.ry(-yaw) @ rig.rx(-p0), rig.ry(-yaw) @ rig.rx(-p); b = V(0, -.11, .135); return V(*a)+F0 @ b-F1 @ b
        p = p0
        while np.linalg.norm(at(p)-hip) > .852 and p < p0+62: p += 1
        if p > p0: q = at(p); v[OFF[foot]] = (q[0], q[1], -q[2]); v[OFF[ang]] = (yaw, p); v[OFF["toe"].start+tb] = p-p0
    return v


# ---------------------------------------------------------------- the longsword chain: right to left, back to the right, overhead (Valheim swings its one-handed maces the same way)
def light1(w, two):
    r, m = ready(w, two), w == "frostner"
    back = pose(r, rot=(-48, 4, -3), chest=(-24, 2, 0), head=(4, 2, 0), pel=(0, .885, -.04), gp=(-.36, .10, -.02), gr=(-112, 42, 18), lh=(.22, .12, .24), er=(-1, -.3, -.5))
    mid = pose(r, rot=(0, 8, 0), chest=(2, 9, 0), head=(2, 3, 0), pel=(0, .865, .03), gp=(-.09, -.05, .48), gr=(-2, 2, 14), lh=(.30, .04, -.04), er=(-1, -.5, 0))
    out = pose(r, rot=(24, 9, 2), chest=(18, 8, 0), head=(2, 3, 0), pel=(0, .86, .04), gp=(.17, -.18, .33), gr=(96, -20, 12), lh=(.30, .06, -.12), er=(-.9, -.4, .2))
    end = pose(out, rot=(27, 9, 2), gp=(.20, -.21, .26), gr=(116, -26, 14)); d = .03*m
    return build(w, two, 1.45, [(0, r), (.18+d, back), (.33+d, mid), (.42+d, out), (.56+d, end), (.95, pose(r, gp=(-.10, -.34, .26), gr=(30, 20, 40))), (1.3, r)],
                 step=[(.16, .40, .30)], left=[(.12, .34, L0[0], L0[1]+.30, 4)], right=[(.62, .90, R0[0], R0[1]+.30, -34)], hit=(.27+d, .42+d), next=.72, move=.86)


def light2(w, two):
    r = ready(w, two); m = w == "frostner"; d = .03*m
    a = pose(r, rot=(27, 9, 2), chest=(18, 8, 0), pel=(0, .86, .04), head=(2, 3, 0), gp=(.18, -.21, .27), gr=(112, -24, 20), lh=(.30, .06, -.12), er=(-.9, -.4, .2))
    back = pose(r, rot=(38, 5, 3), chest=(22, 4, 0), head=(-2, 3, 0), pel=(0, .875, -.02), gp=(.15, .02, .26), gr=(100, 30, 146), lh=(.28, .06, -.16), er=(-1, .1, .3))
    mid = pose(r, rot=(0, 8, 0), chest=(0, 8, 0), head=(0, 3, 0), pel=(0, .86, .03), gp=(-.10, -.04, .49), gr=(8, 2, 154), lh=(.28, .08, .10), er=(-1, -.1, .1))
    out = pose(r, rot=(-30, 7, -2), chest=(-17, 6, 0), head=(0, 3, 0), pel=(0, .86, .04), gp=(-.50, -.10, .24)if not two else (-.40, -.14, .30), gr=(-52, -8, 150), lh=(.24, .08, .22), er=(-.5, -.5, -.8))
    end = pose(out, rot=(-36, 7, -2), gp=(-.53, -.13, .17) if not two else (-.41, -.18, .26), gr=(-66, -11, 146))
    return build(w, two, 1.45, [(0, a), (.18+d, back), (.33+d, mid), (.42+d, out), (.56+d, end), (.95, pose(r, gp=(-.24, -.34, .20), gr=(-30, 20, 100))), (1.3, r)],
                 step=[(.16, .40, .30)], right=[(.12, .34, -.15, .16, -20), (.98, 1.22, R0[0], R0[1]+.30, -34)], left=[(.62, .90, L0[0], L0[1]+.30, 4)], hit=(.27+d, .42+d), next=.72, move=.86)


def chop_poses(w, r, deep=0.):
    up = pose(r, rot=(-22, -7, 0), chest=(-10, -10, 0), head=(0, 0, 0), pel=(0, .915, -.05), gp=(-.17, .34, .06), gr=(-6, 128, 90), lh=(.20, .16, .30), er=(-1, .1, .2))
    mid = pose(r, rot=(0, 12, 0), chest=(2, 12, 0), head=(0, 4, 0), pel=(0, .86, .03), gp=(-.10, .12, .47), gr=(0, 34, 90), lh=(.30, .04, .02), er=(-1, -.3, .2))
    low = pose(r, rot=(12, 24+8*deep, 0), chest=(6, 16+4*deep, 0), head=(0, 10, 0), pel=(0, .79-.09*deep, .06), gp=(-.02, -.30-.04*deep, .44), gr=(4, -34, 90), lh=(.30, .02, -.12), er=(-.9, -.6, .2))
    return up, mid, low


def light3(w, two):
    r = ready(w, two); up, mid, low = chop_poses(w, r); a = pose(r, rot=(-34, 7, -2), chest=(-17, 6, 0), pel=(0, .865, .03), gp=(-.50, -.13, .19) if not two else (-.40, -.18, .27), gr=(-62, -9, 142), lh=(.24, .08, .22), er=(-.5, -.5, -.8))
    return build(w, two, 1.10, [(0, a), (.14, pose(up, rot=(-28, 0, 0), gp=(-.38, .06, .14), gr=(-46, 58, 104))), (.31, up), (.43, mid), (.50, low), (.70, pose(low, gr=(4, -38, 90))), (1.06, r)],
                 step=[(.24, .50, .50)], left=[(.20, .46, L0[0], L0[1]+.50, 4)], right=[(.66, .94, R0[0], R0[1]+.50, -34)], hit=(.41, .51), next=None, move=.98)


def run(w, two):
    """out of a sprint, a roll or a backstep: the chop, on the way forward"""
    r = ready(w, two); up, mid, low = chop_poses(w, r)
    return build(w, two, 1.4, [(0, pose(r, gp=(-.24, -.05, .20), gr=(-10, 80, 85))), (.16, up), (.28, mid), (.35, low), (.52, pose(low, gr=(4, -38, 90))), (.95, r)],
                 step=[(.0, .42, .85)], left=[(.08, .32, L0[0], L0[1]+.85, 4)], right=[(.0, .12, R0[0], .20, -20), (.46, .76, R0[0], R0[1]+.85, -34)], hit=(.26, .36), next=.74, move=.90)


# ---------------------------------------------------------------- strong attacks. hold: starts with the wind-up and waits; tap: starts wound up
def lead_in(hold, r, wound, tense, wait, tap):
    """hold = True: from the ready stance, waiting; False: released, starts wound up; "quick": the same with a short wait"""
    if hold is True: return [(0, r), (.30, wound), (wait, tense)], wait
    h = tap if hold is False else .16; return [(0, wound), (h, tense)], h


def thrust(w, two, hold):
    r = ready(w, two); wound = pose(r, rot=(-56, 7, 0), chest=(-24, 4, 0), head=(0, 3, 0), pel=(0, .83, -.10), gp=(-.27, -.12, -.06), gr=(4, 0, 82), lh=(.10, .16, .38), er=(-.9, -.5, -.8))
    tense = pose(wound, rot=(-62, 8, 0), pel=(0, .81, -.14), gp=(-.27, -.12, -.12)); ks, h = lead_in(hold, r, wound, tense, .92, .45)
    out = pose(r, rot=(16, 15, 0), chest=(12, 7, 0), head=(0, 3, 0), pel=(0, .76, .12), gp=(-.05, .0, .60), gr=(0, -3, 88), lh=(.30, .08, -.26), er=(-.8, -.8, 0))
    ks += [(h+.10, pose(wound, rot=(-34, 11, 0), chest=(-12, 6, 0), pel=(0, .79, .0), gp=(-.20, -.08, .20))), (h+.19, out), (h+.50, pose(out, gp=(-.05, -.01, .585))), (h+.78, pose(r, rot=(-8, 8, 0), gp=(-.18, -.26, .32), gr=(2, 20, 74), pel=(0, .84, .04))), (h+1.10, r)]
    return build(w, two, h+1.4, ks, step=[(h+.0, h+.20, .95)], left=[(h-.02, h+.17, L0[0], L0[1]+1.10, 2), (h+.94, h+1.14, L0[0], L0[1]+.95, 4)], right=[(h+.02, h+.21, R0[0], R0[1]+.60, -40), (h+.60, h+.90, R0[0], R0[1]+.95, -34)],
                 hit=(h+.10, h+.24), next=h+.95, move=h+1.10)


def smash(w, two, hold):
    """Frostner: the arm goes far back, the whole body comes down with the hammer"""
    r = ready(w, two); up, mid, low = chop_poses(w, r, 1.); wound = pose(up, rot=(-34, -10, 0), chest=(-18, -12, 0), gp=(-.22, .33, -.02), gr=(-14, 138, 88), pel=(0, .90, -.09)); tense = pose(wound, rot=(-38, -12, 0), gr=(-14, 146, 88), pel=(0, .89, -.12))
    ks, h = lead_in(hold, r, wound, tense, .88, .35); down = ground(w, pose(low, gp=(-.02, -.40, .46), gr=(4, -46, 90), pel=(0, .68, .07), rot=(10, 36, 0)))
    ks += [(h+.12, pose(up, pel=(0, .95, .0), rot=(-16, 0, 0), gr=(-4, 112, 90))), (h+.22, mid), (h+.29, down), (h+.55, down), (h+1.02, r)]
    return build(w, two, h+1.3, ks, step=[(h+.02, h+.29, .75)], left=[(h+.0, h+.26, L0[0], L0[1]+.75, 4)], right=[(h+.10, h+.29, R0[0], R0[1]+.42, -34), (h+.58, h+.88, R0[0], R0[1]+.75, -34)], hit=(h+.20, h+.31), next=h+.90, move=h+1.04)


def sledge_poses(r, two):
    up = pose(r, rot=(-16, -8, 0), chest=(-6, -11, 0), head=(0, 0, 0), pel=(0, .915, -.06), gp=(-.07, .34, .10), gr=(-2, 126, 90), er=(-1, .1, .4), el=(1, .1, .4), lh=(.22, .20, .26))
    mid = pose(r, rot=(0, 14, 0), chest=(0, 12, 0), head=(0, 6, 0), pel=(0, .85, .02), gp=(-.05, .10, .47), gr=(0, 34, 90), lh=(.30, .06, .10))
    low = pose(r, rot=(4, 36, 0), chest=(2, 20, 0), head=(0, 18, 0), pel=(0, .70, .03), gp=(-.03, -.40, .42), gr=(0, -33, 90), er=(-.9, -.6, 0), lh=(.30, .04, -.10))
    return up, mid, low


def slam(w, two):
    """Stagbreaker: one slow slam into the ground per press"""
    r = ready(w, two); up, mid, low = sledge_poses(r, two); low = ground(w, low)
    return build(w, two, 2.1, [(0, r), (.26, pose(r, rot=(-30, 4, 0), chest=(-12, 0, 0), gp=(-.22, -.06, .14), gr=(-28, 74, 82), pel=(0, .89, -.03))), (.56, up), (.68, pose(up, rot=(-16, -11, 0), gr=(-2, 134, 90))), (.80, mid), (.88, low), (1.22, low), (1.72, r)],
                 step=[(.58, .88, .50)], left=[(.54, .84, L0[0], L0[1]+.50, 4)], right=[(1.28, 1.60, R0[0], R0[1]+.50, -34)], hit=(.84, .93), next=1.48, move=1.62)


def leap_slam(w, two, hold):
    """Stagbreaker's strong attack is ours (the source weapon has none): the same slam out of a leap"""
    r = ready(w, two); up, mid, low = sledge_poses(r, two); wound = pose(up, rot=(-20, 6, 0), pel=(0, .80, -.05), gp=(-.10, .30, .06), gr=(-4, 128, 90)); tense = pose(wound, pel=(0, .74, -.06), rot=(-22, 10, 0), gr=(-4, 138, 90))
    ks, h = lead_in(hold, r, wound, tense, 1.10, .30); 
    if hold is True: ks[1:2] = [(.20, pose(r, rot=(-26, 4, 0), gp=(-.20, -.04, .16), gr=(-26, 74, 82), pel=(0, .87, -.03))), (.46, wound)]
    down = ground(w, pose(low, pel=(0, .64, .04), gp=(-.03, -.39, .43)))
    ks += [(h+.16, pose(up, pel=(0, .93, .02), rot=(-10, -10, 0), gr=(-2, 140, 90))), (h+.32, pose(mid, pel=(0, .90, .04))), (h+.42, down), (h+.80, down), (h+1.32, r)]
    return build(w, two, h+1.6, ks, step=[(h+.06, h+.42, 1.30)], left=[(h+.06, h+.40, L0[0], L0[1]+1.30, 4)], right=[(h+.06, h+.40, R0[0], R0[1]+1.30, -34)], hop=(h+.08, h+.40, .30), hit=(h+.38, h+.48), next=h+1.14, move=h+1.28)


# ---------------------------------------------------------------- atgeir: three stabs, then the full circle
def stab_poses(r, two, high=0., far=0.):
    s = .0 if two else .06
    back = pose(r, rot=(-52, 5, 0), chest=(-20, 3, 0), head=(0, 3, 0), pel=(0, .87, -.07), gp=(-.29, -.27+.12*high, -.10), gr=(6, 1-3*high, 84), lg=(0, 0, .50), er=(-.9, -.4, -.9), lh=(.16, .14, .34))
    out = pose(r, rot=(-4+10*far, 12+7*far, 0), chest=(-2, 8, 0), head=(0, 4, 0), pel=(0, .84-.08*far, .06+.04*far), gp=(-.12, -.17+.12*high, .47+2*s-.03*far*two), gr=(1, -2-4*high, 86), lg=(0, 0, .13), er=(-.8, -.9, 0), lh=(.28, .06, -.16))
    return back, out


def stab(w, two, n):
    r = ready(w, two); back, out = stab_poses(r, two, high=float(n == 2), far=float(n == 3)); q = .10*(n == 3); D = .75 if n == 3 else .28; start = r if n == 1 else pose(stab_poses(r, two, float(n == 3), 0.)[1], gp=(-.18, -.22, .22), lg=(0, 0, .34), rot=(-24, 7, 0))
    end = dict(next=None, move=1.12) if n == 3 else dict(next=.84, move=.98)
    return build(w, two, 1.24 if n == 3 else 1.5, [(0, start), (.24+q, back), (.30+q, pose(back, gp=np.array(back[OFF["gp"]])+(0, 0, -.02))), (.42+q, out), (.52+q, pose(out, gp=np.array(out[OFF["gp"]])+(0, 0, -.015))), (.80+q, pose(r, rot=(-26, 6, 0), gp=(-.19, -.30, .14), gr=(4, 6, 82), lg=(0, 0, .34))), (1.18, r)],
                 step=[(.22+q, .42+q, D)], left=[(.20+q, .40+q, L0[0], L0[1]+D, 4)], right=[*([(.30+q, .46+q, R0[0], R0[1]+.32, -34)] if n == 3 else []), (.58+q, .84+q, R0[0], R0[1]+D, -34)], hit=(.33+q, .46+q), **end)


def spin(w, two, hold):
    """the full circle: the body turns once to the left, the blade held out level sweeps everything around"""
    r = pose(ready(w, two)); T0 = .06; S = .56                                      # turn begins, turn lasts
    g = dict(gw=0, lg=(0, 0, -.32), er=(-.9, -.5, -.2), el=(.9, -.6, .2))              # weapon in the chest's frame while it turns
    wound = pose(r, rot=(-58, 6, 0), chest=(-22, 4, 0), head=(-6, 3, 0), pel=(0, .83, -.02), gp=(-.16, -.26, .30), gr=(-52, 2, 6), lh=(.24, .10, .20), **g); tense = pose(wound, rot=(-66, 7, 0), chest=(-26, 4, 0), pel=(0, .81, -.03))
    base = pose(r, gw=0, gp=(-.18, -.30, .16), gr=(28, 14, 70)); ks, h = lead_in(hold, base, wound, tense, 1.20, .24)
    if hold is True: ks[1:2] = [(.26, pose((base+wound)/2, lw=.6)), (.52, wound)]
    at = lambda yaw, **k: pose(wound, **{**dict(rot=(yaw, 8, 0), chest=(-6, 4, 0), head=(yaw+6, 3, 0), pel=(0, .83, 0), gp=(-.12, -.25, .40), gr=(-24, 7, 4), lh=(.46, .10, .04)), **k})
    ks += [(h+T0+S*.18, at(0)), (h+T0+S*.45, at(120)), (h+T0+S*.72, at(240)), (h+T0+S*.95, at(335, chest=(4, 4, 0), gr=(0, 6, 6))), (h+T0+S*1.2, at(356, lh=(.40, .06, .06), chest=(12, 5, 0), head=(360, 3, 0), gr=(22, 6, 8))), (h+.95, pose(base, rot=(350, 5, 0), head=(359, 3, 0), lg=(0, 0, .05), lw=.7)), (h+1.25, pose(base, rot=(340, 4, 0), head=(358, 3, 0)))]
    f = lambda a: h+T0+S*a; P = lambda x, deg: tuple(np.round((x[0]*np.cos(np.radians(deg))+x[1]*np.sin(np.radians(deg)), -x[0]*np.sin(np.radians(deg))+x[1]*np.cos(np.radians(deg))), 3))
    l, q = (.15, .06), (-.15, -.06)
    return build(w, two, h+1.5, ks, right=[(f(.12), f(.36), *P(q, 130), 100), (f(.58), f(.82), *P(q, 290), 262), (h+.92, h+1.16, *R0, 326)], left=[(f(.0), f(.14), *P(l, 20), 24), (f(.36), f(.58), *P(l, 205), 206), (f(.82), f(1.04), *L0, 364)],
                 hit=(f(.06), f(1.0)), next=h+1.0, move=h+1.14)


# ---------------------------------------------------------------- the rest of the buttons
STRONG = {"mistwalker": thrust, "frostner": smash, "stagbreaker": leap_slam, "atgeir": spin}


def strong_sub(w, two):
    """out of a light attack into the wind-up of the strong one"""
    r = ready(w, two); return build(w, two, .20, [(0, pose(r, gp=np.array(r[OFF["gp"]])+(.03, .02, .04))), (.2, r)], hit=None, next=.1, move=.15)


def quick(w, two):
    """strong button out of a sprint, and the guard counter: the strong blow without waiting"""
    if w == "atgeir": return stab(w, two, 3)
    return STRONG[w](w, two, "quick")


AIR = dict(pel=(0, .95, 0))
def air_keys(w, two, heavy, hit):
    """the blow in the air; hit = when the native jump attack hits. Legs hang loose, the jump itself is moved by the game"""
    r = ready(w, two)
    if w == "atgeir":
        back, out = stab_poses(r, two); back = pose(back, gp=(-.29, -.12, -.08), gr=(4, -4, 84)); mid = out = pose(out, rot=(0, 24, 0), gp=(-.12, -.32, .37), gr=(0, -20, 88), lg=(0, 0, .10)); up = back
    else: up, mid, out = sledge_poses(r, two) if w == "stagbreaker" else chop_poses(w, r)
    if heavy and w != "atgeir": up = pose(up, rot=(-24, -14, 0), gr=(-4, 146, 90))
    fix = lambda v, c=0.: pose(v, pel=(0, .95, 0), rot=np.array(v[OFF["rot"]])*(1, .8, 1))
    ks = [(0, fix(pose(r, gp=(-.18, .0, .11 if w == "atgeir" else .18), gr=(-4, 20 if w == "atgeir" else 76, 88), lg=up[OFF["lg"]]))), (max(.16, hit-.22), fix(up)), (hit-.05, fix(up)), (hit+.05, fix(mid))]
    if out is not mid: ks += [(hit+.12, fix(out))]
    return ks, fix(out), fix(up)


def guard_stab(w, two):
    """halberd class only: a stab past the raised shield"""
    c = stab(w, two, 1)
    for v in c["v"]: v[OFF["lh"]] = (.10, .34, .36); v[OFF["el"]] = (.9, -.7, .2)
    return c


def legs(c, tuck):
    """legs in the air: knees drawn up a little, one ahead of the other"""
    for i, v in enumerate(c["v"]): v[OFF["fl"]] = (.12, .30+.10*tuck, .10); v[OFF["fr"]] = (-.12, .24+.06*tuck, -.24); v[OFF["fla"]] = (4, 12); v[OFF["fra"]] = (-16, 46)
    return c


def air(w, two, heavy, hit): ks, out, _ = air_keys(w, two, heavy, hit); return legs(build(w, two, 1.2, ks+[(1.0, out)], hit=(hit, hit+.12), next=None, move=None), 1.)
def air_loop(w, two): _, out, _ = air_keys(w, two, False, .4); return legs(build(w, two, 4/3, [(0, out), (4/3, out)], loop=True, hit=None, next=None, move=None), .6)


def low_pose(w, two):
    r = ready(w, two)
    if w == "atgeir": return pose(stab_poses(r, two)[1], rot=(0, 24, 0), pel=(0, .66, .02), gp=(-.12, -.32, .37), gr=(0, -12, 88), lg=(0, 0, .10))
    low = (sledge_poses(r, two) if w == "stagbreaker" else chop_poses(w, r, 1.))[2]; return ground(w, pose(low, pel=(0, .66, .04), gr=(2, -28, 90)))


def land_swing(w, two, heavy, hit):
    """touching the ground before the blow fell: it falls now, out of a deep bend"""
    _, _, up = air_keys(w, two, heavy, .4); low = low_pose(w, two); r = ready(w, two); mid = pose(low, pel=(0, .70, .02)) if w == "atgeir" else pose((sledge_poses(r, two) if w == "stagbreaker" else chop_poses(w, r))[1], pel=(0, .74, .02))
    return build(w, two, 1.7+.2*heavy, [(0, pose(up, pel=(0, .86, 0))), (.16, pose(up, pel=(0, .72, 0), rot=(-14, 10, 0))), (hit-.04, pose(up, pel=(0, .73, 0), rot=(-12, 8, 0))), (hit+.05, mid), (hit+.12, low), (hit+.36+.1*heavy, low), (1.3+.2*heavy, r)],
                 hit=(hit, hit+.12), next=.86+.14*heavy, move=1.0+.14*heavy)


def landed(w, two):
    low = low_pose(w, two); return build(w, two, 1.4, [(0, pose(low, pel=(0, .84, .02))), (.10, low), (.24, low), (.85, ready(w, two))], hit=None, next=.4, move=.5)


# native hit times of the class, light / heavy: in the air, one- and two-handed; on landing (moves.py checks them)
AIR_HIT = {"mistwalker": ((.37, .50), (.40, .50)), "frostner": ((.50, .50), (.50, .53)), "stagbreaker": ((.50, .53), (.50, .53)), "atgeir": ((.50, .57), (.53, .53))}
LAND_HIT = {"mistwalker": ((.37, .47), (.37, .47)), "frostner": ((.47, .50), (.47, .53)), "stagbreaker": ((.50, .53), (.50, .53)), "atgeir": ((.50, .57), (.53, .53))}


def clip(w, two, role):
    if role in ("light1", "light2", "light3"):
        n = int(role[-1])
        return slam(w, two) if w == "stagbreaker" else stab(w, two, n) if w == "atgeir" else (light1, light2, light3)[n-1](w, two)
    if role == "run":
        if w == "stagbreaker":
            c = slam(w, two); return cut(c, .30)
        return cut(stab(w, two, 3), .12, next=.92, move=1.02) if w == "atgeir" else run(w, two)
    if role.startswith("strong_") and role != "strong_sub": return STRONG[w](w, two, role == "strong_hold")
    if role in ("air_light", "air_heavy"): h = role == "air_heavy"; return air(w, two, h, AIR_HIT[w][two][h])
    if role in ("land_light", "land_heavy"): h = role == "land_heavy"; return land_swing(w, two, h, LAND_HIT[w][two][h])
    return {"strong_sub": strong_sub, "quick": quick, "air_loop": air_loop, "landed": landed, "guard": guard_stab}[role](w, two)


def cut(c, t0, **ev):
    """the clip without its first t0 seconds"""
    i = round(t0*FPS); e = {k: (tuple(x-i/FPS for x in v) if isinstance(v, tuple) else v if v is None else v-i/FPS) for k, v in c["events"].items()}; e.update({k: v for k, v in ev.items()})
    return dict(c, t=c["t"][i:]-c["t"][i], v=c["v"][i:], root=c["root"][i:]-c["root"][i], dur=c["dur"]-i/FPS, events=e)


# ---------------------------------------------------------------- checks and pictures
def frames(c): return [solve(heel(v)) if not c.get("air") else solve(v) for v in c["v"]]


_mesh = {}
def mesh(w):
    """our weapon mesh in the frame of the R_Weapon bone (the part hangs there turned 180 degrees about z)"""
    if w not in _mesh:
        z = np.load(next((MODELS/WEAPONS[w].key).glob("mesh.npz"))); k = [x for x in z.files if x.endswith(".positions")][0]; p = z[k]; _mesh[w] = np.c_[-p[:, 0], p[:, 2], p[:, 1]], z[k.replace("positions", "triangles")]
    return _mesh[w]


def weapon_world(w, info): g, G = info["gun"]; p, _ = mesh(w); return g+p @ (G @ G2B).T
ang = lambda a, b: float(np.degrees(np.arccos(np.clip(a @ b/np.linalg.norm(a)/np.linalg.norm(b), -1, 1))))


def check(role, c, fr):
    import make
    bad, m = [], {}; air_ = role.startswith("air"); need = lambda ok, text: None if ok else bad.append(text); two = c["two"]
    lows = [make.contact(P, Q) for P, Q, _ in fr]; low = min(min(d.values()) for d in lows); need(low > -.03, f"sinks {low*100:.1f} cm")
    if not air_ and not (c["w"] == "stagbreaker" and role in ("strong_hold", "strong_tap", "quick")): f = max(min(d.values()) for d in lows); need(f < .065, f"floats {f*100:.1f} cm")
    for s in "LR":
        e = [i[f"foot_{s}"] for *_, i in fr]; need(max(e) < .03, f"{s} leg {max(e)*100:.1f} cm short at {np.argmax(e)}")
        if s == "R" or two: e = [i[f"hand_{s}"] for *_, i in fr]; need(max(e) < .035, f"{s} arm {max(e)*100:.1f} cm short at {np.argmax(e)}")
        wr = [ang(Q[IX[f"{s}_Forearm"]][:, 0], Q[IX[f"{s}_Hand"]][:, 0]) for _, Q, _ in fr]; m[f"wrist_{s}"] = round(max(wr)); need(max(wr) < 97, f"{s} wrist {max(wr):.0f} deg at {np.argmax(wr)}")
        el = [ang(Q[IX[f"{s}_UpperArm"]][:, 0], Q[IX[f"{s}_Forearm"]][:, 0]) for _, Q, _ in fr]; need(max(el) < 150, f"{s} elbow {max(el):.0f}")
    nk = [ang(Q[IX["Spine2"]][:, 0], Q[IX["Head"]][:, 0]) for _, Q, _ in fr]; need(max(nk) < 85, f"neck {max(nk):.0f}")
    L = np.array([[np.r_[q] for _, q, _ in rig.local(P, Q)] for P, Q, _ in fr]); st = 2*np.degrees(np.arccos(np.clip(np.abs((L[1:]*L[:-1]).sum(-1)), 0, 1))); k = np.unravel_index(st.argmax(), st.shape); m["fastest"] = (rig.NAMES[k[1]], round(float(st.max())), int(k[0])); need(st.max() < 80, f"{rig.NAMES[k[1]]} jumps {st.max():.0f} deg at {k[0]}")
    # weapon: through the ground, through the body
    under, through, reach = [], [], []
    for i, (P, Q, info) in enumerate(fr):
        p = weapon_world(c["w"], info); under.append(p[:, 1].min()); g, G = info["gun"]; b = G @ V(0, 0, 1); d_ = (p-g) @ b; tip = p[np.abs(d_) > .16]; worst = 9.
        for a_, b_, rad in BODY:
            a, bb = P[IX[a_]], P[IX[b_]]; u = bb-a; s = np.clip((tip-a) @ u/max(u @ u, 1e-9), 0, 1); worst = min(worst, float((np.linalg.norm(tip-a-s[:, None]*u, axis=1)-rad).min()))
        through.append(worst); reach.append(float(-p[:, 2].min()))
    m["lowest_weapon"] = round(min(under), 2); m["body_gap"] = round(min(through), 3); need(air_ or min(under) > -.13, f"weapon {min(under)*100:.0f} cm under the ground at {np.argmin(under)}"); need(min(through) > -.03, f"weapon {min(through)*100:.0f} cm in the body at {np.argmin(through)}")
    if c["events"].get("hit"): a, b = (round(x*FPS) for x in c["events"]["hit"]); m["reach"] = round(max(reach[a:b+1]), 2)
    return bad, m


BODY = [("Pelvis", "Spine1", .11), ("Spine1", "Spine2", .12), ("Spine2", "Neck", .10), ("Head", "Head", .10), ("L_Thigh", "L_Calf", .06), ("L_Calf", "L_Foot", .045), ("R_Thigh", "R_Calf", .06), ("R_Calf", "R_Foot", .045), ("L_UpperArm", "L_Forearm", .04)]
def sheet(title, c, fr, path, picks=9, S=112, pw=300, ph=270):
    """body as capsules (left red, right blue) with the real weapon mesh: from its right, from behind, from above. The camera stays in the world"""
    import make
    from PIL import Image, ImageDraw
    ev = c["events"]; end = min(len(fr)-1, round(((ev.get("move") or c["dur"]))*FPS)); idx = {round(i*end/(picks-1)) for i in range(picks)}
    if ev.get("hit"): idx |= {round(x*FPS) for x in ev["hit"]}
    idx = sorted(idx); img = Image.new("RGB", (pw*len(idx), ph*3), (20, 21, 26)); d = ImageDraw.Draw(img)
    for col, k in enumerate(idx):
        P, Q, info = fr[k]; rt = np.array((-c["root"][k][0], 0, -c["root"][k][1]))*0
        for row, (yaw, pit) in enumerate(((90, 0), (205, 14), (180, 89))):
            cy, sy, cp, sp = np.cos(np.radians(yaw)), np.sin(np.radians(yaw)), np.cos(np.radians(pit)), np.sin(np.radians(pit)); f_ = np.array([sy*cp, -sp, cy*cp]); r = np.array([cy, 0, -sy]); u = np.cross(f_, r); u = -u if (u[1] < 0 if pit < 80 else False) else u
            if pit >= 80: u = np.array([0, 0, -1.]); r = np.array([-1., 0, 0])
            ox, oy = col*pw+pw/2, row*ph+(ph-34 if pit < 80 else ph*.62); pr = lambda p: (ox+(p+rt) @ r*S, oy-(p+rt) @ u*S)
            for g in np.arange(-1, 1.01, .5): d.line((*pr(np.array((g, 0, -1.))), *pr(np.array((g, 0, 1.)))), fill=(50, 53, 62)); d.line((*pr(np.array((-1., 0, g))), *pr(np.array((1., 0, g)))), fill=(50, 53, 62))
            items = []
            for a, b, rad in make.SEG:
                pa = P[IX["Pelvis"]] if a.endswith("Pelvis_") else P[IX[a]]; items.append(((pa+P[IX[b]])/2 @ f_, "c", (pa, P[IX[b]], rad, (222, 96, 88) if b.startswith("L_") else (92, 140, 232) if b.startswith("R_") else (190, 192, 198))))
            hd, H = P[IX["Head"]], Q[IX["Head"]]; items.append((hd @ f_, "c", (hd+H @ [.09, 0, 0], hd+H @ [.12, 0, 0], .10, (225, 214, 190)))); nose = hd+H @ [.08, 0, 0]+H @ rig.RESTR[IX["Head"]].T @ V(0, 0, .11); items.append((nose @ f_, "c", (nose, nose+[0, .001, 0], .025, (250, 160, 60))))
            W = weapon_world(c["w"], info); T = mesh(c["w"])[1]; tri = W[T]; nr = np.cross(tri[:, 1]-tri[:, 0], tri[:, 2]-tri[:, 0]); nl = np.linalg.norm(nr, axis=1); shade = .45+.55*np.abs(nr @ np.array([.3, .8, .5]))/np.maximum(nl, 1e-9)
            items += [(q.mean(0) @ f_, "t", (q, int(230*s))) for q, s, n_ in zip(tri, shade, nr) if True]
            for _, kind, x in sorted(items, key=lambda z: -z[0]):
                if kind == "t": d.polygon([pr(p) for p in x[0]], fill=(x[1], int(x[1]*.82), int(x[1]*.38))); continue
                pa, pb, rad, cl = x; (x0, y0), (x1, y1) = pr(pa), pr(pb); q = rad*S
                for e, cc in ((1.5, tuple(int(v*.45) for v in cl)), (0, cl)):
                    d.line((x0, y0, x1, y1), fill=cc, width=max(1, int(2*(q+e)))); [d.ellipse((a-q-e, b-q-e, a+q+e, b+q+e), fill=cc) for a, b in ((x0, y0), (x1, y1))]
        hot = ev.get("hit") and ev["hit"][0]-1e-6 <= c["t"][k] <= ev["hit"][1]+.02; d.text((col*pw+6, 4), f"{title}  {c['t'][k]:.2f} s"+("  HIT" if hot else ""), fill=(255, 190, 90) if hot else (235, 235, 235))
    path.parent.mkdir(parents=True, exist_ok=True); img.save(path)


def all_clips(names=()):
    for w in WEAPONS:
        for two in (0, 1):
            for role in ROLES:
                if role == "guard" and (w != "atgeir" or two): continue
                n = f"{w}_{role}_{'2h' if two else '1h'}"
                if not names or any(x in n for x in names): yield n, w, two, role


def one(job):
    sys.path[:0] = [str(ROOT/"tools/nightwatch/motions"), str(ROOT/"tools/ror2")]
    from hk_spline_encode import encode_clip
    n, w, two, role, sheets = job; c = clip(w, two, role); fr = frames(c); bad, m = check(role, c, fr); i = clip_id(w, two, role); moves = bool(np.abs(c["root"]).max() > .01)
    enc = encode_clip([rig.local(P, Q) for P, Q, _ in fr], (len(fr)-1)/c["dur"], i, "c0000", root_motion=[[float(l), 0., float(-f), 0.] for l, f in c["root"]] if moves else None, nr_name=f"a000_{i}"); (OUT/"clips"/f"{i}.json").write_text(json.dumps(enc))
    if sheets: sheet(n, c, fr, OUT/"sheets"/f"{n}.png")
    return n, dict(id=i, duration=round(float(c["dur"]), 4), root_forward=round(float(c["root"][-1][1]), 3), **{k: v for k, v in c["events"].items()}, check=m, problems=bad)


def main():
    from concurrent.futures import ProcessPoolExecutor
    names = [a for a in sys.argv[1:] if not a.startswith("-")]; (OUT/"clips").mkdir(parents=True, exist_ok=True); f = OUT/"manifest.json"; man = json.loads(f.read_text()) if names and f.exists() else {}
    with ProcessPoolExecutor(4) as ex:
        for n, m in ex.map(one, [(*x, "--sheets" in sys.argv) for x in all_clips(names)]): man[n] = m; print("ok  " if not m["problems"] else "FAIL", n, "; ".join(m["problems"]), m["check"])
    f.write_text(json.dumps(man, indent=1)); bad = sum(bool(m["problems"]) for m in man.values()); print(len(man)-bad, "of", len(man), "clean")
    if "--hkx" in sys.argv:
        r = subprocess.run([str(ROOT/"tools/NrTool/bin/out/NrTool.exe"), "nr-anims", str(OUT/"clips"), "c0000", str(OUT/"hkx")], capture_output=True, text=True); print(r.stdout[-200:], r.stderr[-300:]); bad += r.returncode
    return bool(bad)


if __name__ == "__main__": sys.exit(main())
