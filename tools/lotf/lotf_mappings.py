"""Rebuilds the reflection data (class / struct / enum layouts) of Lords of the Fallen from the exe FILE and
writes extracted/lotf/lotf.usmap for CUE4Parse. UE 5.1 keeps every UCLASS / USTRUCT / UENUM as static
F*Params tables in .rdata (UObjectGlobals.h, UECodeGen_Private). The game is never started."""
import struct, collections
from pathlib import Path
import numpy as np
EXE = Path(r"C:/Program Files (x86)/Steam/steamapps/common/Lords of the Fallen/LOTF2/Binaries/Win64/LOTF2-Win64-Shipping.exe")
OUT = Path(__file__).resolve().parents[2] / "extracted/lotf/lotf.usmap"
b = EXE.read_bytes()
pe = struct.unpack_from("<I", b, 0x3c)[0]; ns = struct.unpack_from("<H", b, pe + 6)[0]; osz = struct.unpack_from("<H", b, pe + 20)[0]
BASE = struct.unpack_from("<Q", b, pe + 48)[0]; S = {}
for i in range(ns):
    o = pe + 24 + osz + i * 40; vs, va, rs, ro = struct.unpack_from("<4I", b, o + 8); S[b[o:o+8].rstrip(b"\0").decode()] = (va + BASE, rs, ro)
SL = list(S.values())
def off(a):
    for va, rs, ro in SL:
        if va <= a < va + rs: return a - va + ro
    return None
TV, TS, TO = S[".text"]; RV, RS, RO = S[".rdata"]
text = lambda a: TV <= a < TV + TS
data = lambda a: RV <= a < RV + RS or S[".data"][0] <= a < S[".data"][0] + S[".data"][1]
q = lambda a, n=1: struct.unpack_from(f"<{n}Q", b, off(a))
def cstr(a):
    o = off(a)
    if o is None or not data(a): return None
    e = b.find(b"\0", o, o + 300)
    if e <= o: return None
    s = b[o:e]
    return s.decode() if all(32 <= c < 127 for c in s) else None
def wstr(a):
    o = off(a)
    if o is None: return None
    r = ""
    while len(r) < 200:
        c = b[o] | b[o+1] << 8; o += 2
        if c == 0: return r
        if not 32 <= c < 127: return None
        r += chr(c)
