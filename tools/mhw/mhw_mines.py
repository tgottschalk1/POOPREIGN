"""ai.json "mhw.mines": what the controller needs to own a monster's dropped explosives (src/lab/mhw_signature.hpp):
release points in the character frame (the clip's real pose, flight lift included) and the body volumes that set them off.
The native bullets of the same releases are taken out of the clips, so each scale exists once."""
import math

import mhw_clips
import mhw_col
import mhw_hits

STRIKE = "StrikeRor2D59P2K10"  # impact host clip nearest the scale's 63 damage


# Shells that are ground blasts, not shots: their native bullets are taken out of a clip that fires nothing else.
# Radius, power = the shell's own object.col; positions and delays without a readable source are ESTIMATES (est).
#   at: "self" | "window" (the live hit volume nearest the release) | "ahead" (powder field in front, est) | "player" | "ring"
SHELL_BLASTS = {
    "em027": {5: {"at": "self", "volume": 5, "tell": 0},                       # supernova 16.5 m, warning while it gathers
              24: {"at": "ahead", "volume": 10, "delay": 0.45},                # powder -> large blast, 3.5 m
              28: {"at": "ahead", "volume": 10, "delay": 0.45}},
    "em105": {9: {"at": "window", "volume": 10, "delay": 0.35, "step": 3.5}, 28: {"at": "window", "volume": 10, "delay": 0.35, "step": 3.5},
              29: {"at": "window", "volume": 10, "delay": 0.35, "step": 1.5},
              13: {"at": "window", "volume": 13, "tell": 60},                  # super aura slam, 10 m
              18: {"at": "ring", "volume": 16, "delay": 1.1, "ring": (4, 18)}, 34: {"at": "ring", "volume": 16, "delay": 1.1, "ring": (4, 18)},
              35: {"at": "ring", "volume": 16, "delay": 1.1, "ring": (4, 18)}},
    "em103": {i: {"at": "window", "volume": i, "delay": 0.1} for i in (20, 21, 23, 24, 30, 31, 35, 36, 37, 38)},
}
# Blasts the action code fires (no shell in the timeline): (bank, motion) -> [(frame, at, volume shell, extra)], est
CODE_BLASTS = {
    "em027": {(8, m): [(3, "player", 4, {"delay": 1.0, "reach": 14.0})] for m in (67, 190, 305)},  # small nova: 5.5 m
    # the dive's spikes leave every limb at the impact (tremor at frame 13 of 2:87): black ones, 5 m each
    "em103": {(2, 87): [(14, limb, 3, {"delay": 0.05 * k}) for k, limb in enumerate(("mouth", "hand_l", "hand_r", "wing_l", "wing_r", "tail2"))]},
}
# Beams whose ground contact erupts: a blast of the impact shell every `every` frames, `delay` s after the beam passed (est)
BEAM_ERUPTION = {"em105": {"volume": 11, "every": 48, "delay": 1.0, "line": {(8, 14): 147, (8, 12): 147}}}
# impact host clips (damage, name) by falling damage: light, get-down, launch
STRIKES = [(25, "StrikeRor2D25P2K10"), (37, "StrikeRor2D37P2K60"), (47, "StrikeRor2D47P2K10"), (59, "StrikeRor2D59P2K10"), (74, "StrikeRor2D74P2K60"),
           (94, "StrikeRor2D94P2K10"), (149, "StrikeRor2D149P3K40"), (187, "StrikeRor2D187P3K10")]
BURIED = ("em007", "em108")


def volume(em, shell):
    """(radius m, power) of a shell's strongest volume."""
    h = max(mhw_col.shell_hits(em, shell), key=lambda x: (x["power"], x["radius_m"]))
    return h["radius_m"], h["power"]


def buried(em, bank, motion, frames, pose):
    """[[from s, to s]] with every bone below the ground (tops <= 0.3 m)."""
    fs = [min(frames, f) for f in range(0, int(frames) + 4, 4)]
    low = [max(float(w[1, 3]) for w in pose(f)[2:]) <= 0.3 for f in fs]
    out = []
    for f, v in zip(fs, low):
        if v and out and out[-1][1] is None:
            continue
        if v:
            out.append([f, None])
        elif out and out[-1][1] is None:
            out[-1][1] = f - 4
    return [[round(a / mhw_hits.SRC_FPS, 3), round((frames + 6 if b is None else b) / mhw_hits.SRC_FPS, 3)] for a, b in out]


