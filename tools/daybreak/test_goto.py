"""Agent test helper: teleport to a world position (tile*256 + local, as test_night). test_goto.py <x> <z>
Chests: maps m60_XX_YY_02 hold them relative to (4*XX+2)*256-128, (4*YY+2)*256-128."""
import sys, time
import test_night as t
x, z = map(float, sys.argv[1:3])
for k in range(3):
    (px, pz), votes = t.here(); d = ((x-px)**2+(z-pz)**2)**.5; print("at", round(px, 1), round(pz, 1), votes, "distance", round(d, 1))
    if d < 2.5: break
    n = max(1, int(d//190)+1)
    for i in range(n): t.cmd(f"tprel {(x-px)/n:.1f} {100 if d > 60 else 3} {(z-pz)/n:.1f}", 3)
    time.sleep(4)
