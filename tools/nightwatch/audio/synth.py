"""Nightwatch sounds, made from nothing but numpy: filtered noise, struck-metal/glass modes and a small synthetic room.
No samples from any game. Character: clockwork, iron, brass, coal fire, glass.
usage: tools/.venv/Scripts/python.exe tools/nightwatch/audio/synth.py [name ...]   -> assets/nightwatch/audio/*.wav (48 kHz mono 16-bit)
"""
import sys, wave, zlib
from pathlib import Path
import numpy as np

SR = 48000
OUT = Path(__file__).resolve().parents[3] / "assets/nightwatch/audio"
db = lambda d: 10 ** (d / 20)
R = np.random.default_rng(0)            # reseeded per file, so one file can be remade alone

n_of = lambda s: int(round(s * SR))
T = lambda s: np.arange(n_of(s)) / SR
noise = lambda s: R.standard_normal(n_of(s))
j = lambda x, amt=.05: x * (1 + R.uniform(-amt, amt))   # small random change per strike

def band(x, lo, hi, order=2):
    """zero-phase band-pass by spectrum (smooth Butterworth-shaped skirts); circular, so pad when the ends matter"""
    f = np.fft.rfftfreq(len(x), 1 / SR) + 1e-9
    g = 1 / np.sqrt(1 + (lo / f) ** (2 * order)) if lo else 1
    g = g / np.sqrt(1 + (f / hi) ** (2 * order)) if hi else g
    return np.fft.irfft(np.fft.rfft(x) * g, len(x))

def env(s, attack, decay, power=1.):
    t = T(s); a = np.clip(t / max(attack, 1e-5), 0, 1)
    return np.sin(a * np.pi / 2) ** 2 * np.exp(-np.clip(t - attack, 0, None) / decay) ** power

def sweep(s, f0, f1, glide, decay, attack=.001):
    """a body thump: pitch falls from f0 to f1"""
    t = T(s); f = f1 + (f0 - f1) * np.exp(-t / glide)
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * env(s, attack, decay)

IRON = [(1, 1, 1), (2.32, .7, .7), (3.87, .5, .5), (5.11, .4, .35), (7.6, .25, .25)]
BRASS = [(1, 1, 1), (2.0, .55, .8), (2.76, .6, .7), (4.07, .4, .5), (5.4, .35, .4), (8.93, .15, .25)]
GLASS = [(1, 1, 1), (2.32, .5, .6), (4.25, .4, .4), (6.63, .25, .25), (9.38, .12, .18)]
def modes(s, f, table, decay, attack=.0004):
    t = T(s); y = np.zeros(len(t))
    for r, a, d in table:
        fr = j(f * r, .012)
        if fr < SR * .45:
            y += a * np.sin(2 * np.pi * fr * t + R.uniform(0, 6.28)) * np.exp(-t / (decay * d))
    return y / 2 * np.clip(t / attack, 0, 1) * np.clip((s - t) / min(.06, s * .3), 0, 1)   # fade: a cut ring clicks

def put(dst, src, at=0., gain=1.):
    i = n_of(at); k = min(len(src), len(dst) - i)
    if k > 0: dst[i:i + k] += src[:k] * gain
    return dst

def click(hard=1., f=2600):
    """one small part meeting another: a 3 ms tick with a short iron ring"""
    s = .09
    return band(noise(s), f * .5, f * 2.6) * env(s, .0003, .0022) * 1.2 * hard + modes(s, j(f * .62), IRON, .016) * .5 * hard

def clack(f=700, weight=1.):
    """a heavier latch: two contacts a few ms apart, plus a dull housing"""
    y = np.zeros(n_of(.22))
    put(y, click(1, f * 3.2), 0, .8); put(y, click(.8, f * 2.5), j(.011, .2), 1)
    put(y, modes(.2, f, IRON, .035), .011, .7); put(y, sweep(.16, f * .5, f * .24, .02, .035), .011, weight)
    return y

def ratchet(count, s, f=2300, rise=0.):
    y = np.zeros(n_of(s + .12))
    for k in range(count):
        put(y, click(R.uniform(.7, 1), f * (1 + rise * k / max(1, count - 1))), s * k / count + R.uniform(0, .003))
    return y

def crackle(s, rate, lo=900, hi=7000):
    y = np.zeros(n_of(s))
    for _ in range(R.poisson(rate * s)):
        d = R.uniform(.004, .02)
        put(y, band(noise(d), lo, hi) * env(d, .0003, d / 5), R.uniform(0, s - d), R.uniform(.1, 1) ** 2)
    return y

