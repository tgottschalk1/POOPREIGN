"""Sounds of docs/GUNS_V2.md: fourteen guns like real ones, made from nothing but numpy (building blocks of synth.py). No recordings.
usage: tools/.venv/Scripts/python.exe tools/nightwatch/audio/synth2.py [name ...]   -> assets/nightwatch/audio_v2/*.wav
Everything that is not a gun (dive, land, beacon, warning, blasts ...) is taken over from synth.py unchanged.
A gunshot here: crack (the bullet), blast (burning powder: noise that turns dull), thump (pressure), action (steel), and the echo of open land."""
import shutil, sys, zlib
import numpy as np
import synth as s
from synth import SR, T, n_of, noise, band, env, sweep, modes, put, click, clack, ratchet, room, drive, j, db, scrape, steps, tinkle, crackle, loud, whoosh, cloth, IRON, BRASS, hit, empty
OUT = s.OUT.parent / "audio_v2"

def field(x, tail, wet, dark=2200):
    """echo over open land: no walls, a late, soft, darkening roll with a few returns from far off"""
    n = tail * 1.5; h = band(noise(n), 90, dark, 1) * env(n, .03, tail / 3.5)
    for _ in range(4): i = n_of(s.R.uniform(.08, max(.1, tail * .6))); h[i:i + 480] += noise(.01)[:len(h[i:i + 480])] * s.R.uniform(.5, 1.6) * np.exp(-i / SR / tail * 2)
    h /= np.sqrt((h ** 2).sum()) + 1e-9; m = len(x) + len(h); k = 1 << (m - 1).bit_length(); y = np.fft.irfft(np.fft.rfft(x, k) * np.fft.rfft(h, k), k)[:m] * wet; y[:len(x)] += x
    return y

def gun(length, crack, blast, thump, action=None, tail=.5, wet=.2, grit=1.8, extra=None):
    """crack (level, Hz); blast (low, high, seconds, level); thump (from, to, seconds, level); action (Hz, delay, level)"""
    y = np.zeros(n_of(length)); lv, f = crack
    if lv: put(y, band(noise(.03), f, 15000) * env(.03, .0001, .0016), 0, 2.0 * lv); put(y, band(noise(.05), f * .5, 9000) * env(.05, .0002, .005), .0004, .9 * lv)
    lo, hi, d, lv = blast; L = min(length, d * 9); b = noise(L); put(y, band(b, lo, hi) * env(L, .0006, d) + band(b, lo * .5, hi * .28) * env(L, .003, d * 2.4) * .8, .0006, 1.2 * lv)
    a, z, d, lv = thump; put(y, sweep(min(length, d * 7), j(a, .03), j(z, .03), d * .3, d), .0008, 1.5 * lv)
    y = drive(y, grit)
    if action: f, at, lv = action; put(y, clack(j(f)), j(at, .06), lv)
    if extra is not None: put(y, extra, 0, 1)
    return field(y, tail, wet)

# ---- shots ----------------------------------------------------------------------------------------------------------
def marrowgate(): return gun(.75, (.55, 2200), (110, 3600, .050, 1.2), (140, 44, .085, 1.3), None, .9, .26, 2.4)                 # pump gun: broad boom
def dustwarden():                                                                                                                  # sawn-off: both a bang and a bellow, brighter and rougher
    e = np.zeros(n_of(.6)); put(e, band(noise(.4), 500, 7000) * env(.4, .001, .045), .003, .35); return gun(.8, (.9, 1700), (140, 5200, .062, 1.4), (118, 38, .10, 1.4), None, 1.0, .3, 3.2, e)
