"""Nightwatch shapes: original designs of a lamplighters' guild (blackened iron, worn brass, amber glass, moths).

Author frame: x right, y up, z forward; weapons have the right hand's grip at the origin. Each function returns
(Mesh, points): points are named places in the author frame, turned into dummy points by convert.py."""
import math

import numpy as np

from meshkit import Mesh, TAU, box, lathe, plate, rot, sheet, torus, tube


def bez(*c, n=16):
    c = np.array(c, float)
    t = np.linspace(0, 1, n)[:, None]
    if len(c) == 3:
        return (1 - t) ** 2 * c[0] + 2 * (1 - t) * t * c[1] + t ** 2 * c[2]
    return (1 - t) ** 3 * c[0] + 3 * (1 - t) ** 2 * t * c[1] + 3 * (1 - t) * t ** 2 * c[2] + t ** 3 * c[3]


def yz(p, x=0.0):
    """2D (z, y) path -> 3D"""
    p = np.array(p, float)
    return np.c_[np.full(len(p), x), p[:, 1], p[:, 0]]


def ring(r, w, z, h=0.006, mat="brass", seg=32):
    """raised hoop with rounded shoulders"""
    b = h * 0.4
    return [(z - w / 2, r), (z - w / 2, r + h - b), (z - w / 2 + b, r + h), (z + w / 2 - b, r + h), (z + w / 2, r + h - b), (z + w / 2, r)]


def hoop(r, w, z, h=0.006, mat="brass", seg=32, **kw):
    return lathe(ring(r, w, z, h), seg, mat, **kw)


def screw(r=0.007, h=0.004):
    return lathe([(0, 0), (0, r), (h * 0.6, r), (h, r * 0.7), (h * 0.7, r * 0.2), (h * 0.7, 0)], 12, "brass")


def screws(out, places, x, r=0.007):
    for z, y in places:
        out.add(screw(r), rot("y", 90), (x, y, z))
        out.add(screw(r), rot("y", -90), (-x, y, z))


def moth(span, thick=0.004, mat="brass"):
    """relief moth, wings in the x-y plane, facing +z"""
    out = Mesh()
    s = span / 2
    for side in (-1, 1):
        fore = np.concatenate([bez((0.02, 0.12), (0.3, 0.72), (0.8, 0.8), (1, 0.55), n=10), bez((1, 0.55), (0.9, 0.2), (0.5, 0.02), (0.02, -0.04), n=9)[1:]])
        hind = np.concatenate([bez((0.03, -0.02), (0.5, 0.02), (0.75, -0.25), (0.6, -0.5), n=9), bez((0.6, -0.5), (0.4, -0.65), (0.15, -0.4), (0.03, -0.2), n=8)[1:]])
        for w, z in ((hind, 0), (fore, thick * 0.6)):
            m = plate(w * s, thick, mat, thick * 0.35)      # outline in (z, y) -> turn into x-y
            out.add(m, rot("y", 90) if side > 0 else rot("y", -90), (0, 0, z))
    out.add(lathe([(-0.42 * s, 0), (-0.36 * s, 0.05 * s), (-0.1 * s, 0.085 * s), (0.08 * s, 0.075 * s), (0.16 * s, 0.09 * s), (0.25 * s, 0.05 * s), (0.28 * s, 0)], 10, mat),
            rot("x", -90), (0, 0, thick))
    return out


def grip(length=0.115, tilt=16, mat="wood", r=0.0175):
    """turned handle with brass ferrule and pommel; its middle is at the origin"""
    h = length / 2
    out = lathe([(-h, 0), (-h, r * 0.9), (-h + 0.012, r * 1.12), (-h * 0.35, r * 1.0), (h * 0.1, r * 1.1), (h * 0.65, r * 0.92), (h, r * 1.05), (h, 0)], 20, mat, squash=(0.84, 1.2))
    out.add(lathe([(-h - 0.02, 0), (-h - 0.019, r * 0.5), (-h - 0.013, r * 0.95), (-h - 0.006, r * 1.2), (-h + 0.004, r * 1.2), (-h + 0.008, r * 1.05), (-h + 0.008, 0)], 20, "brass", squash=(0.86, 1.2)))
    for k in (-0.25, 0.02, 0.3):
        out.add(hoop(r * 0.99, 0.004, h * k, 0.0022, "edge", 20, squash=(0.86, 1.2)))
    g = Mesh()
    return g.add(out, rot("x", -90 - tilt))


def trigger(z=0.045, y=0.045, r=0.03):
    out = Mesh()
    a = np.radians(np.linspace(150, 395, 18))
    out.add(tube(yz(np.c_[z + 0.008 + np.cos(a) * r * 1.2, y - 0.004 + np.sin(a) * r]), 0.0036, 8, "brass", squash=(0.8, 1.7)))
    out.add(tube(yz(bez((z - 0.002, y + 0.012), (z + 0.012, y), (z + 0.002, y - 0.02), n=8)), np.linspace(0.0042, 0.0024, 8), 8, "edge"))
    return out


def scroll_stock(z0, y0, length, drop, mat="wood", w=0.034):
    """a bent-wood stock whose lower strut curls like a lamp bracket"""
    out = Mesh()
    top = bez((z0, y0 + 0.018), (z0 - length * 0.4, y0 + 0.022), (z0 - length * 0.6, y0 + 0.004), (z0 - length, y0 + 0.004), n=14)
    low = bez((z0 - length, y0 - drop), (z0 - length * 0.8, y0 - drop * 0.55), (z0 - length * 0.5, y0 - 0.034), (z0, y0 - 0.03), n=14)
    out.add(plate(np.concatenate([top, low]), w, mat, 0.009, mat))
    butt = np.concatenate([bez((z0 - length + 0.004, y0 + 0.014), (z0 - length - 0.024, y0 - drop * 0.4), (z0 - length + 0.004, y0 - drop - 0.012), n=10),
                           bez((z0 - length - 0.012, y0 - drop - 0.012), (z0 - length - 0.042, y0 - drop * 0.4), (z0 - length - 0.012, y0 + 0.014), n=10)])
    out.add(plate(butt, w + 0.008, "brass", 0.004))
    t = np.linspace(0, 3.3 * math.pi, 34)
    r = 0.032 * (1 - t / t[-1] * 0.8)
    c = np.array([z0 - length * 0.42, y0 - 0.03 - drop * 0.5])
    curl = np.c_[c[0] + r * np.cos(t + 1.2), c[1] + r * np.sin(t + 1.2)]
    out.add(tube(yz(np.concatenate([bez((z0 - 0.012, y0 - 0.028), (z0 - 0.02, y0 - 0.07), curl[0], n=8)[:-1], curl])), 0.0052, 8, "iron"))
    return out


