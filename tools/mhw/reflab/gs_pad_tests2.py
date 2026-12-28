"""Second virtual-pad pass for the MHW Great Sword (see gs_pad_tests.py): every test starts drawn ("drawn" step of
MhwRefLab), follow-ups are spammed only once the source action has started, charge thresholds are swept in 0.1 s.

    tools/.venv/Scripts/python.exe tools/mhw/reflab/gs_pad_tests2.py > C:/GameMashups/MHWRefLab/gs_tests2.txt
"""
Y, B, A, X = 0x8000, 0x2000, 0x1000, 0x4000
UP = 32000
out = []


def press(buttons=0, sec=0.05, rt=0, lx=0, ly=0):
    out.append(f"{buttons:04x} 0 {rt} {lx} {ly} {sec:.3f}")


def wait(sec):
    out.append(f"wait {sec:.3f}")


def spam(buttons, count=30, gap=0.05, rt=0, lx=0, ly=0):
    for _ in range(count):
        press(buttons, 0.05, rt, lx, ly)
        wait(gap)


def test(name, body, settle=2.6):
    out.append("drawn")
    wait(0.6)
    out.append(f"label {name}")
    body()
    wait(settle)
    out.append("end")


CS = lambda: press(Y, 0.95)                                  # charged slash (released ~lv1)
TACKLE = lambda: (press(Y, 1.25), press(Y | B, 0.06))        # charge, B during the hold -> tackle
STRONG_CHARGE = lambda h: (TACKLE(), wait(0.25), spam(Y, 6), press(Y, h))  # tackle -> hold Y
STRONG = lambda: STRONG_CHARGE(1.2)                          # strong charged slash released

for s in [x / 10 for x in range(3, 27)]:
    test(f"hold_{s:.1f}", lambda s=s: press(Y, s), 3.0)
test("cs_y", lambda: (CS(), spam(Y, 25)))
test("cs_b", lambda: (CS(), spam(B, 25)))
test("cs_yb", lambda: (CS(), spam(Y | B, 25)))
test("cs_ystick_hold", lambda: (CS(), spam(Y, 14, ly=UP), press(Y, 1.3, ly=UP)), 3.5)
test("side_b", lambda: (CS(), spam(Y, 12), wait(0.3), spam(B, 25)))
test("side_yb", lambda: (CS(), spam(Y, 12), wait(0.3), spam(Y | B, 25)))
test("charge_tackle", lambda: TACKLE(), 3.0)
test("charge_tackle_rt", lambda: (press(Y, 1.25), press(Y, 0.06, rt=255)), 3.0)
test("tackle_rty", lambda: (TACKLE(), wait(0.2), spam(Y, 25, rt=255)))
test("tackle_b", lambda: (TACKLE(), wait(0.2), spam(B, 25)))
test("jumpwide_y", lambda: (TACKLE(), wait(0.2), spam(B, 12), wait(0.3), spam(Y, 25)))
for h in (0.3, 0.6, 1.0, 1.4, 1.8, 2.4):
    test(f"strong_hold_{h}", lambda h=h: STRONG_CHARGE(h), 3.5)
test("strong_y", lambda: (STRONG(), spam(Y, 30)))
test("strong_b", lambda: (STRONG(), spam(B, 30)))
test("strong_yb", lambda: (STRONG(), spam(Y | B, 30)))
test("strong_ystick_tcs", lambda: (STRONG(), spam(Y, 20, ly=UP), press(Y, 1.3, ly=UP)), 6.0)
test("strongcharge_b", lambda: (STRONG_CHARGE(0.9), press(Y | B, 0.06)), 3.0)
test("tackle2_y_tcs", lambda: (STRONG_CHARGE(0.9), press(Y | B, 0.06), wait(0.2), spam(Y, 6), press(Y, 1.3)), 6.0)
test("tackle2_rty", lambda: (STRONG_CHARGE(0.9), press(Y | B, 0.06), wait(0.2), spam(Y, 25, rt=255)))
for h in (0.3, 0.8, 1.3, 2.0):
    test(f"tcs_hold_{h}", lambda h=h: (STRONG_CHARGE(0.9), press(Y | B, 0.06), wait(0.2), spam(Y, 6), press(Y, h)), 6.5)
test("strongwide_y", lambda: (STRONG(), spam(B, 14), wait(0.3), spam(Y, 25), press(Y, 1.0)), 3.5)
test("strongwide_b", lambda: (STRONG(), spam(B, 14), wait(0.3), spam(B, 30)))
test("wide2_y", lambda: (STRONG(), spam(B, 14), wait(0.3), spam(B, 14), wait(0.3), spam(Y, 20), press(Y, 1.0)), 3.5)
test("wide2_b", lambda: (STRONG(), spam(B, 14), wait(0.3), spam(B, 14), wait(0.3), spam(B, 25)))
test("wide2_yb", lambda: (STRONG(), spam(B, 14), wait(0.3), spam(B, 14), wait(0.3), spam(Y | B, 25)))
test("side2_y", lambda: (STRONG(), spam(Y, 12), wait(0.3), spam(Y, 20), press(Y, 1.0)), 3.5)
test("side2_b", lambda: (STRONG(), spam(Y, 12), wait(0.3), spam(B, 25)))
test("side2_yb", lambda: (STRONG(), spam(Y, 12), wait(0.3), spam(Y | B, 25)))
test("rising2_b", lambda: (STRONG(), spam(Y | B, 14), wait(0.5), spam(B, 30)))
test("rising2_y", lambda: (STRONG(), spam(Y | B, 14), wait(0.5), spam(Y, 30), press(Y, 1.0)), 3.5)
test("wide_b", lambda: (press(B), wait(0.2), spam(B, 30)))
test("wide_y", lambda: (press(B), wait(0.2), spam(Y, 25), press(Y, 1.0)), 3.5)
test("wide_yb", lambda: (press(B), wait(0.2), spam(Y | B, 30)))
test("rising_b", lambda: (press(Y | B), wait(0.3), spam(B, 40)))
test("rising_y", lambda: (press(Y | B), wait(0.3), spam(Y, 40), press(Y, 1.0)), 3.5)
test("guard_kick", lambda: (press(0, 0.8, rt=255), press(Y, 0.06, rt=255), press(0, 0.4, rt=255), spam(Y, 25)))
test("walk", lambda: press(0, 2.0, ly=UP), 2.0)
test("walk_y", lambda: (press(0, 1.0, ly=UP), press(Y, 1.2, ly=UP)), 3.0)
test("charge_stick", lambda: (press(Y, 0.8), press(Y, 1.2, lx=UP)), 3.0)
test("roll_left", lambda: press(A, 0.06, lx=-UP), 2.0)
test("roll_right", lambda: press(A, 0.06, lx=UP), 2.0)
test("roll_back", lambda: press(A, 0.06, ly=-UP), 2.0)
test("roll_roll", lambda: (press(A, 0.06), wait(0.3), spam(A, 20)), 2.0)
test("cs_roll", lambda: (CS(), spam(A, 25)), 2.0)
test("sheathe_draw", lambda: (press(X), wait(1.5), press(Y, 0.06)), 2.5)
print("\n".join(out))
