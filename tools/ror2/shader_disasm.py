"""Disassemble a RoR2 material's D3D11 shader variant (all passes or one) and list its property bindings.

Usage: tools/.venv/Scripts/python.exe tools/ror2/shader_disasm.py <material> [pass index]. Writes extracted/ror2/shaders/<mat>_p<pass>_<prog>.asm.
Binding dump: every material-property-like string (_Name) in the variant blob, with the 4 ints after it
(Unity's serialized VectorParam / TextureParam: nameIndex, index (byte offset or slot), arraySize/sampler, type ...).
"""
import ctypes, re, struct, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ror2_vfx import Loader
import lz4.block

OUT = Path(__file__).resolve().parents[2] / "extracted" / "ror2" / "shaders"  # local only (source-game shader code)
d3d = ctypes.WinDLL("d3dcompiler_47.dll")
GLOBAL = {"STEREO_INSTANCING_ON", "UNITY_SINGLE_PASS_STEREO", "STEREO_MULTIVIEW_ON", "STEREO_CUBEMAP_RENDER_ON", "SOFTPARTICLES_ON",
          "INSTANCING_ON", "DIRECTIONAL", "LIGHTPROBE_SH", "FOG_LINEAR", "FOG_EXP", "FOG_EXP2", "POINT", "SPOT", "SKYBOX_ONLY"}


def disasm(dxbc):
    blobp = ctypes.c_void_p()
    hr = d3d.D3DDisassemble(ctypes.c_char_p(dxbc), ctypes.c_size_t(len(dxbc)), 0, None, ctypes.byref(blobp))
    if hr != 0:
        return ""
    vt = ctypes.cast(blobp, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    getptr = ctypes.WINFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p)(vt[3])
    getsize = ctypes.WINFUNCTYPE(ctypes.c_size_t, ctypes.c_void_p)(vt[4])
    return ctypes.string_at(getptr(blobp), getsize(blobp)).decode("ascii", "replace").replace(chr(0), "")




def bindings(seg, end):
    out = []
    tail = seg[end:]
    for m in re.finditer(rb"(?<=[\x00-\x40])(_[A-Za-z][A-Za-z0-9_]{1,40}|unity_[A-Za-z0-9_]+)", tail):
        s = m.start()
        ln = struct.unpack_from("<I", tail, s - 4)[0] if s >= 4 else -1
        if ln != len(m.group(1)):
            continue
        p = (m.end() + 3) & ~3
        vals = struct.unpack_from("<5i", tail, p) if p + 20 <= len(tail) else ()
        out.append((m.group(1).decode(), vals))
    return out


def main(matname, only_pass=None):
    loader = Loader()
    mat = loader.material(matname)
    mt = mat.read_typetree()
    kws = mt.get("m_ShaderKeywords") or mt.get("m_ValidKeywords") or []
    if isinstance(kws, str):
        kws = kws.split()
    want = set(kws)
    sh = loader.deref(mat, mt["m_Shader"])
    t = sh.read_typetree()
    parsed = t["m_ParsedForm"]
    names = parsed.get("m_KeywordNames") or []
    blob = bytes(t["compressedBlob"])
    offs, clens, dlens = t["offsets"][0], t["compressedLengths"][0], t["decompressedLengths"][0]
    offs = offs if isinstance(offs, list) else [offs]
    clens = clens if isinstance(clens, list) else [clens]
    dlens = dlens if isinstance(dlens, list) else [dlens]
    chunks = [lz4.block.decompress(blob[o:o + c], uncompressed_size=d) for o, c, d in zip(offs, clens, dlens)]
    raw = chunks[0]
    count = struct.unpack_from("<I", raw, 0)[0]
    entries = []
    for i in range(count):
        o, ln, sg = struct.unpack_from("<III", raw, 4 + 12 * i)
        entries.append((o, ln, sg))
    print("material", matname, "shader", parsed.get("m_Name"), "keywords", sorted(want))
    for pi, p in enumerate(parsed["m_SubShaders"][0]["m_Passes"]):
        if only_pass is not None and pi != only_pass:
            continue
        tags = p.get("m_Tags", {}).get("tags", [])
        print("pass", pi, p.get("m_Name") or p.get("m_State", {}).get("m_Name"), tags)
        for kind, stage in (("progVertex", "vs_"), ("progFragment", "ps_")):
            best = None
            for group in p[kind]["m_PlayerSubPrograms"]:
                for s in group:
                    ks = {names[i] for i in s.get("m_KeywordIndices", []) if i < len(names)}
                    if not (ks - GLOBAL) <= (want | {"DIRECTIONAL"}):
                        continue
                    score = len((ks - GLOBAL) & want) * 10 - len(ks & GLOBAL)
                    if best is None or score > best[0]:
                        best = (score, s, ks)
            if not best:
                print(" ", kind, "no variant")
                continue
            _, s, ks = best
            off, ln, sg = entries[s["m_BlobIndex"]]
            seg = chunks[sg][off:off + ln] if sg < len(chunks) else raw[off:off + ln]
            for m in re.finditer(b"DXBC", seg):
                size = struct.unpack_from("<I", seg, m.start() + 24)[0]
                text = disasm(seg[m.start():m.start() + size])
                if stage in text:
                    stem = f"{matname}_p{pi}_{kind}"
                    (OUT / f"{stem}.asm").write_text(text)
                    print(" ", kind, sorted(ks), "->", stem + ".asm")
                    if kind == "progFragment":
                        for n, v in bindings(seg, 0):
                            print("    ", n, v)
                    break


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None)