def lamp_cell(length, r, glass="amber", seg=14):
    """glass cylinder held between two brass caps"""
    h = length / 2
    out = lathe([(-h + 0.008, r * 0.86), (-h * 0.4, r * 0.97), (0, r), (h * 0.4, r * 0.97), (h - 0.008, r * 0.86)], seg, glass)
    for s in (-1, 1):
        cap = lathe([(0, 0), (0, r * 0.92), (0.003, r * 1.05), (0.011, r * 1.05), (0.015, r * 0.7), (0.019, r * 0.35), (0.021, 0)], seg, "brass")
        out.add(cap, None if s > 0 else rot("y", 180), (0, 0, s * (h - 0.012)))
    return out


def gothic_window(w, h, t=0.004, mat="brass"):
    """pointed-arch frame in the x-y plane"""
    a = np.concatenate([[(-w / 2, 0)], bez((-w / 2, h * 0.5), (-w / 2, h * 0.8), (0, h), n=7), bez((0, h), (w / 2, h * 0.8), (w / 2, h * 0.5), n=7)[1:], [(w / 2, 0)]])
    return tube(np.c_[a, np.zeros(len(a))], t / 2, 6, mat, closed=True)


def cinderhail():
    out = Mesh()
    ax = 0.105            # barrel height above the grip
    out.add(grip())
    out.add(trigger(0.052, 0.052))
    body = np.concatenate([[(-0.085, 0.052), (-0.03, 0.046), (0.03, 0.058), (0.085, 0.058)], bez((0.085, 0.13), (0.06, 0.155), (0.02, 0.158), n=6),
                           bez((-0.03, 0.156), (-0.075, 0.15), (-0.085, 0.12), n=6)])
    out.add(plate(body, 0.046, "iron", 0.007))
    panel = np.concatenate([[(-0.066, 0.068), (0.066, 0.068)], bez((0.07, 0.12), (0.055, 0.143), (0.0, 0.148), n=6), bez((0.0, 0.148), (-0.055, 0.143), (-0.07, 0.12), n=6)[1:]])
    out.add(plate(panel, 0.053, "brass", 0.0025, "edge", face="engrave"))
    screws(out, ((-0.074, 0.062), (0.077, 0.066)), 0.023, 0.0055)
    # the drum: eight lamp cells turning about their own axle, between two spoked wheels
    dz, dy, R = 0.185, 0.078, 0.052
    drum = Mesh()
    drum.add(lathe([(-0.088, 0), (-0.088, 0.010), (0.088, 0.010), (0.088, 0)], 12, "edge"))
    for k in range(8):
        a = k / 8 * TAU
        drum.add(lamp_cell(0.142, 0.0162), None, (math.cos(a) * R, math.sin(a) * R, 0))
        drum.add(tube([(math.cos(a + TAU / 16) * 0.066, math.sin(a + TAU / 16) * 0.066, z) for z in (-0.076, 0, 0.076)], 0.0032, 6, "iron"))
    for s in (-1, 1):
        wheel = lathe([(-0.005, 0), (-0.005, 0.066), (-0.002, 0.071), (0.002, 0.071), (0.005, 0.066), (0.005, 0)], 32, "iron", mats={1: "edge", 3: "edge", 2: "brass"},
                      shape=lambda a: 1 + 0.03 * math.cos(8 * a))
        drum.add(wheel, None, (0, 0, s * 0.077))
        drum.add(lathe([(0, 0.024), (0.006, 0.022), (0.012, 0.012), (0.016, 0)], 20, "brass"), None if s > 0 else rot("y", 180), (0, 0, s * 0.082))
    out.add(drum, None, (0, dy, dz))
    # bridge over the drum with a little gabled roof, like a street lamp's hood
    roof = np.array([(-0.031, 0.0), (-0.031, 0.006), (-0.010, 0.026), (0, 0.032), (0.010, 0.026), (0.031, 0.006), (0.031, 0.0), (0, 0.014)])
    out.add(plate(roof, 0.205, "iron", 0.003), rot("y", -90), (0, dy + 0.066, dz))
    for z in (0.10, 0.27):
        out.add(tube([(0, dy + 0.093, z), (0, dy + 0.103, z)], 0.004, 8, "brass"))
        out.add(lathe([(0, 0), (0.004, 0.006), (0.010, 0.004), (0.018, 0.0008), (0.02, 0)], 10, "brass"), rot("x", -90), (0, dy + 0.1, z))
    for y, x in ((dy - 0.071, 0.0),):
        out.add(box((0.026, 0.012, 0.215), "iron", 0.004), None, (x, y - 0.004, dz))
    front = np.concatenate([[(0.268, 0.0), (0.300, 0.012)], bez((0.312, 0.06), (0.312, 0.13), (0.296, 0.148), n=6), [(0.268, 0.158)]])
    out.add(plate(front, 0.05, "iron", 0.007))
    for s in (-1, 1):
        out.add(tube([(s * 0.024, 0.128, 0.05), (s * 0.036, 0.151, 0.088), (s * 0.036, 0.152, 0.18), (s * 0.036, 0.151, 0.268), (s * 0.024, 0.136, 0.296)], 0.0062, 10, "iron", squash=(1.3, 0.8)))
        out.add(tube([(s * 0.012, 0.062, 0.07), (s * 0.012, 0.012, 0.094), (s * 0.010, 0.003, 0.13)], 0.0062, 8, "iron"))
    out.add(lathe([(0.07, 0), (0.07, 0.022), (0.092, 0.017), (0.106, 0.012), (0.106, 0)], 20, "iron"), None, (0, dy, 0))
    # barrel in a fluted chimney sleeve, three hoops, open crown of pointed leaves
    sleeve = [(0.30, 0.0), (0.30, 0.030), (0.306, 0.034), (0.33, 0.034), (0.34, 0.026), (0.56, 0.0215), (0.575, 0.0215), (0.575, 0.013), (0.45, 0.013), (0.45, 0)]
    out.add(lathe(sleeve, 48, "iron", shape=lambda a: 1 + 0.05 * math.cos(12 * a)), None, (0, ax, 0))
    out.add(lathe([(0.45, 0), (0.45, 0.0115), (0.632, 0.0115), (0.636, 0.0095), (0.636, 0.0065), (0.56, 0.0065), (0.56, 0)], 20, "edge"), None, (0, ax, 0))
    out.add(hoop(0.0335, 0.026, 0.318, 0.006, "engrave:rays", 32, around=1), None, (0, ax, 0))
    out.add(hoop(0.0245, 0.012, 0.42, 0.005), None, (0, ax, 0))
    out.add(hoop(0.022, 0.014, 0.52, 0.005), None, (0, ax, 0))
    for k in range(6):
        leaf = np.concatenate([[(0.566, -0.008)], bez((0.60, -0.011), (0.63, -0.008), (0.655, 0.0), n=5), bez((0.655, 0.0), (0.63, 0.008), (0.60, 0.011), n=5)[1:], [(0.566, 0.008)]])
        m = Mesh().add(plate(leaf, 0.0045, "brass", 0.0014), rot("y", 0) @ rot("z", 0), (0.0205, 0, 0))
        out.add(m, rot("z", k * 60), (0, ax, 0))
    # fore handle: the ring a lamp is carried by
    out.add(tube([(0, 0.075, 0.36), (0, 0.045, 0.362)], [0.008, 0.007], 10, "iron"))
    out.add(hoop(0.022, 0.012, 0.36, 0.006, "iron"), None, (0, ax, 0))
    out.add(tube([(0, ax - 0.026, 0.36), (0, 0.044, 0.36)], 0.0085, 10, "iron"))
    out.add(torus(0.027, 0.0075, 28, 10, "leather"), rot("y", 90), (0, 0.018, 0.36))
    # sights
    out.add(gothic_window(0.020, 0.030, 0.004), None, (0, 0.157, -0.02))
    out.add(tube([(0, ax + 0.024, 0.52), (0, ax + 0.052, 0.52)], [0.003, 0.0016], 8, "brass"))
    out.add(scroll_stock(-0.08, 0.10, 0.225, 0.088))
    out.add(moth(0.05, 0.003), rot("y", 90), (0.0285, 0.083, 0.285))
    out.add(moth(0.05, 0.003), rot("y", -90), (-0.0285, 0.083, 0.285))
    return out, {"muzzle": (0, ax, 0.655), "feed": (0, dy, dz), "sight": (0, 0.175, -0.02), "support": (0, 0.018, 0.36), "butt": (0, 0.06, -0.33)}


