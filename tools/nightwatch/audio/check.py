"""Checks assets/nightwatch/audio and data/nightwatch_fx.json; --sheets DIR draws waveform + spectrogram pages. Exit 1 on failure.
--v2: assets/nightwatch/audio_v2 (synth2.py) and data/guns_v2/nightwatch_fx.json; also how different the guns' shots are from each other."""
import json, sys, wave
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).parent)); import synth
V2 = "--v2" in sys.argv
if V2: import synth2; synth.OUT, synth.SOUNDS, synth.files = synth2.OUT, synth2.SOUNDS, synth2.files
ROOT = synth.OUT.parents[2]; bad = []; rows = []
L = lambda v: 20 * np.log10(max(v, 1e-9))
def load(p):
    with wave.open(str(p)) as w:
        if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, 48000): bad.append(f"{p.name}: format")
        return np.frombuffer(w.readframes(w.getnframes()), "<i2") / 32768
fx = json.loads((Path(sys.argv[sys.argv.index("--fx") + 1]) if "--fx" in sys.argv else ROOT / ("data/guns_v2/nightwatch_fx.json" if V2 else "data/nightwatch_fx.json")).read_text(encoding="utf8")); data = {}
for name, (_, _, target) in synth.SOUNDS.items():
    group = []
    for f in synth.files(name):
        p = synth.OUT / f"{f}.wav"
        if not p.exists(): bad.append(f"{f}: missing"); continue
        x = data[f] = load(p); loop = name.endswith("_loop"); group.append(x)
        pk, rms, l50, dc, s = L(np.abs(x).max()), L(np.sqrt((x * x).mean())), L(synth.loud(x)), abs(x.mean()), len(x) / 48000
        lead = np.argmax(np.abs(x) > np.abs(x).max() * .1) / 48; note = ""
        if pk > -1: bad.append(f"{f}: peak {pk:.1f}")
        if (np.abs(x) > .999).any(): bad.append(f"{f}: clipped samples")
        if dc > .001: bad.append(f"{f}: DC {dc:.4f}")
        if l50 < -40: bad.append(f"{f}: near silent")
        if abs(l50 - target) > 1.5: bad.append(f"{f}: loudest 50 ms {l50:.1f}, wanted {target}")
        if not .05 < s < 6.5: bad.append(f"{f}: length {s:.2f}")
        if name.endswith("_shot") and lead > 5: bad.append(f"{f}: starts {lead:.1f} ms late")
        if not loop and max(abs(x[0]), np.abs(x[-48:]).max()) > .003: bad.append(f"{f}: end or start clicks")
        q = synth.loud(x[-2880:], .02); before = synth.loud(x[-5760:-2880], .02)
        if not loop and q > 1.6 * before and q > 3e-4: bad.append(f"{f}: level rises at the very end")
        if loop:
            jump = abs(x[0] - x[-1]); step = np.percentile(np.abs(np.diff(x)), 99); k = 4800
            a, b = L(np.sqrt((x[:k] ** 2).mean())), L(np.sqrt((x[-k:] ** 2).mean())); note = f"seam {jump:.5f} vs p99 step {step:.5f}, level {a:.1f}/{b:.1f}"
            if jump > step: bad.append(f"{f}: loop seam {jump:.4f} > {step:.4f}")
            if abs(a - b) > 6: bad.append(f"{f}: loop level step")
        rows.append((f, s, pk, rms, l50, dc, lead, note))
    for a in range(len(group)):
        for b in range(a):
            n = min(len(group[a]), len(group[b])); c = np.corrcoef(group[a][:n], group[b][:n])[0, 1]
            if c > .995: bad.append(f"{name}: variations {b + 1} and {a + 1} are the same ({c:.3f})")
for k, v in fx.get("sounds", {}).items():
    if not (synth.OUT / Path(v).name).exists() or not v.startswith("audio/nightwatch/"): bad.append(f"json {k}: {v}")
listed = {Path(v).stem for v in fx.get("sounds", {}).values()}
for f in data:
    if f not in listed: bad.append(f"{f}: not in the json")
