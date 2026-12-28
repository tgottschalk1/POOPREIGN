"""Our own small effect textures for the Nightwatch guns and call-ins -> data/nightwatch/*.etdi (b"ETDI", u32 w, u32 h, RGBA8)."""
import struct
from pathlib import Path
import numpy as np
OUT = Path(__file__).resolve().parents[3]/"data/nightwatch"; N = 128
y, x = (np.mgrid[0:N, 0:N]+.5)/N*2-1; r = np.hypot(x, y); rng = np.random.default_rng(7)

def noise(n):   # smooth value noise, tileable
    g = rng.random((n, n)); g = np.pad(g, (0, 1), mode="wrap"); t = np.arange(N)/N*n; i = t.astype(int); f = t-i; f = f*f*(3-2*f)
    a = g[i][:, i]; b = g[i][:, i+1]; c = g[i+1][:, i]; d = g[i+1][:, i+1]; fx, fy = f[None, :], f[:, None]
    return (a*(1-fx)+b*fx)*(1-fy)+(c*(1-fx)+d*fx)*fy

def save(name, alpha, rgb=None):
    im = np.full((N, N, 4), 255, np.uint8); im[..., 3] = np.clip(alpha*255, 0, 255)
    if rgb is not None: im[..., :3] = np.clip(rgb*255, 0, 255)[..., None]
    (OUT/f"{name}.etdi").write_bytes(b"ETDI"+struct.pack("<II", N, N)+im.tobytes())

OUT.mkdir(parents=True, exist_ok=True); edge = np.clip(1-r, 0, 1)
save("glow", edge**4*.85+edge**12*.15)   # blended in linear light: a softer curve shows its rim
fog = noise(4)*.5+noise(8)*.3+noise(16)*.2
save("puff", np.clip((np.clip(1.05-r, 0, 1)*1.9)*(fog*1.7-.35), 0, 1)*np.clip(edge*4, 0, 1), .62+.38*fog)
save("ring", np.exp(-((r-.86)/.045)**2)+.10*np.clip((r-.45)/.41, 0, 1)**3*(r < .86))
save("streak", np.clip(1-np.abs(x), 0, 1)**2*np.clip(1-np.abs(y), 0, 1)**.6)
print(*(p.name for p in OUT.iterdir()))
