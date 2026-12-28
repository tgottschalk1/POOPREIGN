"""Builds, checks and draws the Nightwatch player motions (docs/NIGHTWATCH_GUNS.md, part D).

    tools/.venv/Scripts/python.exe tools/nightwatch/motions/make.py [--only dive_f,aim@pistol] [--sheets] [--hkx] [--v2]

extracted/nightwatch/motions/: clips/<id>.json (encode_clip payload for `NrTool nr-anims`), manifest.json, check.json, sheets/<role>.png,
with --hkx also hkx/a000_<id>.hkx. --v2: ids from data/guns_v2, output to extracted/nightwatch/motions_v2."""
import argparse, json, subprocess, sys
import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial.transform import Rotation as R
import rig, clips, families
from rig import ROOT, IX, NAMES, PAR, OFF, solve, local, rz
sys.path.insert(0, str(ROOT / "tools/ror2"))
V2 = "--v2" in sys.argv
OUT = ROOT / ("extracted/nightwatch/motions_v2" if V2 else "extracted/nightwatch/motions"); IDS = ROOT / ("data/guns_v2/nightwatch_ids.json" if V2 else "data/nightwatch_ids.json")
RAD = {"Pelvis": .115, "Spine1": .115, "Spine2": .125, "Head": 0, "L_Calf": .055, "R_Calf": .055, "L_Forearm": .042, "R_Forearm": .042, "L_Hand": .03, "R_Hand": .03}

def frames(c):
    out = []
    for i, v in enumerate(c["v"]):
        P, Q, info = solve(v)
        if "spin" in c:   # side roll: the whole solved body turns about its long axis, resting on the ground
            axis = P[IX["Spine2"]] * [0, 1, 0] * c["tuck"][i] + (1 - c["tuck"][i]) * np.array([0, .19, 0]); M = rz(-c["spin"][i]); keep = [k for k in range(len(NAMES)) if k and not NAMES[k].startswith(("Xtra", "L_Foot_T", "R_Foot_T"))]
            P[keep] = (P[keep] - axis) @ M.T + axis; Q[keep] = M @ Q[keep]; g, G = info["gun"]; info["gun"] = (M @ (g - axis) + axis, M @ G)
            low = min(contact(P, Q).values()); lift = max(-low, 0) if c["tuck"][i] < .05 else -low; P[keep, 1] += lift; info["gun"] = (info["gun"][0] + [0, lift, 0], info["gun"][1])
        out.append((P, Q, info))
    return out
def contact(P, Q):
    """lowest point of each body part (height above the ground)"""
    d = {n: P[IX[n]][1] - r for n, r in RAD.items() if r}
    d["Head"] = (P[IX["Head"]] + Q[IX["Head"]] @ np.array([.10, 0, 0]))[1] - .11
    for s in "LR":
        f, F = P[IX[f"{s}_Foot"]], Q[IX[f"{s}_Foot"]] @ rig.RESTR[IX[f"{s}_Foot"]].T
        d[f"{s}_heel"] = (f + F @ rig.V(0, -.11, -.06))[1]; d[f"{s}_ball"] = (f + F @ rig.V(0, -.11, .135))[1]
        d[f"{s}_tip"] = (P[IX[f"{s}_Toe0"]] + Q[IX[f"{s}_Toe0"]] @ rig.RESTR[IX[f"{s}_Toe0"]].T @ rig.V(0, 0, .07))[1]
    return d
def ang(a, b): return float(np.degrees(np.arccos(np.clip(a @ b / np.linalg.norm(a) / np.linalg.norm(b), -1, 1))))