def petal(z0, z1, r0, r1, width, curl=0.35, n=15, m=9):
    """one flower petal around the bore axis: opens from r0 to r1, tip curls outward"""
    g = np.empty((n, m, 3))
    for i, t in enumerate(np.linspace(0, 1, n)):
        r = r0 + (r1 - r0) * (t ** 1.7) + curl * (r1 - r0) * max(0, t - 0.7) ** 2 * 6
        z = z0 + (z1 - z0) * (t - 0.42 * max(0, t - 0.62) ** 2 * 2.4)
        half = width * (0.62 + 0.75 * t) * math.sqrt(max(0.0, 1 - max(0, (t - 0.55) / 0.46) ** 2.2)) + 0.002
        for j, s in enumerate(np.linspace(-1, 1, m)):
            a = s * half
            cup = r - 0.35 * r1 * (s * half) ** 2 + 0.05 * r1 * (1 - abs(s)) * -t
            g[i, j] = (math.cos(a) * cup, math.sin(a) * cup, z + 0.006 * t * abs(s))
    return g


def gravebloom():
    out = Mesh()
    ax = 0.095
    out.add(grip(0.118, 20))
    out.add(trigger(0.055, 0.046, 0.031))
    # seed-pod body: a ribbed bulb, squeezed at both ends
    pod = [(-0.115, 0), (-0.115, 0.026), (-0.10, 0.034), (-0.05, 0.046), (0.01, 0.053), (0.07, 0.052), (0.12, 0.043), (0.15, 0.034), (0.15, 0)]
    out.add(lathe(pod, 48, "iron", squash=(0.78, 1.08), shape=lambda a: 1 + 0.045 * abs(math.cos(4 * a))), None, (0, ax, 0))
    for z, r in ((-0.10, 0.034), (0.137, 0.039)):
        out.add(hoop(r + 0.001, 0.02, z, 0.006, "engrave:feather", 40, around=1, squash=(0.8, 1.1)), None, (0, ax, 0))
    panel = np.concatenate([bez((-0.062, 0.0), (-0.04, 0.036), (0.03, 0.042), (0.09, 0.0), n=12), bez((0.09, 0.0), (0.03, -0.042), (-0.04, -0.036), (-0.062, 0.0), n=12)[1:-1]]) + [0, ax]
    out.add(plate(panel, 0.088, "brass", 0.004, "edge", face="engrave"))
    # stem barrel with two vines wound around it
    out.add(lathe([(0.14, 0), (0.14, 0.036), (0.16, 0.031), (0.30, 0.0265), (0.40, 0.0265), (0.43, 0.031), (0.445, 0.033), (0.445, 0.023), (0.30, 0.020), (0.30, 0)], 32, "iron"), None, (0, ax, 0))
    for ph in (0, math.pi):
        t = np.linspace(0, 1, 60)
        a = ph + t * 2.6 * TAU
        r = np.interp(0.155 + t * 0.27, (0.14, 0.16, 0.30, 0.40, 0.43), (0.036, 0.031, 0.0265, 0.0265, 0.031)) + 0.0024
        out.add(tube(np.c_[np.cos(a) * r, np.sin(a) * r + ax, 0.155 + t * 0.27], 0.0036 - 0.001 * t, 7, "brass"))
        for k in (14, 30, 46):  # buds
            d = np.array([math.cos(a[k]), math.sin(a[k])])
            p = d * (r[k] + 0.004)
            out.add(lathe([(-0.007, 0), (-0.003, 0.006), (0.003, 0.0065), (0.010, 0.0025), (0.013, 0)], 10, "amber"), None, (p[0], p[1] + ax, 0.155 + t[k] * 0.27))
    # the flower: six outer petals, six inner ones turned half a step, stamens around the bore
    for k in range(6):
        out.add(sheet(petal(0.425, 0.585, 0.030, 0.092, 0.50), 0.0038, "brass", "edge", inner="iron"), rot("z", k * 60 + 30), (0, ax, 0))
        out.add(sheet(petal(0.430, 0.555, 0.0265, 0.058, 0.44, 0.2), 0.003, "brass", "edge"), rot("z", k * 60), (0, ax, 0))
    out.add(hoop(0.030, 0.022, 0.432, 0.007, "engrave:rays", 32, around=1), None, (0, ax, 0))
    for k in range(9):
        a = k / 9 * TAU
        q = np.array([math.cos(a), math.sin(a)])
        out.add(tube([(*(q * 0.0175), 0.435), (*(q * 0.0185), 0.475), (*(q * 0.024), 0.505)] + np.array([0, ax, 0]), [0.0022, 0.0018, 0.0014], 6, "brass"))
        out.add(lathe([(-0.005, 0), (-0.002, 0.0042), (0.002, 0.0042), (0.006, 0)], 8, "amber"), None, (q[0] * 0.024, q[1] * 0.024 + ax, 0.508))
    # sliding fore-end: a leather-bound sleeve under the stem
    out.add(lathe([(-0.055, 0), (-0.055, 0.020), (-0.048, 0.025), (0.048, 0.025), (0.055, 0.020), (0.055, 0)], 20, "leather", squash=(1.05, 0.9)), None, (0, ax - 0.043, 0.265))
    for z in (0.212, 0.318):
        out.add(hoop(0.0225, 0.012, z, 0.005, "brass", 20, squash=(1.05, 0.95)), None, (0, ax - 0.043, 0))
    out.add(tube([(0, ax - 0.043, 0.13), (0, ax - 0.043, 0.40)], 0.009, 12, "edge"))
    out.add(lathe([(0, 0), (0, 0.013), (0.008, 0.013), (0.016, 0.005), (0.02, 0)], 14, "brass"), None, (0, ax - 0.043, 0.398))
    # six shells in a leather cradle along the stock side
    for k in range(6):
        z = -0.142 - k * 0.0245
        out.add(lathe([(-0.026, 0), (-0.026, 0.0112), (-0.018, 0.0112), (-0.018, 0.0098), (0.018, 0.0098), (0.024, 0.006), (0.026, 0)], 12, "brass", mats={3: "amber", 4: "iron", 5: "iron"}),
                rot("x", -90), (0.031, ax - 0.022 - k * 0.0035, z))
    out.add(box((0.007, 0.022, 0.158), "leather", 0.002, "leather"), rot("x", -8), (0.0385, ax - 0.034, -0.203))
    # stock: a swept wooden blade like a scythe snath
    stock = np.concatenate([bez((-0.10, ax + 0.026), (-0.2, ax + 0.03), (-0.28, ax - 0.0), (-0.37, ax + 0.006), n=14),
                            bez((-0.385, ax - 0.095), (-0.30, ax - 0.09), (-0.2, ax - 0.052), (-0.10, ax - 0.026), n=14)])
    out.add(plate(stock, 0.040, "wood", 0.011, "wood"))
    butt = np.concatenate([bez((-0.362, ax + 0.014), (-0.385, ax - 0.045), (-0.374, ax - 0.108), n=8), bez((-0.390, ax - 0.108), (-0.402, ax - 0.045), (-0.378, ax + 0.014), n=8)])
    out.add(plate(butt, 0.046, "brass", 0.004))
    # thumb hammer shaped like a feeler, bead sight
    for s in (-1, 1):
        out.add(tube([(s * 0.012, ax + 0.045, -0.055), (s * 0.017, ax + 0.066, -0.066), (s * 0.02, ax + 0.078, -0.085), (s * 0.017, ax + 0.076, -0.098)], [0.0045, 0.0036, 0.003, 0.004], 8, "brass"))
    out.add(lathe([(0, 0.004), (0.016, 0.003), (0.02, 0.0045), (0.024, 0.0045), (0.028, 0)], 10, "brass"), rot("x", -90), (0, ax + 0.026, 0.39))
    return out, {"muzzle": (0, ax, 0.585), "feed": (0, ax - 0.045, 0.06), "sight": (0, ax + 0.052, 0.39), "support": (0, ax - 0.05, 0.265), "butt": (0, ax - 0.045, -0.39)}


