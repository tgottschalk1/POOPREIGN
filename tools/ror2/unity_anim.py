"""Decode Unity Mecanim AnimationClips (generic rigs) into sampled per-bone local transforms and float curves.

    clip = UnityClip(clip_typetree, tos)      # tos: {path hash: transform path} from the Avatar (+ controller TOS)
    clip.duration, clip.sample(t) -> {path: (pos, quat, scale)}, clip.floats(t) -> {name: value}

Curve sources follow Unity's runtime layout: the curve index runs over streamed (cubic polynomial keys), dense
(sampled) then constant curves; m_ClipBindingConstant.genericBindings consume 3 (position/scale/euler), 4 (rotation)
or 1 (float) curves each, in that order. Streamed keys hold (a, b, c, d): v(t) = ((a*dt + b)*dt + c)*dt + d from the
key time until the next key of the same curve.
"""
import bisect
import math
import struct

import numpy as np

ATTR_CURVES = {1: 3, 2: 4, 3: 3, 4: 3}  # position, quaternion, scale, euler (Transform, typeID 4)


def _streamed(words):
    raw = struct.pack(f"<{len(words)}I", *words)
    keys = {}  # curve -> ([times], [coeffs])
    o = 0
    while o < len(raw):
        time, count = struct.unpack_from("<fi", raw, o)
        o += 8
        for _ in range(count):
            index, a, b, c, d = struct.unpack_from("<i4f", raw, o)
            o += 20
            ts, cs = keys.setdefault(index, ([], []))
            ts.append(time)
            cs.append((a, b, c, d))
    return keys


class UnityClip:
    def __init__(self, t, tos):
        self.name = t["m_Name"]
        mc = t["m_MuscleClip"]
        self.start, self.stop = mc["m_StartTime"], mc["m_StopTime"]
        self.duration = max(0.0, self.stop - self.start)
        self.sample_rate = t["m_SampleRate"]
        self.loop = bool(mc.get("m_LoopTime", 0))
        data = mc["m_Clip"]["data"]
        sc, dc, cc = data["m_StreamedClip"], data["m_DenseClip"], data["m_ConstantClip"]
        self.n_streamed = sc["curveCount"]
        self.n_dense = dc["m_CurveCount"]
        self.keys = _streamed(sc["data"]) if sc["data"] else {}
        self.dense = np.array(dc["m_SampleArray"], dtype=np.float64).reshape(-1, self.n_dense) if self.n_dense and dc["m_FrameCount"] else None
        self.dense_rate, self.dense_begin = dc["m_SampleRate"], dc["m_BeginTime"]
        self.constant = list(cc["data"])
        self.events = [{"time": e["time"], "function": e["functionName"], "string": e["data"], "float": e["floatParameter"],
                        "int": e["intParameter"]} for e in t.get("m_Events", [])]
        # bindings -> curve ranges
        self.transforms, self.float_curves, self.root_motion, self.euler_order = {}, {}, {}, {}
        index = 0
        for b in t["m_ClipBindingConstant"]["genericBindings"]:
            if b["typeID"] == 4 and b["attribute"] in ATTR_CURVES:
                n = ATTR_CURVES[b["attribute"]]
                path = tos.get(b["path"], f"#{b['path']}")
                self.transforms.setdefault(path, {})[b["attribute"]] = list(range(index, index + n))
                if b["attribute"] == 4:  # Euler curves keep their source rotation order (customType: Unity RotationOrder)
                    self.euler_order[path] = b.get("customType", 4)
            else:
                n = 1
                if b["typeID"] == 95 and b["customType"] == 8:  # Animator motion curves: 7..9 RootT, 10..13 RootQ
                    self.root_motion[b["attribute"]] = index
                elif b["typeID"] == 95:
                    self.float_curves[tos.get(b["attribute"], f"#{b['attribute']}")] = index
            index += n
        self.curve_count = index

    def value(self, curve, t):
        if curve < self.n_streamed:
            entry = self.keys.get(curve)
            if not entry:
                return 0.0
            ts, cs = entry
            k = max(0, bisect.bisect_right(ts, t) - 1)
            a, b, c, d = cs[k]
            dt = t - ts[k]
            if not math.isfinite(dt) or abs(dt) > 1e6:
                return d
            return ((a * dt + b) * dt + c) * dt + d
        curve -= self.n_streamed
        if curve < self.n_dense:
            frames = self.dense.shape[0]
            x = (t - self.dense_begin) * self.dense_rate
            i = int(math.floor(x))
            if i < 0:
                return float(self.dense[0, curve])
            if i >= frames - 1:
                return float(self.dense[-1, curve])
            f = x - i
            return float(self.dense[i, curve] * (1 - f) + self.dense[i + 1, curve] * f)
        curve -= self.n_dense
        return float(self.constant[curve]) if curve < len(self.constant) else 0.0

    def sample(self, t):
        t = self.start + min(max(t, 0.0), self.duration)
        out = {}
        for path, attrs in self.transforms.items():
            p = q = s = None
            if 1 in attrs:
                p = tuple(self.value(c, t) for c in attrs[1])
            if 2 in attrs:
                q = np.array([self.value(c, t) for c in attrs[2]])
                n = np.linalg.norm(q)
                q = tuple(q / n) if n > 1e-8 else (0.0, 0.0, 0.0, 1.0)
            elif 4 in attrs:
                q = euler_to_quat(*[self.value(c, t) for c in attrs[4]], order=self.euler_order.get(path, 4))
            if 3 in attrs:
                s = tuple(self.value(c, t) for c in attrs[3])
            out[path] = (p, q, s)
        return out

    def floats(self, t):
        t = self.start + min(max(t, 0.0), self.duration)
        return {name: self.value(c, t) for name, c in self.float_curves.items()}

    def motion(self, t):
        """Generic root motion (RootT x,y,z / RootQ x,y,z,w) at t, or None."""
        if not self.root_motion:
            return None
        t = self.start + min(max(t, 0.0), self.duration)
        get = lambda k, d: self.value(self.root_motion[k], t) if k in self.root_motion else d
        return (get(7, 0.0), get(8, 0.0), get(9, 0.0)), (get(10, 0.0), get(11, 0.0), get(12, 0.0), get(13, 1.0))