def tinkle(s, count, f=3200, spread=.12):
    y = np.zeros(n_of(s))
    for _ in range(count):
        at = min(s * .5, R.exponential(spread))
        put(y, modes(s - at, f * R.uniform(.7, 1.9), GLASS, R.uniform(.03, .11)), at, R.uniform(.15, .8))
    return y

def room(x, size=.35, wet=.2, dark=4500):
    """short stone room: early reflections and a darkening noise tail"""
    s = size * 1.6; h = band(noise(s), 160, dark, 1) * env(s, .006, size / 3.2)
    for _ in range(7): h[n_of(R.uniform(.006, .045))] += R.choice([-1, 1]) * R.uniform(1, 3)
    h /= np.sqrt((h ** 2).sum()); n = len(x) + len(h); k = 1 << (n - 1).bit_length()
    y = np.fft.irfft(np.fft.rfft(x, k) * np.fft.rfft(h, k), k)[:n]
    y *= wet; y[:len(x)] += x
    return y

loud = lambda x, w=.05: np.sqrt(np.convolve(x * x, np.ones(min(n_of(w), len(x))) / n_of(w), "valid").max())
drive = lambda x, g: np.tanh(x / (np.abs(x).max() + 1e-9) * g)

# ---- recipes ------------------------------------------------------------------------------------------------------
def shot(s, thump, chuff, latch, ring, ring_mat, tail, grit=1.4, glass=0, room_size=.4, wet=.22):
    y = np.zeros(n_of(s))
    put(y, band(noise(.02), 1500, 11000) * env(.02, .0002, .0025), 0, 1.3)                   # striker: transient
    f0, f1, d = thump; put(y, sweep(min(s, d * 7), j(f0), j(f1), d * .35, d), .001, 1.5)      # body
    lo, hi, d = chuff; b = noise(min(s, d * 8)); L = min(s, d * 8)                             # coal gas: bright, then dull
    put(y, band(b, lo, hi) * env(L, .001, d) + band(b, lo * .5, hi * .3) * env(L, .004, d * 2.2) * .8, .001, 1.1)
    put(y, clack(latch), j(.028, .15), .32)                                                   # the action cycling
    put(y, modes(min(s, .6), j(ring, .02), ring_mat, tail), .002, .2)
    if glass: put(y, tinkle(min(s, .6), glass), .02, .12)
    return room(drive(y, grit), room_size, wet)

def cinderhail_shot(): return shot(.3, (210, 82, .032), (320, 5200, .020), 820, 1480, BRASS, .07, 1.5, 1, .28, .18)
def gravebloom_shot(): return shot(.6, (150, 46, .085), (150, 3600, .055), 420, 610, IRON, .13, 2.2, 2, .6, .3)
def longvigil_shot():
    y = shot(.7, (260, 60, .06), (420, 7500, .03), 600, 930, GLASS, .30, 1.7, 5, .8, .3)
    t = T(.35); put(y, np.sin(2 * np.pi * np.cumsum(2400 * np.exp(-t / .07) + 240) / SR) * env(.35, .001, .06), .002, .22)
    return y
def kilnmouth_shot():
    y = shot(.65, (118, 52, .11), (110, 1300, .07), 330, 285, IRON, .22, 1.8, 0, .6, .28)
    return put(y, band(noise(.4), 90, 700) * env(.4, .03, .09), .02, .5)                      # hollow kiln breath

def hit(f, mat, d, thud, s=.32, glass=0):
    y = np.zeros(n_of(s))
    put(y, band(noise(.05), 900, 9000) * env(.05, .0003, .006), 0, 1); put(y, sweep(.15, thud * 2, thud, .012, .03), 0, 1)
    put(y, modes(s, j(f, .04), mat, d), 0, .45); put(y, crackle(s, 50), .01, .35)
    if glass: put(y, tinkle(s, glass), .004, .3)
    return room(drive(y, 1.3), .25, .16)

def empty(f): 
    y = np.zeros(n_of(.25)); put(y, click(1, f)); put(y, click(.5, f * .8), .034); put(y, modes(.2, f * .3, IRON, .03), .034, .25)
    return room(y, .2, .12)

def steps(s, *parts, size=.25, wet=.14):
    y = np.zeros(n_of(s))
    for at, g, x in parts: put(y, x, at, g)
    return room(y, size, wet)
scrape = lambda s, lo, hi: band(noise(s), lo, hi) * np.sin(np.linspace(0, np.pi, n_of(s))) ** 1.5 * (.6 + .4 * np.sign(np.sin(2 * np.pi * 95 * T(s)))) 