def tollkeeper(): return gun(.42, (.5, 2600), (170, 3200, .030, 1.1), (165, 58, .050, 1.2), (560, .045, .30), .45, .18, 2.2)      # automatic shotgun: short, with its heavy bolt
def harrow(): return gun(.26, (.9, 3300), (380, 6500, .017, 1.), (230, 88, .026, .9), (1150, .030, .20), .30, .15, 1.8)          # assault rifle
def palisade(): return gun(.50, (1.15, 2900), (260, 6000, .030, 1.1), (190, 66, .045, 1.05), (840, .042, .22), .70, .22, 2.0)    # marksman rifle: harder, longer
def threshold(): return gun(.28, (.75, 3000), (300, 4600, .016, 1.0), (125, 50, .034, 1.35), (640, .030, .42), .26, .14, 2.2, .10 * np.r_[np.zeros(n_of(.05)), tinkle(.2, 3, 2400, .03)])  # belt gun: low chug and links
def farwarden(): return gun(.95, (1.35, 2700), (230, 7000, .040, 1.1), (170, 50, .070, 1.15), None, 1.5, .30, 2.0)               # bolt rifle: whip crack and a long roll
def stillwater():                                                                                                                  # suppressed: a cough of gas and the bolt, no crack
    y = np.zeros(n_of(.34)); b = noise(.3); put(y, band(b, 180, 1500) * env(.3, .0025, .020), 0, 1.1); put(y, band(b, 1500, 5200) * env(.3, .002, .010), .001, .28)
    put(y, sweep(.2, j(150), 72, .012, .024, .002), 0, .9); y = drive(y, 1.2); put(y, clack(j(1250), .4), j(.026, .06), .38); return field(y, .3, .12, 1500)
def lastword():                                                                                                                    # anti-materiel: pressure first, then the land answers
    e = np.zeros(n_of(1.3)); put(e, sweep(1.1, 62, 27, .12, .20, .003), .004, .9); put(e, band(noise(1.), 50, 480) * env(1., .012, .16), .01, .8); return gun(1.35, (1.4, 1900), (120, 6000, .065, 1.4), (120, 33, .13, 1.5), (380, .10, .16), 2.0, .34, 3.0, e)
def rocket(pop, breath, lo, hi, length):
    y = np.zeros(n_of(length)); put(y, gun(.4, (.35, 1800), (120, 2600, .03, 1.), (pop, pop * .4, .06, 1.3), None, .3, .15, 2.4), 0, 1); w = whoosh(length - .05, lo, hi, .16); put(y, w / np.abs(w).max(), .02, breath)
    fz = noise(length - .1); put(y, band(fz, 1800, 9000) * env(length - .1, .03, length / 5) * (1 + .5 * np.sin(2 * np.pi * 37 * T(length - .1))), .05, .10); return y
def doorbreaker(): return field(rocket(125, .75, 260, 900, 1.2), .9, .24)                                                         # one big rocket: bang behind, roar away
def kingsfall(): return field(rocket(210, .60, 520, 1900, .85), .5, .18)                                                          # tubes: hollow pop, thinner hiss
def wasp(): return gun(.17, (.65, 3900), (620, 7500, .010, .9), (300, 125, .015, .75), (1900, .020, .22), .18, .11, 1.5)         # submachine gun: dry and small
def curfew(): return gun(.26, (.85, 3500), (520, 6800, .015, 1.), (260, 105, .022, .85), (1550, .034, .26), .32, .16, 1.7)       # pistol: snap and slide
def ironvow(): return gun(.50, (.9, 2000), (420, 3400, .024, 1.45), (290, 92, .042, 1.15), None, .55, .20, 3.2, .16 * modes(.45, 720, IRON, .12))  # revolver: big for its size, the frame rings

# ---- handling. Every sound lies on the times of the clip it belongs to (motions/families.py) at the gun's own reload time ------------
def seq(length, *parts): return steps(length, *parts, size=.18, wet=.10)
def mag_out(f, w, at, foley=.12): return seq(at + .45, (max(0, at - .22), foley, cloth(.25)), (at - .02, .55, click(1, f * 1.4)), (at, .8, clack(f * .8, w)), (at + .03, .35, scrape(.13, 900, 4600)))
def mag_in(f, w, bolt=None, fb=None):
    p = [(0, .30, scrape(.06, 900, 4200)), (.05, 1., clack(f * .62, 1.3 * w)), (.055, .25, modes(.2, f * 1.2, IRON, .04))]
    if bolt: p += [(bolt - .06, .7, clack(fb or f, .7 * w)), (bolt - .05, .3, scrape(.07, 1300, 6000)), (bolt + .06, 1., clack((fb or f) * .78, w))]
    return seq((bolt or .1) + .5, *p)