def longvigil():
    out = Mesh()
    ax = 0.098
    octo = lambda a: math.cos(math.pi / 8) / math.cos((a % (TAU / 8)) - math.pi / 8)
    out.add(grip(0.112, 22, r=0.0165))
    out.add(trigger(0.052, 0.05, 0.028))
    body = np.concatenate([[(-0.13, 0.062), (-0.03, 0.050), (0.09, 0.058), (0.215, 0.074)], bez((0.225, 0.10), (0.22, 0.126), (0.19, 0.127), n=5), [(-0.05, 0.130)], bez((-0.10, 0.130), (-0.13, 0.12), (-0.14, 0.095), n=6)])
    out.add(plate(body, 0.038, "iron", 0.006))
    out.add(plate([(-0.10, 0.068), (0.08, 0.066), (0.175, 0.082), (0.175, 0.116), (-0.10, 0.120)], 0.0445, "brass", 0.0025, "edge", face="engrave"))
    screws(out, ((-0.118, 0.092), (0.195, 0.10)), 0.019, 0.006)
    # barrel: long octagon that slims twice, moth-feeler braces below
    out.add(lathe([(0.20, 0), (0.20, 0.022), (0.21, 0.024), (0.46, 0.021), (0.47, 0.0175), (0.80, 0.0155), (0.81, 0.0135), (1.055, 0.0125), (1.055, 0.007), (0.95, 0.007), (0.95, 0)], 32, "iron",
                  shape=octo, start=TAU / 16, mats={3: "edge", 5: "edge", 7: "edge"}), None, (0, ax, 0))
    for z, r in ((0.225, 0.0245), (0.465, 0.0205), (0.805, 0.016)):
        out.add(hoop(r, 0.022, z, 0.005, "engrave:rays", 32, around=1), None, (0, ax, 0))
    # lens array: glass discs in brass rings on a rail above the barrel, each larger than the last, linked by rods
    ry = ax + 0.062
    lens = ((0.02, 0.021), (0.17, 0.024), (0.315, 0.028), (0.475, 0.033))
    for z, r in lens:
        out.add(lathe([(-0.0042, 0), (-0.0028, r * 0.6), (0, r * 0.96), (0.0028, r * 0.6), (0.0042, 0)], 28, "amber"), None, (0, ry, z))
        out.add(torus(r, 0.0042, 36, 8, "brass"), None, (0, ry, z))
        out.add(torus(r + 0.005, 0.0022, 36, 6, "edge"), None, (0, ry, z + 0.004))
        for a in range(0, 360, 45):
            out.add(lathe([(0, 0.0028), (0.003, 0.0028), (0.004, 0)], 6, "edge"), None, (math.cos(math.radians(a)) * r, ry + math.sin(math.radians(a)) * r, z + 0.0035))
        foot = ry - r - ax - 0.014
        out.add(tube([(0, ax + 0.014, z), (0, ry - r + 0.001, z)], [0.0075, 0.0045] if foot > 0 else 0.006, 10, "brass"))
        out.add(box((0.024, 0.012, 0.022), "iron", 0.003), None, (0, ax + 0.026, z))
    for (z0, r0), (z1, r1) in zip(lens, lens[1:]):
        for s in (-1, 1):
            out.add(tube([(s * (r0 + 0.003) * 0.94, ry + r0 * 0.34, z0), (s * (r1 + 0.003) * 0.94, ry + r1 * 0.34, z1)], 0.0024, 6, "edge"))
    out.add(box((0.012, 0.008, 0.52), "iron", 0.002), None, (0, ax + 0.030, 0.245))
    out.add(lathe([(-0.05, 0.0), (-0.05, 0.020), (-0.044, 0.024), (-0.036, 0.024), (-0.028, 0.0185), (0, 0.0185), (0, 0.0)], 24, "leather", mats={1: "brass", 2: "brass", 3: "brass", 0: "amber"}), None, (0, ry, 0.012))
    # charge train: three visible clock wheels on the right side
    for z, y, r, n in ((0.0, 0.094, 0.026, 14), (0.043, 0.088, 0.018, 10), (0.075, 0.097, 0.014, 8)):
        gear = lathe([(-0.002, 0), (-0.002, r), (0.002, r), (0.002, 0)], n * 4, "brass", shape=lambda a, n=n: 1.07 if (a * n / TAU) % 1 < 0.5 else 0.93)
        gear.add(lathe([(0, 0.005), (0.005, 0.0042), (0.006, 0)], 10, "edge"), None, (0, 0, 0.002))
        for k in range(5):
            gear.add(tube([(0, 0, 0.0022), (math.cos(k / 5 * TAU) * r * 0.8, math.sin(k / 5 * TAU) * r * 0.8, 0.0022)], 0.0013, 5, "edge"))
        out.add(gear, rot("y", 90), (0.0255, y, z))
    out.add(tube([(0.025, 0.094, 0.0), (0.040, 0.094, 0.0), (0.043, 0.094, -0.004), (0.043, 0.094, -0.034)], 0.0028, 8, "edge"))
    out.add(lathe([(-0.009, 0), (-0.007, 0.006), (0, 0.008), (0.007, 0.006), (0.009, 0)], 12, "wood"), rot("y", 90), (0.050, 0.094, -0.034))
    # muzzle: crescent moon held around the bore, with a small moth
    a = np.radians(np.linspace(-62, 242, 30))
    out.add(tube(np.c_[np.cos(a) * 0.034, np.sin(a) * -0.034 + ax, np.full(30, 1.045)], 0.0058 * np.sin(np.linspace(0.12, math.pi - 0.12, 30)) + 0.0009, 8, "brass", squash=(1, 1.5)))
    for d in (30, 150, 270):
        c, s = math.cos(math.radians(d)), math.sin(math.radians(d))
        out.add(tube([(c * 0.011, s * 0.011 + ax, 1.045), (c * 0.032, s * 0.032 + ax, 1.045)], 0.0026, 6, "brass"))
    out.add(hoop(0.0125, 0.03, 1.04, 0.004, "edge", 24), None, (0, ax, 0))
    # fore-end and folding prop
    fore = np.concatenate([[(0.215, 0.082), (0.215, 0.066)], bez((0.24, 0.050), (0.36, 0.054), (0.44, 0.072), n=9), [(0.45, 0.090)]])
    out.add(plate(fore, 0.046, "wood", 0.010, "wood"))
    out.add(hoop(0.022, 0.02, 0.60, 0.005, "iron", 24), None, (0, ax, 0))
    for s in (-1, 1):
        out.add(tube([(s * 0.012, ax - 0.022, 0.60), (s * 0.013, ax - 0.030, 0.55), (s * 0.014, ax - 0.034, 0.385)], [0.005, 0.0042, 0.0036], 8, "iron"))
        out.add(lathe([(0, 0.0036), (0.004, 0.007), (0.012, 0.006), (0.018, 0)], 10, "brass"), rot("y", 180), (s * 0.014, ax - 0.034, 0.388))
    # stock with cheek rest and a brass lamp-oil flask as counterweight
    stock = np.concatenate([bez((-0.12, ax + 0.028), (-0.2, ax + 0.036), (-0.3, ax + 0.034), (-0.40, ax + 0.022), n=12), bez((-0.415, ax - 0.092), (-0.34, ax - 0.088), (-0.3, ax - 0.04), (-0.23, ax - 0.034), n=9),
                            bez((-0.23, ax - 0.034), (-0.19, ax - 0.036), (-0.12, ax - 0.034), n=5)[1:]])
    out.add(plate(stock, 0.036, "wood", 0.010, "wood"))
    out.add(plate(np.concatenate([bez((-0.396, ax + 0.03), (-0.418, ax - 0.035), (-0.408, ax - 0.102), n=8), bez((-0.426, ax - 0.102), (-0.436, ax - 0.035), (-0.412, ax + 0.03), n=8)]), 0.042, "brass", 0.004))
    out.add(lamp_cell(0.105, 0.0175), rot("x", 14), (0, ax - 0.050, -0.246))
    for z, y in ((-0.275, ax - 0.0565), (-0.218, ax - 0.0425)):
        out.add(torus(0.0182, 0.0032, 24, 7, "iron"), rot("x", 14), (0, y, z))
        out.add(tube([(0, y + 0.014, z), (0, y + 0.034, z)], 0.0055, 8, "iron"))
    out.add(moth(0.056, 0.003), rot("y", 90), (0.0185, ax - 0.012, -0.32))
    out.add(moth(0.056, 0.003), rot("y", -90), (-0.0185, ax - 0.012, -0.32))
    return out, {"muzzle": (0, ax, 1.06), "feed": (0, 0.07, 0.11), "sight": (0, ry, -0.04), "support": (0, 0.055, 0.32), "butt": (0, ax - 0.035, -0.43)}