def cinder_out(): return steps(.45, (0, .8, clack(900)), (.05, .5, scrape(.16, 1100, 5200)), (.17, .3, modes(.25, 1250, BRASS, .06)))
def cinder_in(): return steps(.42, (0, .35, scrape(.12, 900, 4200)), (.12, 1, clack(640, 1.4)), (.128, .3, modes(.25, 980, BRASS, .07)))
def cinder_wind(): return steps(.6, (0, .75, ratchet(9, .34, 2300, .35)), (.37, .9, clack(980)))
def grave_open(): return steps(.5, (0, .9, clack(480, 1.3)), (.09, .45, scrape(.2, 500, 2600)), (.29, .5, clack(390)))
def grave_shell(): return steps(.32, (0, .35, scrape(.09, 1300, 6000)), (.085, .9, clack(760)), (.09, .35, modes(.2, 1750, BRASS, .05)))
def grave_close(): return steps(.45, (0, .35, scrape(.1, 500, 2400)), (.11, 1.1, clack(360, 1.8)), (.15, .5, click(1, 1900)))
def vigil_open(): return steps(.5, (0, .7, clack(700)), (.07, .4, ratchet(5, .15, 2900, -.2)), (.2, .4, modes(.3, 2100, GLASS, .1)))
def vigil_lens(): return steps(.5, (0, .3, scrape(.12, 2000, 8000)), (.13, .55, modes(.35, 1760, GLASS, .14)), (.13, .6, clack(900, .7)))
def vigil_close(): return steps(.5, (0, .45, ratchet(6, .18, 2400, .3)), (.21, 1, clack(560, 1.4)))
def kiln_lid(): return steps(.6, (0, .4, band(noise(.3), 200, 1200) * env(.3, .05, .07)), (.03, .5, scrape(.25, 280, 1700)), (.28, .9, clack(300, 1.6)), (.28, .4, modes(.3, 410, IRON, .1)))
def kiln_load(): return steps(.5, (0, .4, scrape(.16, 350, 2000)), (.17, 1.2, clack(260, 2.2)), (.2, .4, crackle(.25, 60)))
def kiln_shut(): return steps(.6, (0, 1.2, clack(280, 2.2)), (.01, .5, modes(.5, 330, IRON, .13)), (.13, .6, ratchet(4, .13, 1500)))

def charge_rise():
    s = 1.2; t = T(s); u = t / s                                   # exactly the 1.2 s of a full charge
    f = 170 * 2 ** (u ** 1.3 * 1.75); ph = 2 * np.pi * np.cumsum(f) / SR
    y = sum(a * np.sin(ph * r + i) for i, (r, a) in enumerate([(1, .7), (2.003, .45), (3.01, .3), (4.98, .18 )])) * (.18 + .82 * u ** 1.4)
    y *= 1 + .25 * u * np.sin(2 * np.pi * np.cumsum(7 + 16 * u) / SR)
    y += band(noise(s), 1200, 6000) * .10 * u ** 2
    at = 0.
    while at < s - .05:                                              # the escapement ticks faster and faster
        put(y, click(1, 2500 + 1500 * at / s), at, .5); at += .16 - .115 * at / s
    y *= np.clip(t / .03, 0, 1) * np.clip((s - t) / .03, 0, 1)
    return y
def charge_full(): return steps(.7, (0, .6, clack(1100, .5)), (0, .8, modes(.6, 1320, GLASS, .2)), (.012, .4, modes(.6, 1980, GLASS, .16)), size=.5, wet=.25)
def charge_release():
    s = .55; y = np.zeros(n_of(s)); t = T(.5)
    f = 560 * np.exp(-t / .13) + 90; put(y, np.sin(2 * np.pi * np.cumsum(f) / SR) * env(.5, .004, .1), 0, .6)
    put(y, band(noise(.3), 700, 5000) * env(.3, .01, .05), 0, .5); put(y, ratchet(6, .16, 3000, -.5), .02, .3)
    return room(y, .3, .15)

def whoosh(s, lo0, lo1, peak):
    """moving-band noise: overlap-added slices, so the pitch really travels"""
    y = np.zeros(n_of(s) + 2048); x = noise(s + .1); w = np.hanning(2048)
    for i in range(0, n_of(s), 512):
        u = i / n_of(s); c = lo0 + (lo1 - lo0) * np.sin(np.pi * min(1, u / (2 * peak))) if u < peak * 2 else lo0
        g = np.sin(np.pi * u ** (np.log(.5) / np.log(peak))) ** 2
        y[i:i + 2048] += band(x[i:i + 2048] * w, c * .6, c * 1.7) * g
    return y[:n_of(s)]
