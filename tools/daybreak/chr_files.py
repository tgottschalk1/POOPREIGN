"""chr stream, part 2: the renumbered character files (chr, sfx, audio, vfx)."""
import json, os, re, shutil, subprocess
from concurrent.futures import ThreadPoolExecutor
from chr_common import *  # noqa: F401,F403
from binder_layout import aligned_bytes
TOOL = ROOT/"tools/NrTool/bin/out/NrTool.exe"
FILES = OUT/"files"


def link(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists(): dst.unlink()
    try: os.link(src, dst)
    except OSError: shutil.copy2(src, dst)


def move_chr(a, b):
    work = OUT/"work"/b
    if work.exists(): shutil.rmtree(work)
    r = subprocess.run([str(TOOL), "relocate-owned-chr", str(OURS/"chr"), a, b, str(work)], capture_output=True, text=True, cwd=ROOT)
    if r.returncode: raise RuntimeError(f"{a}: {(r.stdout+r.stderr)[-1500:]}")
    # NrTool leaves the FLVER's material labels; the cloth file names the same meshes and was renamed, so they follow
    q = work/f"{b}.chrbnd.dcx"; d = open_binder(q); n = 0
    for e in d.entries:
        if not e.name.endswith(".flver"): continue
        x = bytes(e.data); y = x.replace(a.encode("utf-16le"), b.encode("utf-16le"))
        if x != y: e.set_uncompressed_data(y); n += 1
    if n: q.write_bytes(aligned_bytes(d))
    (FILES/"chr").mkdir(parents=True, exist_ok=True)
    for p in work.glob("*.dcx"): p.replace(FILES/"chr"/p.name)


def move_rest(a, b):
    n = []
    p = OURS/f"sfx/sfxbnd_{a}.ffxbnd.dcx"
    if p.exists(): link(p, FILES/f"sfx/sfxbnd_{b}.ffxbnd.dcx"); n.append("sfx")       # nothing inside names the character (verified)
    if (OURS/f"action/script/{a}.hks").exists(): raise SystemExit(f"{a} has an action script: not handled")
    for kind in ("audio", "vfx"):                                                          # the DLL's own folders, by model
        d = OURS/kind/a
        if not d.is_dir(): continue
        for f in d.rglob("*"):
            if not f.is_file(): continue
            t = FILES/kind/b/f.relative_to(d)
            if f.name == "audio.json":
                j = json.loads(f.read_text(encoding="utf8"))
                if j.get("model") == a: j["model"] = b
                t.parent.mkdir(parents=True, exist_ok=True); t.unlink(missing_ok=True); t.write_text(json.dumps(j, ensure_ascii=False), encoding="utf8")
            else: link(f, t)
        n.append(kind)
    return n


def build(models):
    for d in ("chr", "audio", "vfx", "sfx"):
        for p in (FILES/d).glob("*c69[0-9][0-9]*") if (FILES/d).exists() else []: shutil.rmtree(p) if p.is_dir() else p.unlink()
    with ThreadPoolExecutor(4) as ex: list(ex.map(lambda x: move_chr(*x), models.items()))
    print("characters", len(models), "extra", dict(collections.Counter(k for a, b in models.items() for k in move_rest(a, b))))


def strings(raw, a, b):
    """Every readable UTF-16 string of a model (node, material, material file, texture names), with the number moved."""
    return sorted({m.decode("utf-16le").replace(a, b) for m in re.findall(rb"(?:[\x20-\x7e]\0){5,}", raw) if b"." in m or b"_" in m})


def verify(models):
    import hashlib
    from soulstruct.containers.tpf import TPF
    bad, notes = [], []
    pat = re.compile(rb"c(\d{4})"); wide = re.compile(rb"c\0(?:\d\0){4}")
    old = set(models); taken = {m for r in (DB, GAME) for p in r.rglob("*") if p.is_file() for m in re.findall(r"c69\d\d", p.name)}
    if taken & set(models.values()): bad.append(f"numbers used elsewhere: {taken}")
    for a, b in models.items():
        src = sorted((OURS/"chr").glob(a+"*.dcx")); names = {p.name.replace(a, b) for p in src}
        got = {p.name for p in (FILES/"chr").glob(b+"*")}
        if names != got: bad.append(f"{b}: files {names ^ got}")
        for p in src:
            q = FILES/"chr"/p.name.replace(a, b); x, y = open_binder(p).entries, open_binder(q).entries
            if [(e.entry_id, e.name.replace(a, b)) for e in x] != [(e.entry_id, e.name) for e in y]: bad.append(f"{q.name}: entries differ")
            for e, f in zip(x, y):
                d, g = bytes(e.data), bytes(f.data)
                if f.path.count(a): bad.append(f"{q.name}/{f.name}: path")
                if not f.name.endswith((".flver", ".tpf")):
                    if d.replace(a.encode(), b.encode()).replace(a.encode("utf-16le"), b.encode("utf-16le")) != g: bad.append(f"{q.name}/{f.name}: bytes")
                elif f.name.endswith(".tpf"):
                    s, t = TPF.from_bytes(d).textures, TPF.from_bytes(g).textures
                    if [(i.stem.replace(a, b), bytes(i.data)) for i in s] != [(i.stem, bytes(i.data)) for i in t]: bad.append(f"{q.name}/{f.name}: textures")
                elif strings(d, a, b) != strings(g, a, b): bad.append(f"{q.name}/{f.name}: names differ beyond the number")
                elif abs(len(d)-len(g)) > 4096: notes.append(f"{f.name}: size {len(d)} -> {len(g)}")
                left = {("c"+m.decode()) for m in pat.findall(g)} | {m.replace(b"\0", b"").decode() for m in wide.findall(g)}
                if a in left: bad.append(f"{q.name}/{f.name}: still names {a}")
                if (left & old) and not f.name.endswith((".hkx", ".tpf")): notes.append(f"{q.name}/{f.name} names {sorted(left & old)}")
        s = FILES/f"sfx/sfxbnd_{b}.ffxbnd.dcx"
        if s.exists():
            for e in open_binder(s).entries:
                if a.encode() in bytes(e.data) or a.encode("utf-16le") in bytes(e.data) or a in e.path: bad.append(f"{s.name}/{e.name} names {a}")
        j = FILES/f"audio/{b}/audio.json"
        if j.exists():
            d = json.loads(j.read_text(encoding="utf8")); want = {f for ev in d["clips"].values() for x in ev for f in x["files"]}
            miss = [f for f in want if not (j.parent/f).exists()]
            if miss: bad.append(f"audio {b}: {len(miss)} files missing")
    return bad, notes