def bursts(em, bank, motion, action, pose, per_power):
    out = []
    if action.startswith(("THREAT", "DISCOVER", "DAMAGE", "SEARCH")):
        return out
    releases = mhw_hits.shell_releases(em, bank, motion)
    wins = [w for w in mhw_col.attack_windows(em, bank, motion) if w["category"] == "hit"]
    node = mhw_clips.function_nodes(em)

    def add(f, at, shell, **o):
        radius, power = volume(em, shell)
        want = power * per_power
        e = {"t": round(f / mhw_hits.SRC_FPS, 3), "radius": radius, "strike": min(STRIKES, key=lambda s: abs(s[0] - want))[1],
             "at": [round(float(v), 2) for v in at], "delay": round(o.pop("delay", 0.0), 2)}
        tell = o.pop("tell", None)
        if tell is not None:
            e["tell"] = round(min(f, tell if tell == 0 else f - tell) / mhw_hits.SRC_FPS, 3)
        out.append({**e, **o})

    seen = {}
    for f, shell, _ in releases:
        c = SHELL_BLASTS.get(em, {}).get(shell)
        if not c:
            continue
        n = seen[shell] = seen.get(shell, -1) + 1
        extra = {k: c[k] for k in ("delay", "tell") if k in c}
        if c["at"] == "self":
            add(f, (0, 1.5, 0), c["volume"], **extra)
        elif c["at"] == "ring":
            add(f, (0, 0, 0), c["volume"], ring=[*c["ring"], 1], **extra)
        elif c["at"] == "ahead":
            if n < 12:  # rows of three, walking away from the jaw
                add(f, ((n % 3 - 1) * (2.0 + 0.8 * (n // 3)), 0, -(4.5 + 2.6 * (n // 3))), c["volume"], **extra)
        else:
            at = (0.0, 0.0, -5.0)
            near = min(wins, key=lambda w: max(0, w["start"] - f, f - w["end"]), default=None)
            pts = [pose(f)[node[s["bones"][0]]][:3, 3] for s in mhw_col.shapes(em, near["group"]) if s["bones"][0] in node] if near else []
            if pts:
                at = max(pts, key=lambda p: p[0] ** 2 + p[2] ** 2)
            # the rows run on outward from the blow; a sweep already carries its volume along
            k = 0 if "SWEEP" in action else n * c.get("step", 0) / max(0.1, math.hypot(at[0], at[2]))
            add(f, (at[0] * (1 + k), 0, at[2] * (1 + k)), c["volume"], **extra)
    for f, at, shell, o in CODE_BLASTS.get(em, {}).get((bank, motion), []):
        o = dict(o)
        if at == "player":
            add(f, (0, 0, 0), shell, on_player=o.pop("reach"), **o)
        else:
            p = pose(f)[mhw_hits._node(em, at)][:3, 3]
            add(f, (p[0], 0, p[2]), shell, **o)
    beam = BEAM_ERUPTION.get(em)
    if beam:
        sweep = mhw_hits.BEAM_SWEEP.get(em, {}).get((bank, motion))
        for f in range(sweep[0], sweep[1] + 1, beam["every"]) if sweep else ():
            yaw, reach, mouth = mhw_hits.head_aim(em, bank, motion, f)
            add(f, (mouth[0] + math.sin(yaw) * reach, 0, mouth[2] - math.cos(yaw) * reach), beam["volume"], delay=beam["delay"])
        if (bank, motion) in beam["line"]:
            for k, d in enumerate((14, 18, 22, 26)):
                add(beam["line"][bank, motion] + 4 * k, (0, 0, -d), beam["volume"], delay=beam["delay"])
    return out


def attach_bursts(em, motions, motion_actions, lift, tae_events, hit_report, out):
    """Adds "bursts" / "under" to the clips of `out` (ai.json mhw.mines)."""
    if em not in SHELL_BLASTS and em not in BURIED:
        return out
    if "mouth" not in mhw_hits.DUMMIES.get(em, {}):
        raise ValueError(em, "mhw_hits.DUMMIES not filled")
    rated = [h["damage"] / h["power"] for h in hit_report if h.get("power") and h.get("damage")]
    per_power = sum(rated) / len(rated) if rated else 1.8
    out = out or {"blast": 2.25, "chain": 4.0, "touch": 0.8, "strike": STRIKE, "clips": {}}
    for bank, motion in motions:
        cid = mhw_clips.clip_id(bank, motion)
        frames = mhw_clips._lmt(em, "00", bank)[motion].frames
        pose = lambda f: mhw_clips.pose_model(em, bank, motion, f, mhw_clips.lift_at(lift, (bank, motion), f / max(1, frames)))  # noqa: B023,E731
        found = bursts(em, bank, motion, motion_actions.get((bank, motion), ""), pose, per_power) if em in SHELL_BLASTS else []
        under = buried(em, bank, motion, frames, pose) if em in BURIED else []
        if not found and not under:
            continue
        c = out["clips"].setdefault(str(cid), {"drops": [], "bodies": []})
        c.update(**({"bursts": found} if found else {}), **({"under": under} if under else {}))
        shells = {s for _, s, _ in mhw_hits.shell_releases(em, bank, motion)}
        ours = set(SHELL_BLASTS.get(em, {}))
        if shells & ours and all(s in ours or mhw_hits.reaction_shell(em, s) for s in shells):
            tae_events[cid] = [e for e in tae_events.get(cid, []) if e["type"] != 2]
    return out if out["clips"] else None


def block(em, motions, motion_actions, lift, tae_events, hit_report):
    bomb = mhw_hits.BOMBS.get(em)
    if not bomb:
        return None
    judges = {h["judge"] for h in hit_report if h.get("kind") == "bomb"}
    skel = mhw_clips.mhw_mod3.read(mhw_clips.ROOT / f"extracted/mhw/files/em/{em}/00/mod/{em}_00.mod3", lods=())[0]
    node = {b.function: b.index + 1 for b in skel if b.function >= 0}
    clips = {}
    for bank, motion in motions:
        cid = mhw_clips.clip_id(bank, motion)
        frames = mhw_clips._lmt(em, "00", bank)[motion].frames
        pose = lambda f: mhw_clips.pose_model(em, bank, motion, f, mhw_clips.lift_at(lift, (bank, motion), f / max(1, frames)))  # noqa: B023,E731
        action = motion_actions.get((bank, motion), "")
        drops, bodies = [], []
        for f, shell, bone in mhw_hits.shell_releases(em, bank, motion):
            name = bomb.get("actions", {}).get(action, bomb["shells"].get(shell)) if shell in bomb["shells"] else None
            if name is None or bone not in node:
                continue
            mode, at = bomb["modes"][name], pose(f)[node[bone]][:3, 3]
            drops.append({"mode": name, "t": round(f / mhw_hits.SRC_FPS, 3), "at": [round(float(v), 2) for v in at], "speed": mode["speed"],
                          "spread": mode["spread"], "count": mode["per_spawn"], "fuse": mode.get("fuse", bomb["fuse"])})
        for w in mhw_col.attack_windows(em, bank, motion):
            if w["category"] != "hit":
                continue
            world = pose((w["start"] + w["end"]) / 2)
            for s in mhw_col.shapes(em, w["group"])[:8]:
                if s["bones"][0] in node:
                    at = world[node[s["bones"][0]]][:3, 3]
                    bodies.append([round(w["start"] / mhw_hits.SRC_FPS, 3), round(w["end"] / mhw_hits.SRC_FPS, 3),
                                   *(round(float(v), 2) for v in at), round(s["radius"] / 100 + 0.4, 2)])
        if drops or bodies:
            clips[str(cid)] = {"drops": drops, "bodies": bodies}
        if drops:
            tae_events[cid] = [e for e in tae_events.get(cid, []) if not (e["type"] == 2 and any(s["offset"] == 8 and s["i32"] in judges for s in e["set"]))]
    return {"blast": bomb["blast"], "chain": 4.0, "touch": 0.8, "strike": STRIKE, "clips": clips}
