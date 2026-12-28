"""Own motions of the Minecraft weapons (docs/BLOCK_AND_VIKING_WEAPONS.md), on the Nightwatch motion rig.

    tools/.venv/Scripts/python.exe tools/weapons/block/motions.py [--sheets] [--hkx]
Clips are a000_<id> in the player's a00_hi archive; the new class' attacks borrow them (NrSectionCopy.cs)."""
import json, subprocess, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[3]; sys.path[:0] = [str(ROOT/"tools/nightwatch/motions"), str(ROOT/"tools/ror2")]
import make, rig  # noqa: E402
from clips import keys  # noqa: E402
from rig import pose, local  # noqa: E402
OUT = ROOT/"extracted/block/motions"; IDS = {"sword_swing": 861010, "sword_run": 861011, "sword_air": 861012, "sword_land": 861013, "sword_sweep": 861040, "trident_hold": 861050, "trident_throw": 861060, "trident_air": 861062}

# one-handed guard: right foot back, blade up and forward, left hand free at the side
GUARD = pose(pel=(0, .91, 0), rot=(-20, 4, 0), chest=(-4, 4, 0), head=(12, 2, 0), fl=(.13, .11, .16), fr=(-.13, .11, -.16), fla=(4, 0), fra=(-34, 0),
             gp=(-.17, -.30, .24), gr=(6, 42, 0), lw=1, lh=(.27, .02, .12), el=(.6, -.6, -.6), er=(-.8, -.8, -.3))


def arm():
    """Minecraft's arm swing (6 ticks = 0.3 s): the arm snaps up over the right shoulder, chops diagonally down to the left and is back at once;
    the body barely turns, the feet stay where they are"""
    up = pose(GUARD, rot=(-27, 2, -1), chest=(-8, -1, 0), head=(17, 3, 0), gp=(-.25, .20, .12), gr=(-10, 96, 12), er=(-1, -.2, -.3))
    mid = pose(GUARD, rot=(-14, 5, 0), chest=(1, 6, 0), head=(6, 2, 0), gp=(-.10, .02, .46), gr=(10, 14, 20), er=(-1, -.6, 0))
    low = pose(GUARD, rot=(-8, 6, 0), chest=(7, 8, 0), head=(1, 1, 0), gp=(.02, -.26, .38), gr=(32, -38, 24), er=(-.9, -.5, .1))
    return up, mid, low


def swing(step, end=1.4):
    """step: how far the body goes meanwhile (short: a chop from the stand; long: the sprint glides on)"""
    T = .20 if step < .5 else .40; go = lambda t: (0., step*float(np.clip((t-.02)/T, 0, 1)**2*(3-2*np.clip((t-.02)/T, 0, 1))))
    w = lambda t, p: (p[0]-go(t)[0], p[1], p[2]-go(t)[1])          # a foot that stays where it is in the world
    fl0, fr0 = (.13, .11, .16), (-.13, .11, -.16); fl1, fr1 = (.13, .11, .16+step), (-.13, .11, -.16+step); up, mid, low = arm()
    if step < .5:
        ks = [(0, GUARD), (.07, pose(up, fl=(.13, .14, w(.07, (0, 0, .16))[2]+.3*step), fr=w(.07, fr0))), (.14, pose(mid, fl=w(.14, fl1), fr=w(.14, fr0), fra=(-34, 10), toe=(0, 10))),
              (.22, pose(low, fl=w(.22, fl1), fr=w(.22, (-.13, .13, -.16+.4*step)), fra=(-34, 14), toe=(0, 14))), (.30, pose(GUARD, rot=(-15, 4, 0), gp=(-.12, -.32, .30), gr=(16, 10, 8), fl=w(.30, fl1), fr=w(.30, (-.13, .13, -.16+.8*step)))),
              (.42, pose(GUARD, fl=w(.42, fl1), fr=w(.42, fr1))), (end, GUARD)]
    else:                                                           # one long stride: the left foot is down at .14, the right passes it and lands at .40
        fl1 = (.13, .11, .16+.55*step); fr1 = (-.13, .11, -.16+step); lean = 8
        run = lambda p, **k: pose(p, pel=(0, .88, .02), **k)
        ks = [(0, GUARD), (.07, run(up, rot=(-27, lean, -1), fl=(.13, .18, w(.07, (0, 0, .16+.3*step))[2]), fr=w(.07, fr0), fra=(-34, 14), toe=(0, 14))), (.14, run(mid, rot=(-14, lean+2, 0), fl=w(.14, fl1), fr=w(.14, (-.13, .15, -.12)), fra=(-34, 26), toe=(0, 26))),
              (.22, run(low, rot=(-8, lean+2, 0), fl=w(.22, fl1), fr=(-.13, .22, -.20), fra=(-20, 30), toe=(0, 12))), (.31, run(GUARD, rot=(-15, lean, 0), gp=(-.12, -.32, .30), gr=(16, 10, 8), fl=w(.31, (.13, .13, fl1[2])), fr=(-.13, .20, .12), fra=(-20, 0))),
              (.42, pose(GUARD, pel=(0, .885, .02), fl=w(.42, (.13, .13, fl1[2]+.05)), fr=w(.42, (-.13, .11, -.16+step)), fla=(4, 12))), (.58, pose(GUARD, fl=(.13, .11, .16), fr=w(.58, fr1))), (end, GUARD)]
    return keys(end, ks, go, events={"hit": (.10, .22)})


