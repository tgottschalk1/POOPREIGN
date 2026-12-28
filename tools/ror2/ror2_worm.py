"""Magma Worm locomotion as baked clips (RoR2 moves the worm procedurally: WormBodyPositions2 places every segment
bone on the head's delayed path; there are no body animations to convert).

The head follows a designed world path; every segment sits on the same path at its rest arc-length behind the head
(the source's follow-the-head behaviour) and is turned from its rest direction onto the path tangent. Clips:
  WormTravel  surfacing sine wave, root motion forward (walk/run)
  WormIdle    the same wave in place
  WormLeap    dive, breach in front, arc and slam down (attack; impact time returned)
  WormBlink   dive deep, (teleport while underground), erupt from below the target (utility)
  WormSpawn   erupt from the ground (intro)
  WormDeath   collapse onto the ground
Returns {name: (frames [per frame: {bone index: world 4x4}], root motion samples or None, markers)}.
"""
import math

import numpy as np


def _rotation_between(a, b):
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(np.dot(a, b))
    if c < -0.9999:  # opposite: 180 deg about any perpendicular axis
        axis = np.cross(a, [1, 0, 0]) if abs(a[0]) < 0.9 else np.cross(a, [0, 1, 0])
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    vx = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + vx + vx @ vx / (1 + c)


class Path:
    """Dense head trajectory (time-parametrized) with arc-length lookup."""

    def __init__(self, fn, t0, t1, dt=1 / 240):
        self.t = np.arange(t0, t1 + dt, dt)
        self.p = np.array([fn(x) for x in self.t])
        seg = np.linalg.norm(np.diff(self.p, axis=0), axis=1)
        self.s = np.concatenate([[0.0], np.cumsum(seg)])

    def head_s(self, t):
        return float(np.interp(t, self.t, self.s))

    def at_s(self, s):
        s = min(max(s, 0.0), self.s[-1])
        return np.array([np.interp(s, self.s, self.p[:, k]) for k in range(3)])


def _smooth(keys):
    """Piecewise cosine-eased interpolation through (t, value) keys."""
    def f(t):
        if t <= keys[0][0]:
            return keys[0][1]
        for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
            if t <= t1:
                u = (t - t0) / (t1 - t0)
                u = 0.5 - 0.5 * math.cos(math.pi * u)
                return v0 + (v1 - v0) * u
        return keys[-1][1]
    return f


def _axis_angle(axis, deg):
    a = np.asarray(axis, float)
    a = a / (np.linalg.norm(a) or 1.0)
    t = math.radians(deg)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(t) * k + (1 - math.cos(t)) * (k @ k)


