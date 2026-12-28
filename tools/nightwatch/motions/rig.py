"""c0000 rig for the Nightwatch motions: a pose is a flat set of parameters (pelvis, body turn, spine bend, head, feet,
gun, hands); solve() turns it into the 150 local bone transforms with two-bone IK. Everything is authored here from
numbers: only the player's bind skeleton (extracted/weapons/skel/NR.json) is read.

Space: metres, Y up, the character faces -Z, its left is +X. Vectors in poses are (left, up, forward).
Gun frame: right grip = R_Weapon's origin; barrel = R_Weapon +Y (a weapon model whose barrel runs along model -Y, as
Nightreign's blades do, because of the 180 degree mount turn about Z); GUN_TO_BONE holds the rest of the convention."""
import json
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation as R

ROOT = Path(__file__).resolve().parents[3]
BONES = json.loads((ROOT / "extracted/weapons/skel/NR.json").read_text())["bones"]
NAMES = [b["name"] for b in BONES]; IX = {n: i for i, n in enumerate(NAMES)}; PAR = [b["parent"] for b in BONES]
LT = np.array([b["t"][:3] for b in BONES], float); LR = R.from_quat([b["r"] for b in BONES]).as_matrix()
LS = np.array([b["s"][:3] for b in BONES], float)
RESTP, RESTR = np.zeros((len(BONES), 3)), np.zeros((len(BONES), 3, 3))
for _i, _p in enumerate(PAR):
    RESTP[_i] = LT[_i] if _p < 0 else RESTP[_p] + RESTR[_p] @ LT[_i]
    RESTR[_i] = LR[_i] if _p < 0 else RESTR[_p] @ LR[_i]
V = lambda l, u, f: np.array([l, u, -f], float)      # (left, up, forward) -> world
rx, ry, rz = (lambda a, k=k: R.from_euler(k, a, degrees=True).as_matrix() for k in "xyz")
def body(yaw, pitch, roll): return rz(-roll) @ ry(-yaw) @ rx(-pitch)     # yaw left, pitch forward, roll to the left
def cols(x, y): x = x / np.linalg.norm(x); y = y - x * (x @ y); y /= np.linalg.norm(y); return np.stack([x, y, np.cross(x, y)], 1)
def rv(m): return R.from_matrix(m).as_rotvec()
def part(m, k): return R.from_rotvec(rv(m) * k).as_matrix()
def arc(a, b):
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b); v = np.cross(a, b); c = a @ b
    if c < -0.9999: return -np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]]); return np.eye(3) + k + k @ k / (1 + c)

# gun (left, up, forward) from the right grip
FOREGRIP = V(0, 0.035, 0.28); STOCK = V(0, 0.05, -0.24); MUZZLE = V(0, 0.07, 0.58); MAGWELL = V(0, -0.07, 0.11); BOLT = V(-0.03, 0.08, 0.05)
GUN_TO_BONE = np.stack([V(1, 0, 0), V(0, 0, 1), V(0, 1, 0)], 1)          # R_Weapon X = gun left, Y = barrel, Z = up
R_HAND_IN_GUN = cols(V(0.10, -0.10, 0.95), V(0, 1, 0.1))                 # fingers forward, thumb side up, palm to the left
_N, _X = V(-0.62, 0.78, 0), V(-0.35, 0.10, 0.93)                          # left palm: under the fore end, turned in from the left
L_HAND_IN_GUN = cols(_X, np.cross(_N, _X))
PALM = np.array([0.085, 0, 0.028])                                       # wrist -> middle of the closed hand (hand bone frame)

# parameter block: name -> (size, default)
SPEC = dict(pel=(3, (0, .93, 0)), rot=(3, (0, 0, 0)), chest=(3, (0, 0, 0)), head=(3, (0, 0, 0)),
            fl=(3, (.12, .11, .10)), fr=(3, (-.12, .11, -.10)), fla=(2, (8, 0)), fra=(2, (-25, 0)), toe=(2, (0, 0)),
            kl=(3, (.25, 0, 1)), kr=(3, (-.25, 0, 1)), kw=(1, (0,)),     # knee poles: body frame, or world when kw = 1
            gp=(3, (-.11, -.10, .20)), gr=(3, (0, 0, 0)), gw=(1, (1,)),  # grip from the chest point, turn, world(1)/chest(0) frame
            lh=(3, (.15, -.05, .12)), lw=(1, (0,)), lg=(3, (0, .035, .28)), lgw=(1, (1,)),  # left hand: off the gun by lw to lh (pelvis frame); on it at lg
            la=(3, (0, 0, 0)), el=(3, (.45, -1, 0)), er=(3, (-.75, -1, 0)), ew=(1, (0,)), curl=(2, (1, 1)),
            lf=(1, (0,)), rf=(1, (0,)),                                      # that hand on the gun, but straight behind its forearm (reaching over the top)
            rg=(3, (0, 0, 0)))                                             # right hand away from the grip (bolt, charging handle)
