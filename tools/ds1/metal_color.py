"""Dark Souls Remastered keeps the colour of metal in the specular map (_s) and leaves the diffuse map black there; Nightreign's C[AMSN] materials
only get the diffuse map, so the Bell Gargoyles' bronze shield, axe and armour and the Armored Tusk's plates were black discs (2026-12-27).
The specular colour is put into the black parts of the diffuse map, block by block: every other block keeps its original bytes.

    tools/.venv/Scripts/python.exe tools/ds1/metal_color.py          # both files, safe to repeat; writes new files (the installed copies share hard links)"""
import io, os, struct, sys
from pathlib import Path
import numpy as np
from PIL import Image
sys.path[:0] = [str(Path(__file__).resolve().parents[1]/"daybreak")]
from chr_common import ROOT, open_binder
from chr_files import aligned_bytes
from soulstruct.containers.tpf import TPF
import etcpak
JOBS = {"mod/chr/c9534_h.texbnd.dcx": ("c3469_1", "c3469_2"), "mod/chr/c9534_l.texbnd.dcx": ("c3469_1", "c3469_2"), "mod/chr/c5350_h.texbnd.dcx": ("c5350", "c5350_shield", "c5350_weapon"), "mod/chr/c5350_l.texbnd.dcx": ("c5350", "c5350_shield", "c5350_weapon"),
        "extracted/daybreak/chr/files/chr/c6908_h.texbnd.dcx": ("c6908", "c6908_shield", "c6908_weapon"), "extracted/daybreak/chr/files/chr/c6908_l.texbnd.dcx": ("c6908", "c6908_shield", "c6908_weapon")}

def pixels(d):
    b = bytearray(d)
    if b[84:88] == b"DX10": x = struct.unpack_from("<I", b, 128)[0]; struct.pack_into("<I", b, 128, {72: 71, 75: 74, 78: 77, 99: 98}.get(x, x))
    return Image.open(io.BytesIO(bytes(b))).convert("RGBA")

def recolour(diffuse, specular, dark, strength):
    head = 148 if diffuse[84:88] == b"DX10" else 128; h, w = struct.unpack_from("<II", diffuse, 12); mips = max(1, struct.unpack_from("<I", diffuse, 28)[0])
    four = diffuse[84:88]; dxgi = struct.unpack_from("<I", diffuse, 128)[0] if head == 148 else None
    seven = dxgi in (98, 99); n = 16 if seven else 8
    if not (seven or four == b"DXT1" or dxgi in (71, 72)): raise SystemExit(f"neither BC1 nor BC7: {four} {dxgi}")
    d = np.asarray(pixels(diffuse)).astype(float)/255; s = np.asarray(pixels(specular).resize((w, h), Image.LANCZOS)).astype(float)/255
    dl, sl = d[..., :3]**2.2, s[..., :3]**2.2
    part = np.clip(1-d[..., :3].max(-1)/dark, 0, 1)*np.clip((s[..., :3].max(-1)-.06)/.10, 0, 1)*(d[..., 3] > .5)      # black in the diffuse map, coloured in the other
    new = Image.fromarray((np.clip(dl+sl*strength*part[..., None], 0, 1)**(1/2.2)*255).astype("u1")); mask = Image.fromarray((part*255).astype("u1")); solid = Image.fromarray(((d[..., 3] > .5)*255).astype("u1"))
    out, at, changed = bytearray(diffuse), head, 0
    for k in range(mips):
        cw, ch = max(1, w >> k), max(1, h >> k); bw, bh = max(1, (cw+3)//4), max(1, (ch+3)//4); size = (bw*4, bh*4)
        img = np.dstack([np.asarray(new.resize(size, Image.BOX)), np.full((bh*4, bw*4), 255, "u1")]); enc = etcpak.compress_bc7(img.tobytes(), *size, None) if seven else etcpak.compress_bc1(img.tobytes(), *size)
        per = lambda m, f: f(np.asarray(m.resize(size, Image.BOX)).reshape(bh, 4, bw, 4), axis=(1, 3)).ravel()
        for i in np.nonzero((per(mask, np.max) > 12) & (per(solid, np.min) > 250))[0]: out[at+i*n:at+i*n+n] = enc[i*n:i*n+n]; changed += k == 0
        at += bw*bh*n
    if at != len(diffuse): raise SystemExit(f"texture size does not fit: {at} {len(diffuse)}")
    return bytes(out), changed/(((w+3)//4)*((h+3)//4))

if __name__ == "__main__":
    for rel, names in JOBS.items():
        p = ROOT/rel; stamp = ROOT/"extracted/ds1_metal"/(p.name+".done")      # a second pass would brighten the dark edges again
        if stamp.exists() and p.exists() and stamp.read_text() == str(p.stat().st_mtime_ns): print(rel, "already done"); continue
        if not p.exists(): print("not there:", rel); continue
        b = open_binder(p); e = next(x for x in b.entries if x.name.lower().endswith(".tpf")); t = TPF.from_bytes(bytes(e.data)); by = {x.stem: x for x in t.textures}; done = []
        for n in names:
            if n not in by: raise SystemExit(f"{rel}: no {n} in {sorted(by)}")
            by[n].data, share = recolour(bytes(by[n].data), bytes(by[n+"_s"].data), *((.35, .16) if n.startswith("c3469") else (.10, .85))); done.append(f"{n} {100*share:.0f} %")
        e.set_uncompressed_data(bytes(t)); tmp = p.with_suffix(".new"); tmp.write_bytes(aligned_bytes(b)); os.replace(tmp, p); stamp.parent.mkdir(parents=True, exist_ok=True); stamp.write_text(str(p.stat().st_mtime_ns)); print(rel, ", ".join(done))
