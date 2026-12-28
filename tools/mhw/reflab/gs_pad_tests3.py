"""Third virtual-pad pass for the MHW Great Sword: the Strong / True Charged Slash branch (B presses 0.3 s: MHW
ignores 1-3 frame taps during a charge), charge levels of both, Y + stick directions after a Charged Slash.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/gs_pad_tests3.py > C:/GameMashups/MHWRefLab/gs_tests3.txt
"""
Y, B, A = 0x8000, 0x2000, 0x1000
UP = 32000
out = []
def press(b=0, s=0.05, rt=0, lx=0, ly=0): out.append(f"{b:04x} 0 {rt} {lx} {ly} {s:.3f}")
def wait(s): out.append(f"wait {s:.3f}")
def spam(b, n=30, rt=0, lx=0, ly=0):
    for _ in range(n): press(b, 0.05, rt, lx, ly); wait(0.05)
def test(name, body, settle=3.0):
    out.append("drawn"); wait(0.6); out.append(f"label {name}"); body(); wait(settle); out.append("end")
TACKLE = lambda: (press(Y, 1.25), press(Y | B, 0.3))
SCHARGE = lambda h: (TACKLE(), press(0, 0.15), spam(Y, 10), press(Y, h))   # tackle -> Y held = strong charge
STRONG = lambda: SCHARGE(1.0)
TACKLE2 = lambda: (SCHARGE(1.0 - 0.6), press(Y | B, 0.3))                 # strong charge -> B = tackle Lv2
TCHARGE = lambda h: (TACKLE2(), press(0, 0.15), spam(Y, 10), press(Y, h))
for h in (0.3, 0.8, 1.3, 1.8, 2.3, 2.8, 4.0):
    test(f"strong_hold_{h}", lambda h=h: SCHARGE(h), 3.5)
for h in (0.3, 0.8, 1.3, 1.8, 2.3, 2.8, 4.0):
    test(f"tcs_hold_{h}", lambda h=h: TCHARGE(h), 7.0)
test("strong_y", lambda: (STRONG(), spam(Y, 30)))
test("strong_b", lambda: (STRONG(), spam(B, 30)))
test("strong_yb", lambda: (STRONG(), spam(Y | B, 30)))
test("strong_ystick", lambda: (STRONG(), spam(Y, 16, ly=UP), press(Y, 1.3, ly=UP)), 7.0)
test("strong_ystick_back", lambda: (STRONG(), spam(Y, 16, ly=-UP), press(Y, 1.3, ly=-UP)), 7.0)
test("tackle2_b", lambda: (TACKLE2(), press(0, 0.15), spam(B, 25)))
test("tackle2_rty", lambda: (TACKLE2(), press(0, 0.15), spam(Y, 25, rt=255)))
test("tackle_rty", lambda: (TACKLE(), press(0, 0.15), spam(Y, 25, rt=255)))
test("cs_ystick_fwd", lambda: (press(Y, 0.95), spam(Y, 16, ly=UP), press(Y, 1.3, ly=UP)), 3.5)
test("cs_ystick_back", lambda: (press(Y, 0.95), spam(Y, 16, ly=-UP), press(Y, 1.3, ly=-UP)), 3.5)
test("cs_ystick_side", lambda: (press(Y, 0.95), spam(Y, 16, lx=UP), press(Y, 1.3, lx=UP)), 3.5)
test("cs_y_hold", lambda: (press(Y, 0.95), wait(0.2), press(Y, 2.0)), 3.5)
test("strongwide_y", lambda: (STRONG(), spam(B, 14), wait(0.4), spam(Y, 20), press(Y, 1.0)), 3.5)
test("strongwide_b", lambda: (STRONG(), spam(B, 14), wait(0.4), spam(B, 30)))
test("side2_y", lambda: (STRONG(), spam(Y, 12), wait(0.4), spam(Y, 20), press(Y, 1.0)), 3.5)
test("side2_b", lambda: (STRONG(), spam(Y, 12), wait(0.4), spam(B, 25)))
test("rising2", lambda: (STRONG(), spam(Y | B, 14), wait(0.6), spam(B, 30)))
test("rising2_y", lambda: (STRONG(), spam(Y | B, 14), wait(0.6), spam(Y, 30), press(Y, 1.0)), 3.5)
test("roll_roll", lambda: (press(A, 0.06), wait(0.6), spam(A, 20)), 2.0)
print("\n".join(out))