# ---- functions (.pdata) and every rip-relative lea / call / jmp in .text
pv, ps, po = S[".pdata"]
pd = np.frombuffer(b, "<u4", ps // 12 * 3, po).reshape(-1, 3); starts = np.sort(np.unique(pd[:, 0][pd[:, 0] > 0]).astype(np.int64)) + BASE
def fn(a): return int(starts[np.searchsorted(starts, a, "right") - 1])
T = np.frombuffer(b, "u1", TS, TO)
c0, c1, c2 = T[:-7], T[1:-6], T[2:-5]
idx = np.nonzero(((c0 == 0x48) | (c0 == 0x4C)) & (c1 == 0x8D) & ((c2 & 0xC7) == 5))[0]
disp = sum(T[idx + 3 + k].astype(np.int64) << (8 * k) for k in range(4)); disp = np.where(disp >= 1 << 31, disp - (1 << 32), disp)
lea_to = idx + 7 + disp + TV; lea_at = idx + TV
order = np.argsort(lea_to, kind="stable"); lt, la = lea_to[order], lea_at[order]
def refs(a):
    i, j = np.searchsorted(lt, a), np.searchsorted(lt, a, "right"); return [int(x) for x in la[i:j]]
# ---- property parameter tables
KIND = {32:"Double",0:"Byte",1:"Int8",2:"Int16",3:"Int",4:"Int64",5:"UInt16",6:"UInt32",7:"UInt64",8:"Int",9:"UInt32",10:"Float",11:"Double",12:"Bool",13:"SoftObject",
 14:"WeakObject",15:"LazyObject",16:"SoftObject",17:"Object",18:"Object",19:"Interface",20:"Name",21:"Str",22:"Array",23:"Map",24:"Set",25:"Struct",26:"Delegate",
 27:"Multicast",28:"Multicast",29:"Text",30:"Enum",31:"FieldPath"}
def prop(a):
    o = off(a)
    if o is None or not data(a): return None
    n, rep, pf, gf, of, dim = struct.unpack_from("<QQQIIi", b, o); name = cstr(n)
    k = gf & 0x3F                                                  # 32 = LargeWorldCoordinatesReal (a double); 0x40 = ObjectPtr
    if not name or gf > 0xFF or k not in KIND or not 1 <= dim < 4096: return None
    ex = struct.unpack_from("<Q", b, o + 64)[0]                    # after setter, getter, offset (+pad)
    return name, KIND[k], dim, ex, gf
def props(arr, n):
    if n == 0: return []
    if off(arr) is None: return None
    r = [prop(p) for p in q(arr, n)]
    return None if None in r else r
# ---- find the tables: every 8-aligned lea target that looks like one
enums, structs, classes = {}, {}, {}
for a in np.unique(lt):
    a = int(a)
    if a & 7 or not data(a) or off(a) is None or off(a) + 80 > len(b): continue
    w = q(a, 8)
    if not (text(w[0]) or w[0] == 0): continue
    if text(w[0]) and (w[1] == 0 or text(w[1])) and data(w[2]) and data(w[3]) and data(w[4]) and cstr(w[2]) and cstr(w[3]):
        n = w[5] & 0xFFFFFFFF
        if n < 5000 and off(w[4]):
            ev = q(w[4], n * 2) if n else (); names = [cstr(x) for x in ev[::2]]
            if None not in names: enums[a] = (cstr(w[2]), list(zip(names, ev[1::2])))
            continue
    if text(w[0]) and (w[1] == 0 or text(w[1])) and (w[2] == 0 or text(w[2])) and data(w[3]) and cstr(w[3]) and 0 < w[4] < 1 << 24 and w[5] in (1,2,4,8,16,32,64):
        n = w[7] & 0xFFFFFFFF
        if n < 2000 and (n == 0 or data(w[6])):
            p = props(w[6], n)
            if p is not None: structs[a] = (cstr(w[3]), w[1], p)
            continue
    if text(w[0]) and (w[1] == 0 or cstr(w[1])) and data(w[2]) and not cstr(w[2]) and (w[3] == 0 or data(w[3])) and (w[4] == 0 or data(w[4])) and (w[5] == 0 or data(w[5])) and (w[6] == 0 or data(w[6])):
        nd, nf, npr, ni = struct.unpack_from('<4i', b, off(a) + 56)
        if not (0 <= nd < 64 and 0 <= nf < 5000 and 0 <= npr < 3000 and 0 <= ni < 64): continue
        if (npr == 0) != (w[5] == 0) or (nf == 0) != (w[4] == 0) or (nd == 0) != (w[3] == 0): continue
        p = props(w[5], npr); d = q(w[3], nd) if nd else ()
        if p is not None and all(text(x) for x in d): classes[a] = (w[0], d, p)
print("tables: enums", len(enums), "structs", len(structs), "classes", len(classes))
# ---- which Z_Construct function uses which table; class names from the NoRegister function
def users(t): return {fn(r) for a in t for r in refs(a)}
ZE = {fn(r): v[0] for a, v in enums.items() for r in refs(a)}
ZS = {fn(r): v[0] for a, v in structs.items() for r in refs(a)}
def follow(f, depth=0, seen=None):
    """name = the wide string loaded into rdx for GetPrivateStaticClassBody (rcx = /Script/Package)"""
    seen = seen or set()
    if f in seen or depth > 4 or not text(f): return None
    seen.add(f); o = off(f); i = int(np.searchsorted(starts, f)); end = int(starts[i + 1]) if i < len(starts) - 1 and starts[i] == f else f + 64
    end = min(end, f + 600); code = b[o:o + end - f]; pk = nm = None; calls = []
    for k in range(len(code) - 5):
        if code[k] in (0x48, 0x4C) and code[k+1] == 0x8D and code[k+2] in (0x0D, 0x15) and k + 7 <= len(code):
            s = wstr(f + k + 7 + struct.unpack_from("<i", code, k + 3)[0])
            if s and code[k+2] == 0x0D and s.startswith("/Script/"): pk = s
            elif s and code[k+2] == 0x15 and len(s) > 1: nm = s
        elif code[k] in (0xE8, 0xE9):
            t = f + k + 5 + struct.unpack_from("<i", code, k + 1)[0]
            if text(t): calls.append(t)
        if pk and nm: return pk, nm
    for t in calls[:6]:
        r = follow(t, depth + 1, seen)
        if r: return r
ZC, cname = {}, {}
for a, v in classes.items():
    n = follow(v[0])
    if n:
        cname[a] = n[1]
        for r in refs(a): ZC[fn(r)] = n[1]
print("named classes", len(cname), "of", len(classes))
# ---- assemble
def tree(ps_, i):
    """type of ps_[i]; the inner properties stand right BEFORE their container"""
    name, k, dim, ex, gf = ps_[i]
    if k == "Struct": return ("Struct", ZS.get(ex, "?")), i - 1
    if k == "Byte" and text(ex) and ex in ZE: return ("Enum", ("Byte",), ZE[ex]), i - 1
    if k == "Enum": t, j = tree(ps_, i - 1); return ("Enum", t, ZE.get(ex, "?")), j
    if k in ("Array", "Set"): t, j = tree(ps_, i - 1); return (k, t), j
    if k == "Map":
        key, j = tree(ps_, i - 1); val, j = tree(ps_, j); return ("Map", key, val), j
    return (k,), i - 1
def layout(ps_):
    r = []; i = len(ps_) - 1
    while i >= 0:
        t, j = tree(ps_, i); r.append((ps_[i][0], ps_[i][2], t)); i = j
    return r[::-1]
final = {}
for a, (n, sup, p) in structs.items(): final[n] = (ZS.get(sup), layout(p))
nosup = 0
for a, (f, d, p) in classes.items():
    if a not in cname: continue
    s = ZC.get(d[0]) if d else None; nosup += s is None; final[cname[a]] = (s, layout(p))
print("types", len(final), "classes without a super", nosup)
if __name__ == "__main__":
    names = {}; 
    def N(s): return names.setdefault(s or "None", len(names))
    # EPropertyType order of the .usmap format (16 = AssetObject, unused here)
    PT = dict(Byte=0,Bool=1,Int=2,Float=3,Object=4,Name=5,Delegate=6,Double=7,Array=8,Struct=9,Str=10,Text=11,Interface=12,Multicast=13,WeakObject=14,LazyObject=15,SoftObject=17,
              UInt64=18,UInt32=19,UInt16=20,Int64=21,Int16=22,Int8=23,Map=24,Set=25,Enum=26,FieldPath=27)
    def T_(t):
        r = bytes([PT[t[0]]])
        if t[0] == "Enum": return r + T_(t[1]) + struct.pack("<I", N(t[2]))
        if t[0] == "Struct": return r + struct.pack("<I", N(t[1]))
        return r + b"".join(T_(x) for x in t[1:])
    e = b""; en = {v[0]: v[1] for v in enums.values()}
    for n, vals in en.items(): e += struct.pack("<IH", N(n), len(vals)) + b"".join(struct.pack("<I", N(v[0].split("::")[-1])) for v in vals)
    s = b""
    for n, (sup, l) in final.items():
        s += struct.pack("<II", N(n), N(sup) if sup else 0xFFFFFFFF); k = 0; body = b""
        for pn, dim, t in l: body += struct.pack("<HBI", k, min(dim, 255), N(pn)) + T_(t); k += dim
        s += struct.pack("<HH", k, len(l)) + body
    nb = b"".join(struct.pack("<H", len(x)) + x.encode() for x in names)
    d = struct.pack("<I", len(names)) + nb + struct.pack("<I", len(en)) + e + struct.pack("<I", len(final)) + s
    OUT.write_bytes(struct.pack("<HBiBII", 0x30C4, 3, 0, 0, len(d), len(d)) + d); print(OUT, len(d))
    for n in ("SkeletalMesh", "AnimSequence", "Character"): print(n, final.get(n, (None, []))[0], len(final.get(n, (0, []))[1]), [x[0] for x in final.get(n, (0, []))[1]][:6])