def canister(r=0.036, h=0.10):
    """fire-pot with a wax-sealed neck; axis +z"""
    out = lathe([(0, 0), (0, r * 0.8), (0.006, r * 0.92), (h * 0.25, r), (h * 0.6, r * 0.96), (h * 0.78, r * 0.6), (h * 0.86, r * 0.5), (h * 0.86, 0)], 20, "kiln")
    out.add(lathe([(h * 0.84, 0), (h * 0.84, r * 0.62), (h * 0.95, r * 0.62), (h, r * 0.4), (h, 0)], 16, "amber"))
    out.add(hoop(r * 0.985, 0.010, h * 0.42, 0.003, "brass", 20))
    return out


def kilnmouth():
    out = Mesh()
    ax = 0.150
    out.add(grip(0.12, 12, "leather", 0.019))
    out.add(trigger(0.056, 0.050, 0.032))
    out.add(plate(np.concatenate([[(-0.05, 0.048), (0.09, 0.052), (0.13, 0.075), (0.13, 0.10), (-0.09, 0.10)], [(-0.09, 0.07)]]), 0.05, "iron", 0.007))
    # beehive kiln: brick dome narrowing to a throat, then a thick arched mouth
    kiln = [(-0.135, 0), (-0.135, 0.062), (-0.12, 0.080), (-0.06, 0.098), (0.02, 0.104), (0.10, 0.096), (0.17, 0.076), (0.22, 0.064), (0.222, 0)]
    out.add(lathe(kiln, 48, "kiln", around=2, vscale=3.2), None, (0, ax, 0))
    for z, r in ((-0.115, 0.083), (0.02, 0.104), (0.165, 0.079)):
        out.add(hoop(r - 0.001, 0.022, z, 0.007, "iron", 48), None, (0, ax, 0))
        for k in range(12):
            a = (k + 0.5) / 12 * TAU
            m = Mesh().add(screw(0.0052, 0.004), rot("y", 90), (r + 0.0055, 0, 0))
            out.add(m, rot("z", math.degrees(a)), (0, ax, z))
    for k in range(6):  # iron staves between the hoops
        a = math.radians(k * 60 + 30)
        path = [(math.cos(a) * r, math.sin(a) * r + ax, z) for z, r in ((-0.115, 0.086), (-0.06, 0.1005), (0.02, 0.1065), (0.10, 0.0985), (0.165, 0.080), (0.23, 0.067))]
        out.add(tube(path, 0.005, 8, "iron"))
    mouth = [(0.215, 0.062), (0.215, 0.074), (0.225, 0.080), (0.30, 0.083), (0.335, 0.094), (0.352, 0.098), (0.362, 0.094), (0.362, 0.074), (0.30, 0.058), (0.226, 0.054), (0.226, 0)]
    out.add(lathe(mouth, 48, "iron", mats={2: "engrave:feather", 4: "brass", 5: "edge", 9: "ember", 10: "ember"}, around=1), None, (0, ax, 0))
    for k in range(4):  # grate bars across the throat
        a = math.radians(k * 45)
        c, s = math.cos(a) * 0.057, math.sin(a) * 0.057
        out.add(tube([(-c, -s + ax, 0.268), (c, s + ax, 0.268)], 0.0032, 6, "edge"))
    for k in range(10):  # teeth of the crown, small pointed arches
        m = Mesh().add(plate(np.concatenate([[(0.345, -0.013)], bez((0.375, -0.011), (0.39, 0.0), (0.375, 0.011), n=7), [(0.345, 0.013)]]), 0.008, "brass", 0.002), None, (0.086, 0, 0))
        out.add(m, rot("z", k * 36), (0, ax, 0))
    # stoking windows with embers behind pointed arches
    for deg in (0, 180):
        for z in (-0.062, 0.093):
            w = Mesh()
            w.add(gothic_window(0.036, 0.052, 0.007), None, (0, -0.026, 0.004))
            w.add(plate(np.concatenate([[(-0.016, -0.024)], bez((-0.016, 0.004), (-0.014, 0.018), (0, 0.024), n=5), bez((0, 0.024), (0.014, 0.018), (0.016, 0.004), n=5)[1:], [(0.016, -0.024)]]), 0.012, "ember", 0.002, "ember"), rot("y", 90))
            for x in (-0.006, 0.006):
                w.add(tube([(x, -0.024, 0.007), (x, 0.018, 0.007)], 0.0016, 5, "iron"))
            tilt = 14 if z < 0 else -10
            m = Mesh().add(w, rot("y", 90 + (tilt if deg == 0 else tilt)), (0.097 if z > 0 else 0.0985, 0, 0))
            out.add(m, rot("z", 0) if deg == 0 else np.diag([-1.0, 1, 1]), (0, ax, z))
    # chimney, leaning back, with a hood
    ch = lathe([(0, 0), (0, 0.030), (0.012, 0.030), (0.018, 0.021), (0.085, 0.019), (0.088, 0.024), (0.098, 0.024), (0.098, 0.014), (0.06, 0.014), (0.06, 0)], 24, "iron", mats={5: "brass", 6: "brass", 8: "ember"})
    for k in range(4):
        a = k / 4 * TAU
        ch.add(tube([(math.cos(a) * 0.019, math.sin(a) * 0.019, 0.096), (math.cos(a) * 0.019, math.sin(a) * 0.019, 0.118)], 0.0024, 6, "iron"))
    ch.add(lathe([(0.114, 0), (0.114, 0.031), (0.118, 0.032), (0.136, 0.012), (0.146, 0.004), (0.156, 0.0055), (0.162, 0)], 20, "iron", mats={4: "brass", 5: "brass", 1: "edge"}))
    out.add(ch, rot("x", -90 - 18), (0, ax + 0.094, -0.045))
    # fire door at the back with the guild's moth
    out.add(lathe([(0, 0), (0, 0.056), (-0.004, 0.061), (-0.012, 0.061), (-0.018, 0.054), (-0.024, 0.030), (-0.026, 0)][::-1], 36, "iron", mats={2: "edge"}), None, (0, ax, -0.133))
    out.add(moth(0.088, 0.005), rot("y", 180), (0, ax + 0.004, -0.158))
    # shoulder yoke
    for s in (-1, 1):
        p = bez((s * 0.035, 0.080, -0.07), (s * 0.05, 0.05, -0.17), (s * 0.036, 0.055, -0.25), (s * 0.026, 0.09, -0.30), n=14)
        out.add(tube(p, 0.0085, 10, "iron"))
    pad = np.concatenate([bez((-0.292, 0.168), (-0.318, 0.10), (-0.292, 0.026), n=9), bez((-0.318, 0.026), (-0.350, 0.10), (-0.318, 0.168), n=9)])
    out.add(plate(pad, 0.078, "leather", 0.010, "leather"))
    out.add(plate(pad * [1, 1.0] + [-0.0, 0], 0.030, "brass", 0.004), None, (0, 0.0, 0.006))
    # fore handle: a hearth-poker loop hung from the throat hoop
    out.add(hoop(0.0655, 0.024, 0.195, 0.012, "iron", 40), None, (0, ax, 0))
    out.add(tube([(0, ax - 0.072, 0.195), (0, ax - 0.092, 0.197)], 0.011, 12, "iron"))
    out.add(Mesh().add(lathe([(-0.055, 0), (-0.055, 0.015), (-0.046, 0.019), (0, 0.0165), (0.046, 0.019), (0.055, 0.015), (0.055, 0)], 18, "leather"), rot("x", 90)), None, (0, ax - 0.140, 0.199))
    out.add(lathe([(0, 0), (0.002, 0.014), (0.009, 0.019), (0.016, 0.012), (0.019, 0)], 16, "brass"), rot("x", 90), (0, ax - 0.192, 0.199))
    # four fire-pots in a rack on the left
    for k in range(4):
        a = math.radians(128 + k * 25)
        d = np.array([math.cos(a), math.sin(a)])
        out.add(canister(0.0215, 0.086), None, (d[0] * 0.126, d[1] * 0.126 + ax, -0.022))
    for z in (-0.006, 0.030):
        a = np.radians(np.linspace(112, 219, 22))
        out.add(tube(np.c_[np.cos(a) * 0.1495, np.sin(a) * 0.1495 + ax, np.full(22, z)], 0.0036, 6, "brass", squash=(0.6, 1.8)))
        for q in (0, -1):
            out.add(tube([(math.cos(a[q]) * 0.103, math.sin(a[q]) * 0.103 + ax, z), (math.cos(a[q]) * 0.1495, math.sin(a[q]) * 0.1495 + ax, z)], 0.004, 6, "brass"))
    out.add(gothic_window(0.032, 0.036, 0.005), None, (0, ax + 0.088, 0.225 - 0.06))
    return out, {"muzzle": (0, ax, 0.385), "feed": (0, ax, -0.16), "sight": (0, ax + 0.115, 0.165), "support": (0, ax - 0.14, 0.199), "butt": (0, 0.10, -0.335)}