TUCK = dict(pel=(0, .95, 0), fl=(.13, .36, .16), fr=(-.13, .30, -.20), fla=(14, 0), fra=(-6, 26), toe=(0, 14))     # legs of somebody in the air


def air():
    """the same arm swing between jump and ground: the legs hang, no root motion"""
    up, mid, low = arm(); g = pose(GUARD, **TUCK); d = pose(g, fl=(.13, .28, .14), fr=(-.13, .24, -.18))
    return keys(1.0, [(0, g), (.07, pose(up, **TUCK)), (.14, pose(mid, **TUCK)), (.22, pose(low, **TUCK)), (.30, pose(g, rot=(-15, 4, 0), gp=(-.12, -.32, .30), gr=(16, 10, 8))), (.42, g), (1.0, d)], events={"hit": (.10, .22)})


def land():
    """down on both feet: a short bend of the knees"""
    low = pose(GUARD, pel=(0, .78, .02), rot=(-18, 12, 0), head=(12, -6, 0), gp=(-.17, -.32, .26))
    return keys(1.5, [(0, pose(GUARD, pel=(0, .88, .01))), (.10, low), (.18, low), (.45, GUARD), (1.5, GUARD)])


def sweep():
    """the strong attack: the same quick chop, held flat from right to left"""
    step = .35
    def go(t): u = float(np.clip((t-.02)/.20, 0, 1)); return (0., step*u*u*(3-2*u))
    w = lambda t, p: (p[0], p[1], p[2]-go(t)[1])
    fl0, fr0 = (.13, .11, .16), (-.13, .11, -.16); fl1, fr1 = (.13, .11, .16+step), (-.13, .11, -.16+step)
    back = pose(GUARD, rot=(-32, 4, -1), chest=(-14, 3, 0), head=(26, 2, 0), gp=(-.34, -.14, .06), gr=(4, -62, 88), er=(-1, -.5, -.5))
    mid = pose(GUARD, rot=(-16, 5, 0), chest=(0, 5, 0), head=(10, 2, 0), gp=(-.14, -.13, .47), gr=(2, 0, 88), er=(-1, -.4, 0))
    out = pose(GUARD, rot=(-6, 5, 0), chest=(10, 6, 0), head=(-2, 0, 0), gp=(.06, -.14, .40), gr=(0, 52, 88), er=(-.9, -.4, .2))
    ks = [(0, pose(GUARD, gp=(-.24, -.24, .16), gr=(5, -12, 48))), (.07, pose(back, fl=(.13, .14, w(.07, (0, 0, .16))[2]+.3*step), fr=w(.07, fr0))), (.15, pose(mid, fl=w(.15, fl1), fr=w(.15, fr0), fra=(-34, 10), toe=(0, 10))),
          (.22, pose(out, fl=w(.22, fl1), fr=w(.22, (-.13, .13, -.16+.4*step)), fra=(-34, 14), toe=(0, 14))), (.32, pose(GUARD, rot=(-14, 4, 0), gp=(-.06, -.22, .34), gr=(2, 44, 44), fl=w(.32, fl1), fr=w(.32, (-.13, .13, -.16+.8*step)))),
          (.46, pose(GUARD, fl=w(.46, fl1), fr=w(.46, fr1))), (1.5, GUARD)]
    return keys(1.5, ks, go, events={"hit": (.10, .22)})