ROTATION_ORDERS = {0: "xyz", 1: "xzy", 2: "yzx", 3: "yxz", 4: "zxy", 5: "zyx"}  # UnityEngine.RotationOrder: axes in application order


def euler_to_quat(x, y, z, order=4):
    """Euler degrees -> quaternion (x, y, z, w). order = Unity RotationOrder: 4 (ZXY, Quaternion.Euler) is the default;
    Blender-authored RoR2 clips (Golem, Parent, Titan, ...) store XYZ (0). Getting it wrong flips whole limbs."""
    if order != 4:
        q = (0.0, 0.0, 0.0, 1.0)
        for axis in ROTATION_ORDERS.get(order, "zxy"):
            h = math.radians({"x": x, "y": y, "z": z}[axis]) * 0.5
            r = [0.0, 0.0, 0.0, math.cos(h)]
            r["xyz".index(axis)] = math.sin(h)
            x1, y1, z1, w1 = r
            x2, y2, z2, w2 = q
            q = (w1 * x2 + x1 * w2 + y1 * z2 - z1 * y2, w1 * y2 - x1 * z2 + y1 * w2 + z1 * x2,
                 w1 * z2 + x1 * y2 - y1 * x2 + z1 * w2, w1 * w2 - x1 * x2 - y1 * y2 - z1 * z2)
        return q
    x, y, z = (math.radians(v) * 0.5 for v in (x, y, z))
    cx, sx, cy, sy, cz, sz = math.cos(x), math.sin(x), math.cos(y), math.sin(y), math.cos(z), math.sin(z)
    return (sx * cy * cz + cx * sy * sz, cx * sy * cz - sx * cy * sz, cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz)