def check(role, c, fr):
    bad, m = [], {}; root = np.c_[-0 + c["root"][:, 0], 0 * c["t"], -c["root"][:, 1]]
    def need(ok, text): (None if ok else bad.append(text))
    lows = [contact(P, Q) for P, Q, _ in fr]; low = min((min(d.values()), k, i) for i, d in enumerate(lows) for k in [min(d, key=d.get)])
    m["lowest_m"] = [round(low[0], 3), low[1], low[2]]; need(low[0] > -.025, f"sinks {low[0]:.3f} m: {low[1]} at frame {low[2]}")
    ground = [min(d.values()) for d in lows]; m["highest_clearance_m"] = round(max(ground), 3); need(role.startswith("dive") or max(ground) < .035, f"floats {max(ground):.3f} m at frame {int(np.argmax(ground))}")
    if role.startswith(("prone", "dive")): need(abs(ground[-1]) < .03, f"end pose {ground[-1]:.3f} m off the ground")
    if role.startswith("prone") and not role.startswith("prone_up") or role.startswith("dive"):
        need(fr[-1][0][IX["Pelvis"]][1] < .25, "does not end lying down")
    for s in "LR":
        e = max(i[f"foot_{s}"] for _, _, i in fr); need(e < .03, f"{s} leg {e*100:.1f} cm short of its target")
        e = max(i[f"hand_{s}"] for _, _, i in fr); m[f"arm_short_{s}_cm"] = round(e * 100, 2)
        dist = [np.linalg.norm(P[IX[f"{s}_Hand"]] + Q[IX[f"{s}_Hand"]] @ rig.PALM - (i["gun"][0] + i["gun"][1] @ rig.V(*(v[OFF["lg"]] if s == "L" else v[OFF["rg"]])))) for (P, Q, i), v in zip(fr, c["v"]) if s == "R" or i["w"] < .01]
        if dist: m[f"grip_{s}_cm"] = round(max(dist) * 100, 2); need(max(dist) < .015, f"{s} hand {max(dist)*100:.1f} cm off the gun")
        kn = max(ang(Q[IX[f"{s}_Thigh"]][:, 0], Q[IX[f"{s}_Calf"]][:, 0]) for _, Q, _ in fr); el = max(ang(Q[IX[f"{s}_UpperArm"]][:, 0], Q[IX[f"{s}_Forearm"]][:, 0]) for _, Q, _ in fr)
        wr = max(ang(Q[IX[f"{s}_Forearm"]][:, 0], Q[IX[f"{s}_Hand"]][:, 0]) for _, Q, _ in fr); an = [ang(Q[IX[f"{s}_Calf"]][:, 0], Q[IX[f"{s}_Foot"]][:, 0]) for _, Q, _ in fr]; tw = max(abs(i[f"twist_{s}"]) for *_, i in fr)
        m[f"{s}_max_deg"] = dict(knee=round(kn), elbow=round(el), wrist=round(wr), ankle=round(max(an)), forearm_twist=round(tw))
        for n, x, lim in (("knee", kn, 150), ("elbow", el, 150), ("wrist", wr, 82), ("ankle", max(an), 75), ("forearm twist", tw, 115)): need(x <= lim, f"{s} {n} {x:.0f} deg (limit {lim})")
    nk = max(ang(Q[IX["Spine2"]][:, 0], Q[IX["Head"]][:, 0]) for _, Q, _ in fr); m["neck_deg"] = round(nk); need(nk < 82, f"neck {nk:.0f} deg")
    L = np.array([[np.r_[q] for _, q, _ in local(P, Q)] for P, Q, _ in fr]); st = 2 * np.degrees(np.arccos(np.clip(np.abs((L[1:] * L[:-1]).sum(-1)), 0, 1))); k = np.unravel_index(st.argmax(), st.shape)
    m["fastest_joint_deg_per_frame"] = [round(float(st.max())), NAMES[k[1]], int(k[0])]; need(st.max() < 95, f"{NAMES[k[1]]} jumps {st.max():.0f} deg at frame {k[0]}")
    if c["loop"]:
        gap = max(np.linalg.norm(fr[0][0] - fr[-1][0], axis=1)); m["loop_gap_cm"] = round(gap * 100, 3); need(gap < .002, f"loop gap {gap*100:.1f} cm")
    slip = 0.
    for s in "LR":
        W = np.array([P[IX[f"{s}_Foot"]] for P, *_ in fr]) + root; ok = [min(d[f"{s}_ball"], d[f"{s}_heel"], d[f"{s}_tip"]) < .012 for d in lows]
        for i in range(1, len(fr)):
            if ok[i] and ok[i - 1] and c["loop"]: slip = max(slip, float(np.linalg.norm((W[i] - W[i - 1])[[0, 2]])))
    if c["loop"]: m["foot_slip_cm_per_frame"] = round(slip * 100, 2); need(slip < .025, f"foot slides {slip*100:.1f} cm in one frame")
    d = float(np.hypot(*c["root"][-1])); m["root_m"] = round(d, 3)
    if "distance" in c: need(abs(d - c["distance"]) < .02, f"root travels {d:.2f} m, wanted {c['distance']}")
    return bad, m