def throw(hold):
    """the trident throw: held high beside the head, prongs forward, then an overhand cast with a step. hold: the strong attack held
    down, leaves the hand at .80 s (the DLL and stage.py know it as CAST)"""
    step, h = .45, (.68 if hold else .22); k0 = h
    def go(t): u = float(np.clip((t-k0)/.20, 0, 1)); return (0., step*u*u*(3-2*u))
    w = lambda t, p: (p[0], p[1], p[2]-go(t)[1])
    fl0, fr0 = (.14, .11, .16), (-.14, .11, -.18); fl1, fr1 = (.14, .11, .16+step), (-.14, .11, -.18+step)
    aim = pose(GUARD, rot=(-42, -4, -3), chest=(-22, -6, 0), head=(56, 4, 0), pel=(0, .89, -.06), fl=fl0, fr=fr0, gp=(-.26, .20, -.10), gr=(0, 4, 0), lh=(.12, .06, .40), er=(-1, -.1, -.5))
    tense = pose(aim, rot=(-47, -6, -3), pel=(0, .88, -.08), gp=(-.27, .21, -.15), gr=(0, 7, 0))
    cast = pose(GUARD, rot=(6, 8, 0), chest=(8, 8, 0), head=(-6, 2, 0), pel=(0, .875, .04), gp=(-.12, .16, .48), gr=(0, -4, 0), lh=(.28, -.06, .02), er=(-1, .1, .2))
    out = pose(GUARD, rot=(22, 16, 2), chest=(14, 14, 0), head=(-20, -4, 0), pel=(0, .865, .05), gp=(.04, -.24, .40), gr=(14, -48, 0), lh=(.30, -.04, -.12), er=(-.9, -.2, .3))
    lead = [(0, GUARD), (.20, aim), (h, tense)] if hold else [(0, pose(GUARD, gp=(-.2, .02, .16), gr=(0, 4, 0))), (.14, aim), (h, tense)]
    a = lambda d: h+d
    ks = lead+[(a(.12), pose(cast, fl=w(a(.12), (.14, .13, .16+.7*step)), fr=w(a(.12), (-.14, .14, -.18+.2*step)), fra=(-34, 18), toe=(0, 18))),
               (a(.24), pose(out, fl=w(a(.24), fl1), fr=w(a(.24), (-.14, .16, -.18+.5*step)), fra=(-34, 26), toe=(0, 26))),
               (a(.36), pose(out, rot=(25, 17, 2), fl=w(a(.36), fl1), fr=w(a(.36), (-.14, .16, -.18+.65*step)), fra=(-34, 24), toe=(0, 24))),
               (a(.64), pose(GUARD, rot=(-6, 4, 0), chest=(0, 4, 0), gp=(-.18, -.10, .34), gr=(0, 10, 0), fl=w(a(.64), fl1), fr=w(a(.64), (-.14, .13, -.18+.9*step)), lh=(.26, .02, .06))),
               (a(.92), pose(GUARD, fl=w(a(.92), fl1), fr=w(a(.92), fr1))), (a(1.6), GUARD)]
    return keys(round((h+1.6)*30)/30, ks, go, events={"hit": (h+.12, h+.16)})