def up(m, t=(0, 0, 0)):
    """a +z lathe stood upright"""
    return Mesh().add(m, rot("x", -90), t)


def beacon():
    """thrown call-in: a teal lamp seed with four folded moth wings and a ground spike; origin at the lamp"""
    out = Mesh()
    out.add(up(lathe([(-0.040, 0.012), (-0.030, 0.026), (-0.008, 0.036), (0.012, 0.036), (0.034, 0.026), (0.044, 0.014)], 28, "teal")))
    out.add(up(lathe([(-0.150, 0), (-0.135, 0.004), (-0.080, 0.010), (-0.072, 0.017), (-0.062, 0.017), (-0.052, 0.022), (-0.040, 0.024), (-0.034, 0.020), (-0.034, 0)], 24, "iron", mats={3: "brass", 4: "brass", 5: "brass"})))
    out.add(up(lathe([(0.034, 0), (0.034, 0.024), (0.040, 0.029), (0.047, 0.029), (0.064, 0.012), (0.078, 0.007), (0.084, 0.009), (0.092, 0.005), (0.102, 0)], 24, "brass", mats={3: "engrave:rays"}, around=1)))
    out.add(torus(0.012, 0.0024, 22, 6, "edge"), None, (0, 0.110, 0))
    for k in range(4):
        wing = np.concatenate([bez((0.020, -0.052), (0.050, -0.040), (0.066, 0.004), (0.058, 0.050), n=9), bez((0.058, 0.050), (0.046, 0.034), (0.040, 0.030), (0.030, 0.044), n=6)[1:],
                               bez((0.030, 0.038), (0.042, 0.018), (0.041, -0.018), (0.028, -0.034), n=8)])
        out.add(plate(wing, 0.0042, "brass", 0.0013), rot("y", k * 90 + 45))
        out.add(tube(yz([(0.036, -0.026), (0.052, 0.0), (0.054, 0.036)]), 0.0014, 5, "edge"), rot("y", k * 90 + 45), (0, 0, 0))
    return out, {"light": (0, 0, 0), "tip": (0, -0.150, 0), "top": (0, 0.12, 0)}