OFF, _n = {}, 0
for _k, (_s, _d) in SPEC.items(): OFF[_k] = slice(_n, _n + _s); _n += _s
DEFAULT = np.concatenate([np.asarray(d, float) for _, d in SPEC.values()])
def pose(base=None, **kw):
    v = (DEFAULT if base is None else base).copy()
    for k, x in kw.items(): v[OFF[k]] = x
    return v

def limb(a, target, la, lb, pole):
    d = target - a; n = np.linalg.norm(d); u = d / max(n, 1e-9); c = float(np.clip(n, abs(la - lb) + .03, la + lb - .0015))
    p = pole - u * (pole @ u); p /= max(np.linalg.norm(p), 1e-9); k = (la * la + c * c - lb * lb) / (2 * la * c)
    m = a + la * (k * u + np.sqrt(max(0, 1 - k * k)) * p); return m, a + u * c, abs(n - c)

def solve(v, root=(0, 0, 0, 0)):
    """-> dict(P, Q world, local t/q, info) ; feet and pelvis are world (left, up, forward), root = (left, forward) already removed by the caller"""
    g = lambda k: v[OFF[k]]
    P, Q, done = np.zeros_like(RESTP), np.zeros_like(RESTR), {}
    def put(n, q=None, p=None): done[IX[n]] = (q, p)
    def run(upto):  # fill worlds for bones < upto in order
        for i in range(run.at, upto):
            a = PAR[i]; q, p = done.get(i, (None, None))
            Q[i] = (LR[i] if a < 0 else Q[a] @ LR[i]) if q is None else q
            P[i] = (LT[i] if a < 0 else P[a] + Q[a] @ LT[i]) if p is None else p
        run.at = max(run.at, upto)
    run.at = 0
    B = body(*g("rot")); C = B @ body(*g("chest")); info = {}
    put("RootPos", RESTR[IX["RootPos"]], V(*g("pel"))); put("Pelvis", B @ RESTR[IX["Pelvis"]])
    put("RootRotXZ", B @ RESTR[IX["RootRotXZ"]])
    S = body(*g("chest"))
    for n, k in (("Spine", .3), ("Spine1", .65), ("Spine2", 1.)): put(n, B @ part(S, k) @ RESTR[IX[n]])
    H = body(*g("head")); put("Neck", C @ part(C.T @ H, .45) @ RESTR[IX["Neck"]]); put("Head", H @ RESTR[IX["Head"]])
    # legs
    pw = V(*g("pel")); toe = g("toe")
    for s, foot, ang, kn, tb in (("L", g("fl"), g("fla"), g("kl"), toe[0]), ("R", g("fr"), g("fra"), g("kr"), toe[1])):
        th, ca, fo = (IX[f"{s}_{x}"] for x in ("Thigh", "Calf", "Foot")); hip = pw + B @ (RESTP[th] - RESTP[IX["Pelvis"]])
        la, lb = np.linalg.norm(RESTP[ca] - RESTP[th]), np.linalg.norm(RESTP[fo] - RESTP[ca])
        k = g("kw")[0]; pole = (1 - k) * (B @ V(*kn)) + k * V(*kn); knee, ank, err = limb(hip, V(*foot), la, lb, pole)
        info[f"foot_{s}"] = err; hinge = np.cross(knee - hip, ank - knee); sg = np.sign(np.cross(RESTR[th][:, 0], RESTR[ca][:, 0]) @ RESTR[th][:, 1])
        y = hinge * sg if np.linalg.norm(hinge) > 1e-7 else B @ RESTR[th][:, 1]
        qt, qc = cols(knee - hip, y), cols(ank - knee, y); put(f"{s}_Thigh", qt); put(f"{s}_Calf", qc)
        F = ry(-ang[0]) @ rx(-ang[1]); put(f"{s}_Foot", F @ RESTR[fo]); put(f"{s}_Toe0", F @ rx(tb) @ RESTR[IX[f"{s}_Toe0"]])
        d = qt @ RESTR[th].T; put(f"{s}_Hip", B @ part(B.T @ d, .5) @ RESTR[IX[f"{s}_Hip"]])
        dc = qc @ RESTR[ca].T
        for n in ("Knee", "Knee_Skirt"): put(f"{s}_{n}", d @ part(d.T @ dc, .5) @ RESTR[IX[f"{s}_{n}"]])
    run(IX["L_Clavicle"])
    # gun
    ch = P[IX["Spine2"]] + C @ (V(0, 1.39, 0) - V(0, RESTP[IX["Spine2"]][1], 0)); F = C @ part(C.T, g("gw")[0]); G = F @ body(*(g("gr") * [1, -1, 1]))
    grip = ch + F @ V(*g("gp")); W = G @ GUN_TO_BONE; info["gun"] = (grip, G)
    hr = G @ R_HAND_IN_GUN; tr = grip + G @ V(*g("rg")) - hr @ PALM
    on = grip + G @ V(*g("lg")); off = pw + B @ V(*g("lh")); w = g("lw")[0]; hl0 = G @ L_HAND_IN_GUN; hl, tl = hl0, on - hl0 @ PALM; info["w"] = w
    for s, tgt, hq, pl in (("L", tl, hl, g("el")), ("R", tr, hr, g("er"))):
        cl, ua, fa, ha = (IX[f"{s}_{x}"] for x in ("Clavicle", "UpperArm", "Forearm", "Hand"))
        cp = P[IX["Spine2"]] + Q[IX["Spine2"]] @ LT[cl]; base = C @ RESTR[cl]; sh = cp + base @ LT[ua]
        need = np.clip((np.linalg.norm(tgt - sh) - .38) / .13, 0, 1); lift = part(arc(sh - cp, tgt - cp), .12 + .22 * need); a_ = rv(lift); n_ = np.linalg.norm(a_)
        qcl = R.from_rotvec(a_ * min(1, .5 / max(n_, 1e-9))).as_matrix() @ base; put(f"{s}_Clavicle", qcl); sh = cp + qcl @ LT[ua]
        la, lb = np.linalg.norm(LT[fa]), np.linalg.norm(LT[ha]); e = g("ew")[0]; pole = (1 - e) * (C @ V(*pl)) + e * V(*pl)
        elb, wri, err = limb(sh, tgt, la, lb, pole)
        own = g("lf" if s == "L" else "rf")[0]; there, wo = (on, w) if s == "L" else (grip + G @ V(*g("rg")), 0.); hand0 = hq; kk = min(1, 2.5 * wo); kk = max(kk * kk * (3 - 2 * kk), float(np.clip(own, 0, 1)))
        for _ in range(12 if kk > 0 else 0):     # a free hand follows its forearm: straight wrist
            y = np.cross(elb - sh, wri - elb) * np.sign(np.cross(RESTR[ua][:, 0], RESTR[fa][:, 0]) @ RESTR[ua][:, 1])
            hl1 = cols(wri - elb, y) @ LR[ha]; hq = hand0 @ part(hand0.T @ hl1, kk); tgt = .5 * tgt + .5 * (there * (1 - wo) + off * wo - hq @ PALM); elb, wri, err = limb(sh, tgt, la, lb, pole)
        info[f"hand_{s}"] = err
        sg = np.sign(np.cross(RESTR[ua][:, 0], RESTR[fa][:, 0]) @ RESTR[ua][:, 1]); y = np.cross(elb - sh, wri - elb) * sg
        qu, qf = cols(elb - sh, y), cols(wri - elb, y); put(f"{s}_UpperArm", qu); put(f"{s}_Forearm", qf); put(f"{s}_Hand", hq)
        D = qcl @ RESTR[cl].T; q0 = D @ RESTR[ua]; q0 = arc(q0[:, 0], qu[:, 0]) @ q0; tw = R.from_matrix(q0.T @ qu).as_rotvec()[0]; tw *= np.clip((np.pi - abs(tw)) / 1.0, 0, 1)   # twist of the upper arm about itself (fades out where it would wrap)
        for n, k in (("UpArmTwist", .75), ("UpArmTwist1", .4)): i = IX[f"{s}_{n}"]; put(f"{s}_{n}", qu @ R.from_rotvec([-tw * k, 0, 0]).as_matrix() @ LR[i])
        h0 = qf @ LR[ha]; h0 = arc(h0[:, 0], hq[:, 0]) @ h0; th_ = R.from_matrix(h0.T @ hq).as_rotvec()[0]; info[f"twist_{s}"] = np.degrees(th_)
        for n, k in (("ForeArmTwist", .35), ("ForeArmTwist1", .6)): i = IX[f"{s}_{n}"]; put(f"{s}_{n}", qf @ R.from_rotvec([th_ * k, 0, 0]).as_matrix() @ LR[i])
        d = qu @ RESTR[ua].T; put(f"{s}_Shoulder", D @ part(D.T @ d, .5) @ RESTR[IX[f"{s}_Shoulder"]]); put(f"{s}_ShoulderArmor", D @ part(D.T @ d, .55) @ RESTR[IX[f"{s}_ShoulderArmor"]])
        dF = qf @ RESTR[fa].T; put(f"{s}_Elbow", d @ part(d.T @ dF, .5) @ RESTR[IX[f"{s}_Elbow"]])
        cu = g("curl")[0 if s == "L" else 1]; run(IX[f"{s}_Finger0"])
        shape = [(8, 18, 14)] + ([(28, 38, 24)] * 4 if s == "L" else [(22, 34, 20), (48, 58, 34), (52, 60, 34), (54, 60, 34)])
        for f_, abc in enumerate(shape):
            for j, a in enumerate(abc):
                i = IX[f"{s}_Finger{f_}{j if j else ''}"]; q = R.from_euler("y", -a * cu, degrees=True).as_matrix(); done[i] = (Q[PAR[i]] @ LR[i] @ q, None); run(i + 1)
    put("R_Weapon", W, grip); 
    # the fingers loop above already ran past R_Weapon for neither hand: its index follows R_Finger42
    run(len(BONES)); return P, Q, info

def local(P, Q):
    out = []
    for i, a in enumerate(PAR):
        t = P[i] if a < 0 else Q[a].T @ (P[i] - P[a]); m = Q[i] if a < 0 else Q[a].T @ Q[i]
        out.append((tuple(map(float, t)), tuple(map(float, R.from_matrix(m).as_quat())), tuple(map(float, LS[i]))))
    return out