def cloth(s): return band(noise(s), 500, 4500) * np.interp(T(s), np.linspace(0, s, 14), np.r_[0, R.uniform(.1, 1, 12), 0])
def dive():
    y = whoosh(.5, 260, 950, .35) * 1.2; put(y, cloth(.35), .02, .16); put(y, click(.5, 1900), .05, .25); put(y, click(.4, 1500), .19, .2)
    return y
def land():
    y = np.zeros(n_of(.55)); put(y, sweep(.3, 120, 48, .03, .06, .003), 0, 1.4); put(y, band(noise(.3), 80, 900) * env(.3, .003, .035), 0, .9)
    put(y, band(noise(.35), 700, 5000) * env(.35, .02, .07), .03, .22); put(y, sweep(.2, 100, 55, .02, .04), .09, .5)
    put(y, clack(620), .045, .16); put(y, modes(.3, 1150, BRASS, .05), .05, .07)
    return room(y, .3, .15)
def beacon_throw():
    y = whoosh(.42, 500, 1500, .3); put(y, ratchet(7, .28, 2700, .3), .03, .14); put(y, modes(.35, 1560, GLASS, .1), .01, .12)
    return y
def beacon_land():
    y = np.zeros(n_of(1.5)); put(y, clack(520, 1.4), 0, .8)
    for at, f, g in [(.09, 587.33, .6), (.25, 880, .5), (.41, 1174.66, .42)]: put(y, modes(1.5 - at, f, GLASS, .42, .003), at, g)
    return room(y, .9, .3)
def warning():
    y = np.zeros(n_of(1.0))                                          # a struck watch-bell with a dark under-note
    put(y, modes(1, 392, BRASS, .4), 0, .9); put(y, modes(1, 415.3, BRASS, .33), 0, .5); put(y, sweep(.5, 130, 98, .05, .16), 0, .7)
    put(y, click(1, 2100), 0, .4)
    return room(y, .8, .28)
def blast(s, f0, f1, d, chuff, debris, glass, grit, size):
    y = np.zeros(n_of(s))
    put(y, band(noise(.03), 1200, 9000) * env(.03, .0003, .004), 0, 1); put(y, sweep(min(s, d * 7), f0, f1, d * .3, d, .002), 0, 1.7)
    b = noise(s); put(y, band(b, 120, 4200) * env(s, .002, chuff * .35), 0, 1); put(y, band(b, 60, 900) * env(s, .012, chuff), 0, 1.3)
    put(y, band(noise(s), 40, 260) * env(s, .06, chuff * 1.6), 0, 1.1)
    y = drive(y, grit); fade = np.exp(-T(s) / (s * .3))
    put(y, crackle(s, debris) * fade, .06, .45); put(y, modes(s, 205, IRON, .25), .01, .13)
    if glass: put(y, tinkle(s, glass, 2700, .25), .05, .10)
    return room(y, size, .3, 2600)
def blast_small(): return blast(1.1, 130, 44, .10, .13, 55, 4, 2.2, .7)
def blast_big(): return blast(2.4, 95, 31, .24, .34, 60, 9, 2.8, 1.4)
def lantern_shot():
    y = np.zeros(n_of(.32)); t = T(.2)
    put(y, click(.8, 3000), 0, .5); put(y, modes(.3, j(1046.5, .02), GLASS, .07), .001, .7)
    put(y, np.sin(2 * np.pi * np.cumsum(1500 * np.exp(-t / .03) + 300) / SR) * env(.2, .001, .03), 0, .45)
    put(y, band(noise(.2), 400, 3000) * env(.2, .002, .02), 0, .6)
    return room(y, .3, .2)
def hearth_loop():
    s = 6.0; n = n_of(s); y = np.zeros(n)                              # everything is circular, so the seam does not exist
    def ring(lo, hi, order=2):                                          # periodic noise: the band filter works on the full circle
        return band(noise(s), lo, hi, order)
    slow = lambda k: 1 + sum(R.uniform(.1, .22) * np.sin(2 * np.pi * m * T(s) / s + R.uniform(0, 6.28)) for m in range(1, k))
    norm = lambda x: x / np.sqrt((x * x).mean())
    y += norm(ring(45, 190)) * slow(7) * .55 + norm(ring(220, 900)) * slow(11) * .28 + norm(ring(1500, 5000)) * slow(9) * .05
    def wrap(x, at, g):
        i = (n_of(at) + np.arange(len(x))) % n; np.add.at(y, i, x * g)
    for _ in range(58):
        d = R.uniform(.006, .03); wrap(band(noise(d), 700, 6000) * env(d, .0003, d / 5), R.uniform(0, s), R.uniform(.3, 1) ** 2 * 2.2)
    for k in range(5): wrap(modes(.7, R.uniform(700, 1100), BRASS, .15), R.uniform(0, s), .10)  # iron basket ticking as it warms
    return y