def lantern():
    """standing watch lamp, 1.75 m; origin on the ground"""
    out = Mesh()
    for k in range(3):
        leg = bez((0, 0.52, 0.018), (0, 0.44, 0.13), (0, 0.10, 0.14), (0, 0.022, 0.33), n=16)
        out.add(tube(leg, np.linspace(0.013, 0.010, 16), 10, "iron", squash=(1.3, 0.9)), rot("y", k * 120))
        t = np.linspace(0, 2.6 * math.pi, 26)
        r = 0.040 * (1 - t / t[-1] * 0.8)
        out.add(tube(np.c_[np.zeros(26), 0.425 + r * np.sin(t + 0.5), 0.060 + r * np.cos(t + 0.5)], 0.0055, 7, "brass"), rot("y", k * 120))
        out.add(up(lathe([(0, 0), (0, 0.028), (0.008, 0.030), (0.020, 0.018), (0.028, 0.012), (0.03, 0)], 14, "iron", mats={1: "edge"}), (0, 0, 0.33)), rot("y", k * 120))
    out.add(up(lathe([(0.40, 0), (0.41, 0.012), (0.44, 0.026), (0.50, 0.030), (0.53, 0.022), (0.55, 0.018), (1.10, 0.0145), (1.13, 0.022), (1.15, 0.022), (1.17, 0.015), (1.20, 0.030), (1.22, 0.060), (1.22, 0)], 24, "iron",
                     mats={2: "brass", 6: "edge", 7: "brass"})))
    for y in (0.72, 0.94):
        out.add(up(hoop(0.0165, 0.024, 0, 0.008, "brass", 20), (0, y, 0)))
    # lamp head: hexagonal, glass between pointed-arch posts
    hexa = lambda a: math.cos(math.pi / 6) / math.cos((a % (TAU / 6)) - math.pi / 6)
    out.add(up(lathe([(1.205, 0), (1.205, 0.095), (1.212, 0.115), (1.235, 0.115), (1.245, 0.100), (1.245, 0)], 36, "iron", shape=hexa, mats={2: "engrave:rays", 1: "edge", 3: "edge"}, around=1)))
    out.add(up(lathe([(1.245, 0.080), (1.32, 0.088), (1.44, 0.088), (1.50, 0.080)], 36, "amber", shape=hexa)))
    out.add(up(lathe([(1.245, 0.0), (1.26, 0.03), (1.32, 0.040), (1.40, 0.026), (1.46, 0.0)], 14, "ember")))
    for k in range(6):
        out.add(tube([(0, 1.24, 0.098), (0, 1.37, 0.106), (0, 1.505, 0.098)], 0.0062, 8, "iron"), rot("y", 90 - k * 60))
        m = Mesh().add(gothic_window(0.080, 0.235, 0.006), None, (0, 1.25, 0.087))
        out.add(m, rot("y", 90 - k * 60 - 30))
    out.add(up(lathe([(1.495, 0), (1.495, 0.104), (1.500, 0.132), (1.510, 0.134), (1.545, 0.092), (1.60, 0.052), (1.655, 0.030), (1.665, 0.036), (1.675, 0.036), (1.685, 0.018), (1.70, 0.014), (1.715, 0.020), (1.73, 0.012), (1.76, 0)], 36, "iron", shape=None,
                     mats={1: "edge", 2: "edge", 6: "brass", 7: "brass", 8: "brass", 9: "brass", 10: "brass", 11: "brass"})))
    for k in range(6):
        out.add(tube([(0, 1.512, 0.131), (0, 1.549, 0.093), (0, 1.604, 0.053), (0, 1.655, 0.032)], 0.0042, 6, "brass"), rot("y", 90 - k * 60))
        out.add(lathe([(0, 0.005), (0.008, 0.007), (0.016, 0.004), (0.028, 0)], 8, "brass"), rot("y", 90 - k * 60) @ rot("x", -35), (math.sin(math.radians(90 - k * 60)) * 0.128, 1.508, math.cos(math.radians(90 - k * 60)) * 0.128))
    out.add(moth(0.17, 0.006), None, (0, 1.135, 0.026))
    return out, {"light": (0, 1.37, 0), "ground": (0, 0, 0), "top": (0, 1.76, 0)}