def settle(w=1.): return seq(.35, (0, .5, cloth(.28)), (.05, .22 * w, clack(900, .5)))
def pump_cycle(): return seq(.5, (0, .45, scrape(.07, 500, 3200)), (.045, 1., clack(520, 1.3)), (.15, .4, scrape(.06, 600, 3600)), (.20, 1.1, clack(430, 1.6)))
def bolt_cycle(f, w, span): return seq(span + .4, (0, .65, clack(f * 1.5, .5)), (span * .30, .4, scrape(.09, 1200, 5600)), (span * .48, .8, clack(f, w)), (span * .50, .22, tinkle(.2, 1, 2600, .02)), (span * .72, .35, scrape(.07, 1200, 5600)), (span, 1., clack(f * .8, 1.2 * w)))
def shell(): return seq(.3, (0, .35, scrape(.08, 1000, 4800)), (.075, .9, clack(690)), (.085, .3, click(1, 2100)))
def tube_open(): return seq(.4, (0, .4, cloth(.25)), (.12, .7, clack(620, .8)))
def tube_shut(): return seq(.4, (0, 1., clack(430, 1.5)), (.12, .3, cloth(.2)))
def break_open(): return seq(1.0, (.10, 1., clack(520, 1.3)), (.13, .4, modes(.3, 780, IRON, .07)), (.24, .45, clack(330, 1.4)), (.46, .5, scrape(.08, 1500, 6000)), (.50, .55, click(1, 2300)), (.62, .5, modes(.25, 1900, BRASS, .05)), (.70, .4, modes(.25, 2150, BRASS, .05)))
def break_shut(): return seq(.5, (0, 1.2, clack(400, 1.9)), (.004, .45, modes(.35, 690, IRON, .08)), (.02, .4, click(1, 1700)))
def belt_open(): return seq(2.1, (.70, .7, clack(760)), (.90, .4, ratchet(3, .09, 1700)), (.98, .8, clack(420, 1.2)), (1.38, .9, clack(500, 1.5)), (1.42, .4, scrape(.2, 400, 2600)), (1.5, .35, ratchet(7, .28, 2500, -.2)))
def belt_shut(): return seq(1.3, (0, 1.3, clack(330, 2.)), (.004, .4, modes(.35, 560, IRON, .08)), (.44, .4, scrape(.13, 700, 3600)), (.56, .9, clack(520, 1.3)), (.68, 1.1, clack(400, 1.6)))
def rev_open(): return seq(1.2, (.30, .8, clack(1150, .7)), (.36, .4, ratchet(4, .10, 3000)), (.60, .7, click(1, 1900)), *[(.70 + .035 * k + s.R.uniform(0, .02), .30, modes(.22, s.R.uniform(1900, 2700), BRASS, .05)) for k in range(6)])
def rev_shut(): return seq(.6, (0, 1., clack(820, 1.1)), (.05, .45, ratchet(5, .13, 3100, .2)), (.22, .55, click(1, 1500)))
def tube_ready(at, f): return seq(at + .6, (.10, .4, cloth(.35)), (.25, .5, clack(420, 1.2)), (at, .45, cloth(.3)), (at + .12, .5, clack(f, .8)))
def tube_load(f): return seq(.75, (0, .5, scrape(.16, 260, 1900)), (.15, 1.2, clack(f, 2.1)), (.16, .4, modes(.4, f * 1.3, IRON, .11)), (.34, .5, click(1, 1600)))

N = lambda r, *a: (lambda: r(*a))
SHOT = {"nw_gravebloom": (marrowgate, -10.5), "ar_dustwarden": (dustwarden, -9.5), "ar_tollkeeper": (tollkeeper, -12), "nw_cinderhail": (harrow, -15), "ar_palisade": (palisade, -12.5), "ar_threshold": (threshold, -14),
        "nw_longvigil": (farwarden, -10.5), "ar_stillwater": (stillwater, -20), "ar_lastword": (lastword, -9), "nw_kilnmouth": (doorbreaker, -11), "ar_kingsfall": (kingsfall, -13), "ar_wasp": (wasp, -17), "ar_curfew": (curfew, -15.5), "ar_ironvow": (ironvow, -10.5)}
# impact: ring Hz, material, ring s, thud Hz, length, level; empty click Hz
IMPACT = {"nw_gravebloom": (700, 105, .3, -21), "ar_dustwarden": (620, 95, .32, -20), "ar_tollkeeper": (760, 115, .28, -22), "nw_cinderhail": (1500, 150, .26, -22), "ar_palisade": (1150, 130, .3, -20), "ar_threshold": (1300, 135, .26, -22), "nw_longvigil": (900, 105, .4, -18),
          "ar_stillwater": (1250, 125, .3, -20), "ar_lastword": (480, 72, .55, -15), "nw_kilnmouth": (380, 80, .4, -19), "ar_kingsfall": (430, 88, .36, -20), "ar_wasp": (1900, 175, .22, -24), "ar_curfew": (1700, 165, .24, -23), "ar_ironvow": (980, 110, .34, -19)}
