"""Targeted measurements for the weapon mechanics (data/weapons/weapon_mechanics.json), lab running, any place:
takes.py hammer   # charge level by hold time, Power Charge damage
takes.py db       # demon mode: stamina, gauge, archdemon moves
Prints the action sequence of every test; hammer damage and Dual Blades memory via hmem.py."""
import json, sys, threading, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explore_all as X, hmem as H, mhwlab as M, weapon_explore as wx
Y, B, A = 0x8000, 0x2000, 0x1000


def pad(b=0, rt=0, sec=.05, wait=0.):
    return [f"{b:04x} 0 {rt} 0 0 {sec:.3f}"] + ([f"wait {wait:.3f}"] if wait else [])


def popups():
    p = M.LAB / "popup_pad.txt"; p.write_text("1000 0 0 0 0 0.150\nwait 1.0\nend\n")
    for _ in range(5): M.cmd(["padfile", str(p)]); time.sleep(3)


def run(tests, tag, keep_front=False):
    lines = []
    for name, steps in tests.items():
        lines += ["drawn", "wait 1.2", f"label {name}", *steps, "wait 2.5", "end", "wait 0.4"]
    done = []
    def keep():
        while not done:
            time.sleep(1.1); (M.LAB / "reflab_cmd.txt").write_text("front 420\n")
    n = X.count()
    if keep_front: M.cmd(["speed", "0.01"]); time.sleep(.5); M.cmd(["front", "420"]); time.sleep(1)
    M.cmd(["record", "on", tag]); time.sleep(.4)
    path = wx.LAB / f"explore_{tag}.txt"; path.write_text("\n".join(lines) + "\n")
    M.cmd(["padfile", str(path)]); time.sleep(1.2)
    if keep_front: threading.Thread(target=keep, daemon=True).start()
    end = time.time() + 600
    while time.time() < end and not any('"ev":"padend"' in l for l in X.lines_after(n)): time.sleep(3)
    done.append(1); recs = [json.loads(l) for l in X.lines_after(n)]
    seqs = wx.sequences(recs); hp, out = None, {k: [] for k in seqs}; label, t0 = None, 0
    for r in recs:
        if r["ev"] == "hlabel": label, t0 = r["label"], r["t"]
        if r["ev"] == "frame" and "hp" in r:
            v = r["hp"][0] if isinstance(r["hp"], list) else r["hp"]
            if hp is not None and v < hp and label: out[label].append((round(r["t"] - t0, 2), round(hp - v, 1)))
            hp = v
    for k, s in seqs.items():
        print(k, [(t, a[1], m[1], round(f)) for t, a, m, f in s], "DMG", out[k], flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "hammer":
        H.swap("wp04"); popups()
        t = {f"hold{int(h*100)}": pad(rt=255, sec=h) for h in (1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9)}
        run(t, "tk_hammer1")
        plain = pad(Y, sec=.05, wait=2.2) + pad(rt=255, sec=1.0, wait=1.8) + pad(rt=255, sec=2.0, wait=1.8) + pad(rt=255, sec=3.2, wait=3.2)
        run({"plain": plain, "buffed": pad(rt=255, sec=.9) + pad(B, 255, .1) + pad(rt=255, sec=1.6, wait=2.2) + plain}, "tk_hammer2", True)
    elif sys.argv[1] == "gl":
        H.swap("wp07"); popups()
        def seq(*k, gap=.9): return [l for b, rt in k for l in pad(b, rt, .05, gap)]
        load = pad(rt=255, sec=.5) + pad(B, 255, .1) + ["wait 2.6"]  # guard, then reload
        y, b, yb = (Y, 0), (B, 0), (Y | B, 0)
        if len(sys.argv) > 2:  # does this weapon have shells at all?
            run({"probe": seq(b, gap=1.5) + load + seq(b, gap=1.5)}, "tk_glp"); sys.exit()
        run({
            "reload": load, "shell": load + seq(b, b, b, gap=1.1), "stab_shell": load + seq(y, b, y, b),
            "charged": load + pad(B, sec=2.2, wait=2.), "stab_charged": load + seq(y) + pad(B, sec=2.2, wait=2.),
            "up_shell": load + seq(yb, b, b, gap=1.2), "up_charged": load + seq(yb) + pad(B, sec=2.2, wait=2.),
            "slam_burst": load + seq(yb, y, b, gap=1.3) + ["wait 2"], "slam_sweep": load + seq(yb, y, y, b, gap=1.3) + ["wait 2"],
            "guard_shell": load + pad(rt=255, sec=.4) + pad(Y, 255, .1) + ["wait .8"] + seq(b, b),
            "wyvern": load + pad(rt=255, sec=.4) + pad(Y | B, 255, .1) + ["wait 7"],
            "quick": load + seq(b) + pad(B, 255, .1) + ["wait 1.5"] + seq(b), "stab_wyvern": load + seq(y) + pad(Y | B, 255, .1) + ["wait 7"],
        }, "tk_gl", True)
    else:
        H.swap("wp02"); popups()
        def seq(*k, gap=.75): return [l for b, rt in k for l in pad(b, rt, .05, gap)]
        RT = (0, 255); y, b, yb = (Y, 0), (B, 0), (Y | B, 0)
        tests = {
            "demon_y": seq(RT) + seq(*[y] * 8), "demon_b": seq(RT) + seq(*[b] * 6), "demon_yb": seq(RT, yb) + ["wait 3"],
            "demon_off": seq(RT) + ["wait 1"] + seq(RT), "demon_combo_off": seq(RT, y, y, RT, y, y),
            "demon_dodge": seq(RT) + pad(A, wait=.6) + pad(A, wait=.6) + pad(Y, wait=1), "demon_yleft": seq(RT, y, y),
            "arch_yb": seq(RT) + seq(*[y] * 6) + seq(yb) + ["wait 3"] + seq(RT) + ["wait 1"] + seq(yb, gap=.4) + seq(*[y] * 6),
            "arch_b": seq(b) + seq(*[b] * 5), "arch_y": seq(*[y] * 6),
        }
        run(tests, "tk_db1", True)
        H.play("db_demon", [l for t in (seq(RT) + ["wait 6"], seq(RT, *[y] * 9), seq(RT), ["wait 12"], seq(yb), ["wait 4"]) for l in t])