def brazier():
    """hearth cache, 0.95 m; origin on the ground"""
    out = Mesh()
    bowl = [(0.50, 0), (0.505, 0.05), (0.54, 0.16), (0.60, 0.245), (0.68, 0.29), (0.70, 0.305), (0.755, 0.305), (0.765, 0.315), (0.785, 0.315), (0.792, 0.305), (0.785, 0.285), (0.70, 0.275), (0.70, 0)]
    out.add(up(lathe(bowl, 48, "iron", mats={5: "engrave:feather", 6: "edge", 7: "brass", 8: "edge", 11: "ember"}, around=2)))
    for k in range(3):
        leg = bez((0, 0.66, 0.285), (0, 0.42, 0.36), (0, 0.30, 0.10), (0, 0.024, 0.32), n=18)
        out.add(tube(leg, np.linspace(0.017, 0.013, 18), 10, "iron", squash=(1.35, 0.9)), rot("y", k * 120))
        t = np.linspace(0, 2.8 * math.pi, 28)
        r = 0.050 * (1 - t / t[-1] * 0.82)
        out.add(tube(np.c_[np.zeros(28), 0.060 + r * np.sin(t - 2.2), 0.350 + r * np.cos(t - 2.2)], 0.008, 8, "iron"), rot("y", k * 120))
        out.add(moth(0.15, 0.007), rot("y", k * 120 + 60), (math.sin(math.radians(k * 120 + 60)) * 0.316, 0.735, math.cos(math.radians(k * 120 + 60)) * 0.316))
        out.add(tube([(0, 0.315, 0.0), (0, 0.312, leg[np.abs(leg[:, 1] - 0.312).argmin(), 2])], 0.008, 8, "brass"), rot("y", k * 120))
    out.add(up(lathe([(0.26, 0), (0.275, 0.012), (0.30, 0.030), (0.33, 0.030), (0.35, 0.016), (0.42, 0.013), (0.47, 0.022), (0.51, 0.055), (0.51, 0)], 20, "brass")))
    rng = np.random.default_rng(9)
    for k in range(34):  # coals
        a, r = rng.random() * TAU, 0.24 * math.sqrt(rng.random())
        s = 0.030 + rng.random() * 0.024
        m = box((s * 1.3, s, s * 1.1), "ember" if k % 3 else "iron", s * 0.28, "ember" if k % 3 else "iron")
        out.add(m, rot("y", rng.random() * 360) @ rot("x", rng.random() * 60) @ rot("z", rng.random() * 60), (math.cos(a) * r, 0.715 + 0.055 * (1 - r / 0.25) + rng.random() * 0.02, math.sin(a) * r))
    for k in range(12):  # rim of small pointed arches
        a = (k + 0.5) * 30
        m = Mesh().add(gothic_window(0.10, 0.10, 0.011, "iron"), None, (0, 0.785, 0.30))
        out.add(m, rot("y", a))
        out.add(up(lathe([(0, 0.006), (0.010, 0.010), (0.020, 0.005), (0.034, 0)], 8, "brass")), None, (math.sin(math.radians(a)) * 0.30, 0.882, math.cos(math.radians(a)) * 0.30))
    return out, {"light": (0, 0.80, 0), "ground": (0, 0, 0), "top": (0, 0.92, 0)}


WEAPONS = {"nw_cinderhail": cinderhail, "nw_gravebloom": gravebloom, "nw_longvigil": longvigil, "nw_kilnmouth": kilnmouth}
PROPS = {"ci_beacon": beacon, "ci_lantern": lantern, "ci_hearth": brazier}