HANDLE = {"nw_cinderhail": (0, .018, .36), "nw_kilnmouth": (0, .010, .199)}   # "support" of models/designs.py
SHARED = np.array([0, .035, .28])   # the hand position the motions are authored with (left, up, forward)
def for_gun(c, gun):
    """the same motion with the left hand at this gun's handle; hands on their way to the magazine keep their path"""
    v = np.array(c["v"], float); lg = v[:, OFF["lg"]]; w = np.clip(1 - np.linalg.norm(lg - SHARED, axis=1) / .12, 0, 1)[:, None]
    v[:, OFF["lg"]] = lg + w * (np.array(HANDLE[gun]) - SHARED); return {**c, "v": v}

SEG = [("Pelvis", "Spine1", .115), ("Spine1", "Spine2", .12), ("Spine2", "Neck", .11), ("Neck", "Head", .05)] + [(f"{s}_{a}", f"{s}_{b}", r) for s in "LR" for a, b, r in (("Clavicle", "UpperArm", .05), ("UpperArm", "Forearm", .048), ("Forearm", "Hand", .038), ("Hand", "Finger21", .03), ("Pelvis_", "Thigh", .08), ("Thigh", "Calf", .07), ("Calf", "Foot", .05), ("Foot", "Toe0", .04))]
def sheet(role, c, fr, path, picks=8, S=150):
    """capsule figure (left side red, right side blue, gun amber): side view and three quarter view, camera follows the root"""
    n = len(fr); idx = sorted({round(i * (n - 1) / (picks - 1)) for i in range(picks)}); w, h = 330, 300; img = Image.new("RGB", (w * len(idx), h * 2), (20, 21, 26)); d = ImageDraw.Draw(img)
    for col, k in enumerate(idx):
        P, Q, info = fr[k]
        for row, (yaw, pit) in enumerate(((90, 0), (205, 14))):   # camera direction
            cy, sy, cp, sp = *(f(np.radians(yaw)) for f in (np.cos, np.sin)), *(f(np.radians(pit)) for f in (np.cos, np.sin))
            r, f_ = np.array([-cy, 0, sy]), np.array([sy * cp, -sp, cy * cp]); r = -r; u = np.cross(f_, r); u = u if u[1] > 0 else -u; ox, oy = col * w + w / 2, row * h + h - 45
            pr = lambda p: (ox + p @ r * S, oy - p @ u * S, p @ f_)
            for g in np.arange(-1, 1.01, .5):
                for a, b in (((g, 0, -1), (g, 0, 1)), ((-1, 0, g), (1, 0, g))): a, b = pr(np.array(a)), pr(np.array(b)); d.line((a[0], a[1], b[0], b[1]), fill=(52, 55, 64))
            items = []
            for a, b, rad in SEG:
                pa = P[IX["Pelvis"]] if a.endswith("Pelvis_") else P[IX[a]]; pb = P[IX[b]]; colr = (222, 96, 88) if b.startswith("L_") else (92, 140, 232) if b.startswith("R_") else (196, 198, 204); items.append((pa, pb, rad, colr))
            hd = P[IX["Head"]]; H = Q[IX["Head"]]; items.append((hd + H @ [.09, 0, 0], hd + H @ [.12, 0, 0], .10, (225, 214, 190))); nose = hd + H @ [.08, 0, 0] + H @ rig.RESTR[IX["Head"]].T @ rig.V(0, 0, .11); items.append((nose, nose + [0, .001, 0], .025, (250, 160, 60)))
            g, G = info["gun"]; at = lambda *x: g + G @ rig.V(*x); amb = (240, 176, 64)
            shape = c.get("gun")
            if shape == "pistol": items += [(at(0, .065, -.03), at(0, .07, .17), .016, amb), (at(0, .04, 0), at(0, -.07, -.02), .015, (150, 110, 50))]
            elif shape == "launcher": items += [(at(0, .13, -.40), at(0, .13, .55), .040, amb), (at(0, .10, 0), at(0, -.06, -.02), .015, (150, 110, 50)), (at(0, .10, .20), at(0, -.04, .20), .013, (150, 110, 50))]
            else: items += [(at(0, .05, -.24), at(0, .06, .0), .028, (150, 110, 50)), (at(0, .06, 0), at(0, .07, .58), .022, amb), (at(0, .04, 0), at(0, -.06, -.02), .017, (150, 110, 50)), (at(0, .03, .11), at(0, -.13, .12), .018, (200, 140, 50))]
            for pa, pb, rad, colr in sorted(items, key=lambda x: -(x[0] + x[1]) @ f_):
                x0, y0, z0 = pr(pa); x1, y1, z1 = pr(pb); q = rad * S; dark = tuple(int(x * .45) for x in colr)
                for e, cc in ((1.5, dark), (0, colr)):
                    d.line((x0, y0, x1, y1), fill=cc, width=max(1, int(2 * (q + e)))); [d.ellipse((x - q - e, y - q - e, x + q + e, y + q + e), fill=cc) for x, y in ((x0, y0), (x1, y1))]
        d.text((col * w + 6, 4), f"{role}  {c['t'][k]:.3f} s", fill=(235, 235, 235))
    path.parent.mkdir(parents=True, exist_ok=True); img.save(path)