EMPTY = {"nw_gravebloom": 1700, "ar_dustwarden": 1450, "ar_tollkeeper": 1850, "nw_cinderhail": 2500, "ar_palisade": 2250, "ar_threshold": 1350, "nw_longvigil": 2050, "ar_stillwater": 2700, "ar_lastword": 1150, "nw_kilnmouth": 1000, "ar_kingsfall": 1250, "ar_wasp": 3100, "ar_curfew": 2900, "ar_ironvow": 1600}
def magazine(free, f, w, bolt=True, one=False):
    """times of reload_mag: out at .26, in at .71, bolt at .84 of the whole (one hand: slide at .87)"""
    load = {2.1: 1.5, 2.8: 2., 2.4: 1.7, 2.7: 2., 3.6: 2.7, 1.7: 1.2, 1.25: .9}[free]; at = (.87 if one else .84) * free - load
    return N(mag_out, f, w, (.20 if one else .26) * free), N(mag_in, f, w, max(.14, at) if bolt else None), N(settle, w)
RELOAD = {"nw_gravebloom": (tube_open, shell, tube_shut), "ar_dustwarden": (break_open, break_shut, settle), "ar_tollkeeper": magazine(2.8, 620, 1.4), "nw_cinderhail": magazine(2.1, 900, 1.), "ar_palisade": magazine(2.4, 780, 1.1),
          "ar_threshold": (belt_open, belt_shut, settle), "nw_longvigil": magazine(2.7, 700, 1.), "ar_stillwater": magazine(2.4, 1050, .8), "ar_lastword": magazine(3.6, 430, 1.8), "nw_kilnmouth": (N(tube_ready, 1.1, 520), N(tube_load, 250), N(settle, 1.6)),
          "ar_kingsfall": (N(tube_ready, 1.6, 700), N(tube_load, 340), N(settle, 1.4)), "ar_wasp": magazine(1.7, 1250, .7), "ar_curfew": magazine(1.25, 1450, .6, True, True), "ar_ironvow": (rev_open, rev_shut, N(settle, .7))}
STEPS = ("out", "in", "ready")
CYCLE = {"nw_gravebloom": (pump_cycle, -20), "nw_longvigil": (N(bolt_cycle, 900, .9, .27), -23), "ar_lastword": (N(bolt_cycle, 520, 1.6, .36), -20)}
SOUNDS = {}
for k in SHOT:
    f, thud, length, lv = IMPACT[k]
    SOUNDS[k + "_shot"] = (SHOT[k][0], 4, SHOT[k][1]); SOUNDS[k + "_hit"] = (N(hit, f, BRASS if f > 1200 else IRON, .05, thud, length), 3, lv); SOUNDS[k + "_empty"] = (N(empty, EMPTY[k]), 1, -28)
    for n, r, lv in zip(STEPS, RELOAD[k], (-24, -22, -32)): SOUNDS[f"{k}_reload_{n}"] = (r, 3 if r is shell else 1, lv)
    if k in CYCLE: SOUNDS[k + "_cycle"] = (CYCLE[k][0], 2, CYCLE[k][1])
OLD = {n: v for n, v in s.SOUNDS.items() if not n.startswith("nw_") or n.startswith("nw_longvigil_charge")}   # (nothing charges any more, but the runtime still knows the names)
SOUNDS |= OLD
files = lambda name: [name] if SOUNDS[name][1] == 1 else [f"{name}_{k + 1}" for k in range(SOUNDS[name][1])]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True); s.OUT = OUT
    for name in sys.argv[1:] or SOUNDS:
        make, _, target = SOUNDS[name]
        for f in files(name): s.R = np.random.default_rng(zlib.crc32(f.encode())); s.write(f, s.finish(make(), target, name.endswith("_loop")))
    if len(sys.argv) == 1: [shutil.copy2(p, OUT / p.name) for p in (OUT.parent / "audio").glob("st_*.wav")]          # strikes/synth_strikes.py writes there
    print(len(list(OUT.glob("*.wav"))), "files in", OUT)