# name -> (recipe, variations, loudest 50 ms in dBFS)
SOUNDS = {
    "nw_cinderhail_shot": (cinderhail_shot, 3, -15), "nw_gravebloom_shot": (gravebloom_shot, 3, -10.5),
    "nw_longvigil_shot": (longvigil_shot, 3, -11), "nw_kilnmouth_shot": (kilnmouth_shot, 3, -11.5),
    "nw_cinderhail_hit": (lambda: hit(1500, BRASS, .05, 150), 3, -22), "nw_gravebloom_hit": (lambda: hit(700, IRON, .05, 105), 3, -20),
    "nw_longvigil_hit": (lambda: hit(1250, GLASS, .12, 130, .5, 6), 3, -18), "nw_kilnmouth_hit": (lambda: hit(380, IRON, .09, 80, .4), 3, -19),
    "nw_cinderhail_empty": (lambda: empty(2600), 1, -29), "nw_gravebloom_empty": (lambda: empty(1700), 1, -28),
    "nw_longvigil_empty": (lambda: empty(3100), 1, -29), "nw_kilnmouth_empty": (lambda: empty(1250), 1, -27),
    "nw_cinderhail_reload_out": (cinder_out, 1, -25), "nw_cinderhail_reload_in": (cinder_in, 1, -23), "nw_cinderhail_reload_wind": (cinder_wind, 1, -25),
    "nw_gravebloom_reload_in": (grave_open, 1, -23), "nw_gravebloom_reload_one": (grave_shell, 3, -25), "nw_gravebloom_reload_out": (grave_close, 1, -21),
    "nw_longvigil_reload_open": (vigil_open, 1, -25), "nw_longvigil_reload_lens": (vigil_lens, 1, -25), "nw_longvigil_reload_close": (vigil_close, 1, -23),
    "nw_kilnmouth_reload_open": (kiln_lid, 1, -23), "nw_kilnmouth_reload_load": (kiln_load, 1, -22), "nw_kilnmouth_reload_close": (kiln_shut, 1, -21),
    "nw_longvigil_charge": (charge_rise, 1, -20), "nw_longvigil_charge_full": (charge_full, 1, -22), "nw_longvigil_charge_release": (charge_release, 1, -23),
    "dive": (dive, 2, -23), "land": (land, 2, -18), "beacon_throw": (beacon_throw, 1, -23), "beacon_land": (beacon_land, 1, -20),
    "warning": (warning, 1, -19), "blast_small": (blast_small, 3, -10.5), "blast_big": (blast_big, 1, -8.5),
    "lantern_shot": (lantern_shot, 3, -22), "hearth_loop": (hearth_loop, 1, -29),
}
PEAK = db(-1.5)

def finish(x, target, loop):
    if not loop:
        k = len(x); x = band(np.pad(x, (0, SR)), 28, None, 2)[:k]   # padded: the filter is circular and would wrap the attack into the tail
        quiet = np.nonzero(np.abs(x) > np.abs(x).max() * db(-62))[0]; x = x[:min(len(x), quiet[-1] + n_of(.02))]
        a, b = 24, min(n_of(.03), len(x) // 4); x[:a] *= np.linspace(0, 1, a); x[-b:] *= np.linspace(1, 0, b) ** 2
    else: x = x - x.mean()
    x = x * db(target) / loud(x)
    knee = PEAK * .7; m = np.abs(x)                                      # soft knee: only the first peak of a shot reaches it
    return np.where(m > knee, np.sign(x) * (knee + (PEAK - knee) * np.tanh((m - knee) / (PEAK - knee))), x)

def write(name, x):
    d = np.round(x * 32767).astype("<i2")
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(d.tobytes())

def files(name): v = SOUNDS[name][1]; return [name] if v == 1 else [f"{name}_{k + 1}" for k in range(v)]

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for name in sys.argv[1:] or SOUNDS:
        make, _, target = SOUNDS[name]
        for f in files(name):
            R = np.random.default_rng(zlib.crc32(f.encode())); write(f, finish(make(), target, name.endswith("_loop")))
    print(len(list(OUT.glob("*.wav"))), "files in", OUT)