def throw_air():
    """the cast in the air: no step, no root motion, leaves the hand at .30 s"""
    aim = pose(GUARD, rot=(-42, -4, -3), chest=(-22, -6, 0), head=(56, 4, 0), gp=(-.26, .20, -.10), gr=(0, 4, 0), lh=(.12, .06, .40), er=(-1, -.1, -.5)); g = pose(GUARD, gp=(-.2, .02, .16), gr=(0, 4, 0))
    cast = pose(GUARD, rot=(6, 8, 0), chest=(8, 8, 0), head=(-6, 2, 0), gp=(-.12, .16, .48), gr=(0, -4, 0), lh=(.28, -.06, .02), er=(-1, .1, .2)); out = pose(GUARD, rot=(18, 14, 2), chest=(12, 12, 0), head=(-16, -4, 0), gp=(.02, -.22, .40), gr=(14, -46, 0), lh=(.30, -.04, -.12), er=(-.9, -.2, .3))
    return keys(1.0, [(t, pose(p, **TUCK)) for t, p in ((0, g), (.12, aim), (.19, pose(aim, rot=(-46, -5, -3))), (.30, cast), (.42, out), (.52, out), (.80, GUARD), (1.0, GUARD))], events={"hit": (.30, .34)})


def main():
    from hk_spline_encode import encode_clip
    (OUT/"clips").mkdir(parents=True, exist_ok=True); bad = 0
    for role, c in {"sword_swing": swing(.30), "sword_run": swing(1.0), "sword_air": air(), "sword_land": land(), "sword_sweep": sweep(), "trident_hold": throw(True), "trident_throw": throw(False), "trident_air": throw_air()}.items():
        fr = make.frames(c); probs = []; i = IDS[role]
        for s in "LR":
            e = max(x[f"foot_{s}"] for *_, x in fr); h = max(x[f"hand_{s}"] for *_, x in fr)
            if e > .03: probs.append(f"{s} leg {e*100:.1f} cm short")
            if h > .03: probs.append(f"{s} arm {h*100:.1f} cm short")
        low = min(min(make.contact(P, Q).values()) for P, Q, _ in fr)
        if low < -.03: probs.append(f"sinks {low*100:.1f} cm")
        L = np.array([[np.r_[q] for _, q, _ in local(P, Q)] for P, Q, _ in fr]); st = 2*np.degrees(np.arccos(np.clip(np.abs((L[1:]*L[:-1]).sum(-1)), 0, 1))); k = np.unravel_index(st.argmax(), st.shape)
        if st.max() > 95: probs.append(f"{rig.NAMES[k[1]]} jumps {st.max():.0f} deg at frame {k[0]}")
        print("ok  " if not probs else "FAIL", role, "; ".join(probs), f"| fastest {rig.NAMES[k[1]]} {st.max():.0f} deg/frame"); bad += bool(probs)
        rm = [[float(l), 0., float(-f), 0.] for l, f in c["root"]]
        (OUT/"clips"/f"{i}.json").write_text(json.dumps(encode_clip([local(P, Q) for P, Q, _ in fr], (len(fr)-1)/c["dur"], i, "c0000", root_motion=rm, nr_name=f"a000_{i}")))
        if "--sheets" in sys.argv:
            a = 14 if "hold" in role else 0; cut = dict(c, t=c["t"][a:a+18], v=c["v"][a:a+18], root=c["root"][a:a+18]); make.sheet(role, cut, fr[a:a+18], OUT/f"{role}.png")
    if "--hkx" in sys.argv:
        for d in ("clips", "hkx"):                                  # clips of an older version of this file would be staged along
            for f in (OUT/d).glob("*"): f.unlink() if not any(str(i) in f.name for i in IDS.values()) else None
        r = subprocess.run([str(ROOT/"tools/NrTool/bin/out/NrTool.exe"), "nr-anims", str(OUT/"clips"), "c0000", str(OUT/"hkx")], capture_output=True, text=True); print(r.stdout[-200:], r.stderr[-300:]); bad += r.returncode
    return bool(bad)


if __name__ == "__main__": sys.exit(main())
