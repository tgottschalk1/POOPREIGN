"""Sounds of the strikes (docs/GUNS_V2.md), made from noise and sines with the recipes of tools/nightwatch/audio/synth.py. No samples from any game.
usage: tools/.venv/Scripts/python.exe tools/nightwatch/strikes/synth_strikes.py   -> assets/nightwatch/audio/st_*.wav (48 kHz mono 16-bit)"""
import sys, zlib
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"audio"))
import synth as S  # noqa: E402

def fall(s, f0, f1, rough):
    """something heavy coming down: the tone sinks and swells until the last moment, then stops (the blast follows)"""
    t = S.T(s); u = t/s; f = f0*(f1/f0)**(u**1.4)*(1+.006*np.sin(2*np.pi*23*t)); ph = 2*np.pi*np.cumsum(f)/S.SR
    y = (np.sin(ph)+.35*np.sin(2.01*ph)+.15*np.sin(3.02*ph))*.5
    n = S.noise(s); y = y+rough*(S.band(n, 500, 3200)*u+S.band(n, 90, 500)*u**3*2)
    return y*u**1.8*np.clip((s-t)/.015, 0, 1)
def whistle(): return fall(.52, 1900, 780, .5)
def whistle_big(): return fall(1.5, 1150, 260, .8)
def rumble():
    s = 2.2; y = np.zeros(S.n_of(s)); t = S.T(s)
    S.put(y, S.modes(1.2, 392, S.BRASS, .4), 0, .5); S.put(y, S.modes(1.2, 415.3, S.BRASS, .33), 0, .3)       # the old warning bell, darker
    S.put(y, S.modes(1.2, 311, S.BRASS, .4), .55, .5)
    n = S.noise(s); y += S.band(n, 30, 130)*np.sin(np.pi*np.clip(t/s, 0, 1))**1.2*2.6*(1+.4*np.sin(2*np.pi*5.5*t))
    return S.room(y, 1.1, .3, 1800)
def beam():
    s = 4.0; ring = lambda lo, hi: S.band(S.noise(s), lo, hi); norm = lambda x: x/np.sqrt((x*x).mean()); t = S.T(s)   # all circular: no seam
    y = norm(ring(40, 160))*.6+norm(ring(180, 900))*.4*(1+.3*np.sin(2*np.pi*9*t))+norm(ring(1500, 6500))*.12*(1+.5*np.sin(2*np.pi*13*t))
    for f, a in ((55, .5), (82.5, .3), (110.25, .3), (220.5, .12)): y += a*np.sin(2*np.pi*f*t+.6*np.sin(2*np.pi*.5*t))
    return y
def spike():
    s = 2.6; y = np.zeros(S.n_of(s)); t = S.T(.5)
    S.put(y, S.band(S.noise(.05), 1500, 11000)*S.env(.05, .0003, .008), 0, 1.6)
    S.put(y, np.sin(2*np.pi*np.cumsum(2600*np.exp(-t/.05)+70)/S.SR)*S.env(.5, .0005, .12), 0, 1.3)
    S.put(y, S.sweep(1.2, 110, 27, .12, .35, .002), 0, 2.2); S.put(y, S.band(S.noise(1.6), 60, 1400)*S.env(1.6, .004, .22), 0, 1.5)
    S.put(y, S.modes(1.8, 146, S.IRON, .6), .01, .35)
    return S.room(S.drive(y, 2.6), 1.6, .35, 2600)
def thud():
    y = np.zeros(S.n_of(.9)); S.put(y, S.sweep(.6, 90, 34, .04, .13, .002), 0, 2); S.put(y, S.band(S.noise(.5), 60, 700)*S.env(.5, .002, .07), 0, 1.2)
    S.put(y, S.modes(.8, 118, S.IRON, .3), .004, .6); S.put(y, S.clack(300, 1.8), .01, .5)
    return S.room(y, .6, .22)
def rocket():
    s = .95; y = S.whoosh(s, 380, 1500, .35)[:S.n_of(s)]*1.4; t = S.T(s); y += S.band(S.noise(s), 90, 700)*np.sin(np.pi*t/s)**.8*1.2
    return S.room(y, .8, .22)

SOUNDS = {"st_whistle": (whistle, -20), "st_whistle_big": (whistle_big, -15), "st_rumble": (rumble, -17), "st_beam": (beam, -20), "st_spike": (spike, -8.5), "st_thud": (thud, -14), "st_rocket": (rocket, -19)}
if __name__ == "__main__":
    for name, (make, level) in SOUNDS.items():
        S.R = np.random.default_rng(zlib.crc32(name.encode())); x = S.finish(make(), level, name == "st_beam"); S.write(name, x)
        print(f"{name:15} {len(x)/S.SR:5.2f} s  peak {20*np.log10(np.abs(x).max()):6.1f} dB  loudest 50 ms {20*np.log10(S.loud(x)):6.1f} dB  seam {abs(x[0]-x[-1]):.4f}")