def synth(rest_world, chain, fps=30, travel_speed=12.0, wavelength=24.0, amplitude=3.0, depth=-1.0, unit=1.0, roll=0.0):
    """rest_world: {bone: 4x4 rest world (unit scale)}; chain: [head, neck1, ...] bone indices (head first).
    The path is designed in RoR2 metres; unit = Nightreign metres per RoR2 metre (roster world_scale)."""
    pos = [rest_world[b][:3, 3] for b in chain]
    lengths = [0.0]
    for a, b in zip(pos, pos[1:]):
        lengths.append(lengths[-1] + float(np.linalg.norm(b - a)))
    rest_dir = [(pos[i - 1] - pos[i]) if i > 0 else (pos[0] - pos[1]) for i in range(len(chain))]
    body = lengths[-1]
    k = max(1.0, body / unit / 23.0)  # designed for a 23 m body; longer worms get proportionally bigger arcs
    travel_speed, wavelength, amplitude, depth = travel_speed * k ** 0.5 * unit, wavelength * k * unit, amplitude * k * unit, depth * k * unit
    k *= unit  # every designed distance below scales with the world
    clips = {}

    def pose(path, t, root):
        s_head = path.head_s(t)
        world = {}
        for i, b in enumerate(chain):
            p = path.at_s(s_head - lengths[i])
            ahead = path.at_s(s_head - lengths[i] + 0.5)
            d = ahead - p
            if np.linalg.norm(d) < 1e-6:
                d = rest_dir[i]
            m = np.eye(4)
            m[:3, :3] = _rotation_between(rest_dir[i], d) @ rest_world[b][:3, :3]
            if roll:  # RoR2 orients each segment from its path direction and world up; roll fixes a belly-up rest pose
                m[:3, :3] = _axis_angle(d, roll) @ m[:3, :3]
            m[:3, 3] = p - root
            world[b] = m
        return world

    # Travel / idle: y = depth + A sin(2 pi s / lambda) along -Z
    def travel_fn(v):
        return lambda t: np.array([0.0, depth + amplitude * math.sin(2 * math.pi * v * t / wavelength), -v * t])
    period = wavelength / travel_speed
    n = int(round(period * fps)) + 1
    path = Path(travel_fn(travel_speed), -body / travel_speed - 2, period + 1)
    frames, root = [], []
    for f in range(n):
        t = f / fps
        r = np.array([0.0, 0.0, -travel_speed * t])
        frames.append(pose(path, t, r))
        root.append([0.0, 0.0, -travel_speed * t, 0.0])
    clips["WormTravel"] = (frames, root, {})
    idle_v = travel_speed / 2
    period_i = wavelength / idle_v
    path = Path(travel_fn(idle_v), -body / idle_v - 2, period_i + 1)
    frames = [pose(path, f / fps, np.array([0.0, 0.0, -idle_v * f / fps])) for f in range(int(round(period_i * fps)) + 1)]
    clips["WormIdle"] = (frames, None, {})

    # Leap: dive, breach ~14 m ahead, arc, slam ~26 m ahead
    dur = 3.4
    fwd = _smooth([(0.0, 0.0), (0.8, 6.0 * k), (1.8, 14.0 * k), (2.6, 21.0 * k), (dur, 27.0 * k)])
    hgt = _smooth([(0.0, depth), (0.8, -10.0 * k), (1.8, 16.0 * k), (2.6, 12.0 * k), (dur, -6.0 * k)])

    def leap_fn(t):
        if t < 0:
            return np.array([0.0, depth, -travel_speed * t])
        return np.array([0.0, hgt(t), -fwd(t)])
    path = Path(leap_fn, -body / travel_speed - 2, dur)
    vr = 27.0 * k / dur
    frames, root = [], []
    impact = None
    prev_y = None
    for f in range(int(round(dur * fps)) + 1):
        t = f / fps
        r = np.array([0.0, 0.0, -vr * t])
        frames.append(pose(path, t, r))
        root.append([0.0, 0.0, -vr * t, 0.0])
        y = hgt(t)
        if impact is None and prev_y is not None and t > 1.9 and prev_y > 0 >= y:
            impact = t
        prev_y = y
    clips["WormLeap"] = (frames, root, {"impact": impact or 3.1, "breach": 1.3})

    # Blink: dive deep (teleport underground at 1.8 s), erupt below the target, fall forward
    dur = 4.2
    def blink_fn(t):
        if t < 0:
            return np.array([0.0, depth, -travel_speed * t])
        if t < 1.8:
            u = t / 1.8
            return np.array([0.0, depth + (-40.0 * k - depth) * (0.5 - 0.5 * math.cos(math.pi * u)), -8.0 * k * u])
        u = (t - 1.8) / (dur - 1.8)
        h = _smooth([(0.0, -40.0 * k), (0.45, 14.0 * k), (0.7, 12.0 * k), (1.0, -4.0 * k)])(u)
        z = _smooth([(0.0, 10.0 * k), (0.45, 0.0), (1.0, -16.0 * k)])(u)
        return np.array([0.0, h, z])
    path = Path(blink_fn, -body / travel_speed - 2, dur)
    frames = [pose(path, f / fps, np.zeros(3)) for f in range(int(round(dur * fps)) + 1)]
    clips["WormBlink"] = (frames, None, {"teleport": 1.8, "breach": 2.6, "impact": 3.9})

    # Spawn: erupt from below and settle into the travel depth
    dur = 3.0
    def spawn_fn(t):
        if t < 0:
            return np.array([0.0, -40.0 * k - 20 * k * t, 10.0 * k])
        h = _smooth([(0.0, -40.0 * k), (1.3, 14.0 * k), (2.0, 10.0 * k), (dur, depth)])(t)
        z = _smooth([(0.0, 10.0 * k), (1.3, 0.0), (dur, -14.0 * k)])(t)
        return np.array([0.0, h, z])
    path = Path(spawn_fn, -3, dur)
    clips["WormSpawn"] = ([pose(path, f / fps, np.zeros(3)) for f in range(int(round(dur * fps)) + 1)], None, {})

    # Death: travel pose sinks onto the ground surface
    base = clips["WormTravel"][0][0]
    frames = []
    dur = 2.5
    for f in range(int(round(dur * fps)) + 1):
        u = 0.5 - 0.5 * math.cos(math.pi * min(1.0, f / fps / 2.0))
        world = {}
        for b, m in base.items():
            m2 = m.copy()
            y = m[1, 3]
            m2[1, 3] = y + (max(0.6, min(y, 0.6)) - y) * u if y > 0.6 else y
            world[b] = m2
        frames.append(world)
    clips["WormDeath"] = (frames, None, {})
    return clips
