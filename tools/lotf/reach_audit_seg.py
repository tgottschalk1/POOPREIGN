import numpy as np
def seg(p1, q1, p2, q2):   # distance between two segments
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2; a, e, f = d1 @ d1, d2 @ d2, d2 @ r
    if a < 1e-9: s, t = 0, np.clip(f / e, 0, 1)
    else:
        c, b = d1 @ r, d1 @ d2; den = a * e - b * b; s = np.clip((b * f - c * e) / den, 0, 1) if den > 1e-9 else 0; t = (b * s + f) / e
        if t < 0: t, s = 0, np.clip(-c / a, 0, 1)
        elif t > 1: t, s = 1, np.clip((b - c) / a, 0, 1)
    return np.linalg.norm(p1 + d1 * s - p2 - d2 * t)