bank = set(json.loads((ROOT / "extracted/lotf/common_fxr.json").read_text()))
for k, v in fx.get("fx", {}).items():
    if v not in bank: bad.append(f"fx {k}: {v} is not in the always-loaded bank")
if V2:   # shots: third-octave spectra and decay; the nearest pair must still be clearly apart
    def look(x):
        S = np.abs(np.fft.rfft(x[:28800], 32768)) ** 2; fr = np.fft.rfftfreq(32768, 1 / 48000); e = np.geomspace(40, 16000, 27); b = np.array([10 * np.log10(S[(fr >= a) & (fr < c)].sum() + 1e-9) for a, c in zip(e, e[1:])])
        c = np.cumsum(x * x); return np.r_[b - b.max(), 30 * np.log10(np.searchsorted(c, .9 * c[-1]) / 48), 1.5 * L(synth.loud(x))]
    keys = [n[:-5] for n in synth.SOUNDS if n.endswith("_shot") and n[:3] in ("nw_", "ar_")]; F = {k: np.mean([look(data[f]) for f in synth.files(k + "_shot") if f in data], 0) for k in keys}
    near = sorted((float(np.sqrt(((F[a] - F[b]) ** 2).mean())), a, b) for i, a in enumerate(keys) for b in keys[:i]); own = max(float(np.sqrt(((look(data[f]) - F[k]) ** 2).mean())) for k in keys for f in synth.files(k + "_shot") if f in data)
    print("closest shots:", "; ".join(f"{a} / {b} {d:.1f} dB" for d, a, b in near[:5]), f"(variations of one gun: {own:.1f} at most)")
    if near[0][0] < 2.5: bad.append(f"{near[0][1]} and {near[0][2]} sound alike")
print(f"{'file':32}{'s':>6}{'peak':>7}{'rms':>7}{'50ms':>7}{'DC':>9}{'lead ms':>8}")
for r in rows: print(f"{r[0]:32}{r[1]:6.2f}{r[2]:7.1f}{r[3]:7.1f}{r[4]:7.1f}{r[5]:9.5f}{r[6]:8.1f}  {r[7]}")
print(f"{len(rows)} files, {sum(r[1] for r in rows):.1f} s, {len(fx.get('fx', {}))} effects"); print("\n".join("FAIL " + b for b in bad) or "ALL OK")

if "--sheets" in sys.argv:
    from PIL import Image, ImageDraw
    out = Path(sys.argv[sys.argv.index("--sheets") + 1]); out.mkdir(parents=True, exist_ok=True); names = list(data); W, H = 390, 210
    ramp = np.array([[8, 8, 20], [60, 25, 90], [180, 60, 70], [250, 160, 60], [255, 250, 210]], float)
    for pg in range(0, len(names), 16):
        im = Image.new("RGB", (4 * W, 4 * H), (18, 18, 24)); d = ImageDraw.Draw(im)
        for i, f in enumerate(names[pg:pg + 16]):
            x = data[f]; ox, oy = i % 4 * W, i // 4 * H; w = W - 10; d.text((ox + 5, oy + 2), f"{f}  {len(x) / 48000:.2f}s", (255, 255, 255))
            for c, seg in enumerate(np.array_split(x, w)):
                if len(seg): d.line([(ox + 5 + c, oy + 42 - seg.max() * 26), (ox + 5 + c, oy + 42 - seg.min() * 26)], (255, 176, 64))
            hop = max(1, len(x) // w); pad = np.pad(x, 1024); S = np.array([np.abs(np.fft.rfft(pad[k * hop:k * hop + 2048] * np.hanning(2048))) for k in range(w)]).T
            fr = np.geomspace(30, 20000, 130)[::-1]; S = 20 * np.log10(S[np.clip((fr / 23.44).astype(int), 0, 1024)] + 1e-6)
            u = np.clip((S - S.max() + 75) / 75, 0, 1) * 4; q = np.minimum(u.astype(int), 3); g = (u - q)[..., None]
            im.paste(Image.fromarray((ramp[q] * (1 - g) + ramp[q + 1] * g).astype("uint8")), (ox + 5, oy + 74))
        im.save(out / f"sheet{pg // 16 + 1}.png")
sys.exit(bool(bad))