def main():
    from hk_spline_encode import encode_clip
    ap = argparse.ArgumentParser(); ap.add_argument("--only"); ap.add_argument("--sheets", action="store_true"); ap.add_argument("--hkx", action="store_true"); ap.add_argument("--v2", action="store_true"); a = ap.parse_args()
    doc = json.loads(IDS.read_text(encoding="utf-8")); J = families.jobs(doc); ids = {k: i for k, (_, _, i) in J.items()}
    made = {f: families.clips(f or "long") for f in {f for f, _, _ in J.values()} if f not in HANDLE}
    C = {k: for_gun(made[None][r], f) if f in HANDLE else made[f][r] for k, (f, r, _) in J.items()}
    only = a.only.split(",") if a.only else list(C); (OUT / "clips").mkdir(parents=True, exist_ok=True); man, rep, fails = {}, {}, 0
    for role in only:
        c = C[role]; fr = frames(c); bad, m = check(role.split("@")[0], c, fr); rep[role] = {"ok": not bad, "problems": bad, **m}; fails += bool(bad); print(("ok  " if not bad else "FAIL"), role, "; ".join(bad), flush=True)
        cid = ids.get(role); name = f"a000_{cid:06d}" if cid else role; moves = bool(np.abs(c["root"]).max() > .01)
        rm = [[float(l), 0., float(-f_), 0.] for l, f_ in c["root"]]
        enc = encode_clip([local(P, Q) for P, Q, _ in fr], (len(fr) - 1) / c["dur"], cid or 0, "c0000", root_motion=rm if moves else None, nr_name=name); (OUT / "clips" / f"{cid or role}.json").write_text(json.dumps(enc))
        man[role] = {"id": cid, "clip": name, "duration": round(enc["duration"], 4), "frames": len(fr), "loop": c["loop"], "root_distance_m": round(float(np.hypot(*c["root"][-1])), 3), "root_left_forward_m": [round(float(x), 3) for x in c["root"][-1]],
                     "speed_mps": round(float(np.hypot(*c["root"][-1])) / c["dur"], 3) if c["loop"] else None, "events": c.get("events", {}), "steps": c.get("steps", [])}
        if a.sheets: sheet(role, c, fr, OUT / "sheets" / f"{role}.png", 12 if c["dur"] > 1.1 and not c["loop"] else 8)
    if not a.only:
        (OUT / "check.json").write_text(json.dumps(rep, indent=1))
        (OUT / "manifest.json").write_text(json.dumps({"comment": "Original Nightwatch player motions, tools/nightwatch/motions/make.py. Seconds, metres. speed_mps: ground speed the loop is made for (playback rate = wanted / speed).", "skeleton": "c0000",
            "gun_frame": {"origin": "R_Weapon = right grip", "barrel": "R_Weapon +Y", "up": "R_Weapon +Z", "left": "R_Weapon +X", "foregrip_left_up_forward_m": [0, .035, .28]}, "clips": man}, indent=1))
    if a.hkx:
        r = subprocess.run([str(ROOT / "tools/NrTool/bin/out/NrTool.exe"), "nr-anims", str(OUT / "clips"), "c0000", str(OUT / "hkx")], capture_output=True, text=True); print(r.stdout[-300:], r.stderr[-500:]); fails += r.returncode != 0
    print(f"{len(only) - fails}/{len(only)} clean"); return 1 if fails else 0
if __name__ == "__main__": sys.exit(main())
