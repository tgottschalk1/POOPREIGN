"""Virtual-pad test script for the MHW Great Sword (reference lab, MhwRefLab "padfile"; docs/MHW_GREATSWORD.md).

Every transition of MHW's Great Sword action graph (hm/wp/wp00/wp00_action.fsm, decoded by tools/mhw/mhw_xfs.py) is
driven with a virtual Xbox pad on the game clock; follow-up buttons are spammed from the start of the action so the
per-frame log ("hframe": action, motion, frame) shows the earliest frame MHW takes each link. Xbox layout = MHW's
default (Y Triangle, B Circle, A Cross, X Square, RT R2, left stick).

    tools/.venv/Scripts/python.exe tools/mhw/reflab/gs_pad_tests.py > C:/GameMashups/MHWRefLab/gs_tests.txt
"""
Y, B, A, X, RB = 0x8000, 0x2000, 0x1000, 0x4000, 0x0200
UP = 32000
out = []


def press(buttons=0, sec=0.05, rt=0, lx=0, ly=0):
    out.append(f"{buttons:04x} 0 {rt} {lx} {ly} {sec:.3f}")


def wait(sec):
    out.append(f"wait {sec:.3f}")


def spam(buttons, count=30, gap=0.05, rt=0, lx=0, ly=0, hold=0.05):
    for _ in range(count):
        press(buttons, hold, rt, lx, ly)
        wait(gap)


def test(name, body, settle=3.2):
    out.append(f"label {name}")
    body()
    wait(settle)
    out.append("end")
    wait(0.3)


def charged(level_s):
    press(Y, level_s)


# drawn idle first (Y from sheathed = draw attack), then every node of the graph
test("draw_attack", lambda: press(Y, 0.05), 3.5)
test("idle_y_tap", lambda: press(Y, 0.05))
for s in (0.4, 0.8, 1.3, 1.8, 3.0):
    test(f"idle_y_hold_{s}", lambda s=s: charged(s))
test("idle_b", lambda: press(B))
test("idle_yb", lambda: press(Y | B))
test("idle_a", lambda: press(A), 2.0)
test("idle_a_left", lambda: press(A, 0.05, lx=-UP), 2.0)
test("idle_a_right", lambda: press(A, 0.05, lx=UP), 2.0)
test("idle_a_back", lambda: press(A, 0.05, ly=-UP), 2.0)
test("walk", lambda: press(0, 2.0, ly=UP), 1.5)
test("walk_turn", lambda: (press(0, 1.0, ly=UP), press(0, 1.0, lx=UP), press(0, 1.0, ly=-UP)), 1.5)
test("walk_charge", lambda: (press(0, 0.5, ly=UP), press(Y, 1.4, ly=UP)))
test("guard", lambda: press(0, 1.0, rt=255), 1.5)
test("guard_kick_tackle", lambda: (press(0, 0.6, rt=255), press(Y, 0.05, rt=255), spam(Y, 30)))

# after the overhead / charged slash
test("vs_then_y", lambda: (press(Y, 0.05), spam(Y)))
test("vs_then_b", lambda: (press(Y, 0.05), spam(B)))
test("vs_then_yb", lambda: (press(Y, 0.05), spam(Y | B)))
test("vs_then_ystick", lambda: (press(Y, 0.05), spam(Y, 12, ly=UP), press(Y, 1.4, ly=UP)), 4.0)
test("vs_then_rt", lambda: (press(Y, 0.05), spam(0, 20, rt=255)))
test("charge_then_b", lambda: (press(Y, 0.8), press(Y | B, 0.05), press(Y, 0.3)), 3.5)
test("charge_then_rt", lambda: (press(Y, 0.8), press(Y, 0.05, rt=255), press(Y, 0.3)), 3.5)
# side blow and its follow-ups
test("side_then_yhold", lambda: (press(Y, 0.05), spam(Y, 14), press(Y, 1.4)), 4.0)
test("side_then_b", lambda: (press(Y, 0.05), spam(Y, 8), spam(B, 25)))
test("side_then_yb", lambda: (press(Y, 0.05), spam(Y, 8), spam(Y | B, 25)))
# wide slash and its follow-ups
test("wide_then_yhold", lambda: (press(B), spam(Y, 12), press(Y, 1.4)), 4.0)
test("wide_then_b", lambda: (press(B), spam(B, 30)))
test("wide_then_yb", lambda: (press(B), spam(Y | B, 30)))
# rising slash and its follow-ups
test("rising_then_yhold", lambda: (press(Y | B), spam(Y, 20), press(Y, 1.4)), 4.0)
test("rising_then_b", lambda: (press(Y | B), spam(B, 30)))
# tackle and its follow-ups (tackle out of a charge)
test("tackle_then_yhold", lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(Y, 10), press(Y, 1.4)), 4.5)
test("tackle_then_b", lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(B, 25)))
test("tackle_then_rty", lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(Y, 25, rt=255)))
test("jumpwide_then_y", lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(B, 12), spam(Y, 25)))
# strong charge chain: charge > B tackle > hold Y = strong charge > release > follow-ups
STRONG = lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(Y, 8), press(Y, 1.4))
test("strong_slash", STRONG, 3.5)
test("strong_then_y", lambda: (STRONG(), spam(Y, 30)))
test("strong_then_b", lambda: (STRONG(), spam(B, 30)))
test("strong_then_yb", lambda: (STRONG(), spam(Y | B, 30)))
test("strong_then_ystick_tcs", lambda: (STRONG(), spam(Y, 14, ly=UP), press(Y, 1.4, ly=UP)), 6.5)
test("strong_charge_then_b_tcs", lambda: (press(Y, 0.6), press(Y | B, 0.05), spam(Y, 8), press(Y, 0.6), press(Y | B, 0.05),
                                         spam(Y, 8), press(Y, 1.4)), 6.5)
test("strongwide_then_y", lambda: (STRONG(), spam(B, 14), spam(Y, 25), press(Y, 1.2)), 4.0)
test("strongwide_then_b", lambda: (STRONG(), spam(B, 14), spam(B, 30)))
# rolls: early / late follow-ups (MHW's phase 0 / 1)
for d in (0.15, 0.45, 0.75):
    test(f"roll_y_{d}", lambda d=d: (press(A), wait(d), spam(Y, 12)))
    test(f"roll_b_{d}", lambda d=d: (press(A), wait(d), spam(B, 12)))
# put away / heal reference: X sheathes with the weapon drawn, X again uses the item (potion)
test("sheathe_x", lambda: press(X), 2.5)
test("item_x", lambda: press(X), 4.0)
test("draw_y_again", lambda: press(Y, 0.05), 3.5)
print("\n".join(out))
