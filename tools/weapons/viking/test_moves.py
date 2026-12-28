"""Offline checks of the four own movesets in a scratch copy of a stream (the shared one is only read).
    tools/.venv/Scripts/python.exe tools/weapons/viking/test_moves.py <empty scratch folder> [folder with a stream that lacks our sections]"""
import hashlib, json, os, shutil, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent)); import moves as M
W = Path(sys.argv[1]).resolve(); SRC = Path(sys.argv[2]) if len(sys.argv) > 2 else M.ROOT/"extracted/daybreak/weapons/files"; F = W/"stream"; WORK = W/"stream_work"
def section(f, n, out):
    r = subprocess.run([str(M.TOOL), "binder-get", str(f), str(M.TAE+n), str(out)], capture_output=True, text=True); return out.read_bytes() if r.returncode == 0 and out.exists() else None


def main():
    for p in (F, WORK): shutil.rmtree(p, ignore_errors=True)
    W.mkdir(parents=True, exist_ok=True); shutil.copytree(SRC/"chr", F/"chr"); ani = F/"chr/c0000.anibnd.dcx"; tmp = W/"t.tae"; others = [0, 23, 33, 35, 36, 38, 62, 64, 65, 68, 69, 70, 71, 72, 80, 210]
    def snap():
        o = {}
        for n in others: tmp.unlink(missing_ok=True); b = section(ani, n, tmp); o[n] = b and hashlib.sha1(b).hexdigest()
        return o
    def taken():
        tmp.unlink(missing_ok=True); return section(ani, 940, tmp) is not None
    fresh = not taken(); before = snap(); stage = lambda: subprocess.run([sys.executable, str(M.ROOT/"tools/weapons/viking/stage.py")], env={**os.environ, "VK_STREAM": str(F)}, capture_output=True, text=True)
    r = stage(); assert r.returncode == 0, r.stdout[-300:]+r.stderr[-1500:]
    once = [hashlib.sha1((WORK/f"a{s[1]}.tae").read_bytes()).hexdigest() for s in M.SETS.values()]
    assert snap() == before, "another section changed"; print("other sections byte-identical:", sum(v is not None for v in before.values()))
    r = stage(); assert r.returncode == 0, r.stderr[-900:]; assert once == [hashlib.sha1((WORK/f"a{s[1]}.tae").read_bytes()).hexdigest() for s in M.SETS.values()]; print("staging again gives the same")
    man = json.loads((M.MOTIONS/"manifest.json").read_text()); by = {m["id"]: (n, m) for n, m in man.items()}; assert len(by) == len(man) and not any(m["problems"] for m in man.values())
    rows = json.loads((WORK/"rows.json").read_text()); beh = {r["id"]: r["set"] for r in rows if r["param"] == "BehaviorParam_PC"}; atk = {r["id"]: r["set"] for r in rows if r["param"] == "AtkParam_Pc"}
    app = json.loads((WORK/"append.json").read_text()); assert set(app["added"]) == {1000000000+i for i in by}
    for i in (min(by), max(by)): tmp.unlink(missing_ok=True); M.tool(M.TOOL, "binder-get", F/"chr/c0000_a00_hi.anibnd.dcx", 1000000000+i, tmp); assert tmp.read_bytes() == (M.MOTIONS/f"hkx/a000_{i}.hkx").read_bytes()
    print("clips added to the archive:", len(by))
    names = {}
    for w, (base, sec, native, own) in M.SETS.items():
        assert section(ani, sec, tmp) == (WORK/f"a{sec}.tae").read_bytes(); out = WORK/f"check{sec}.json"; M.tool(M.OWN, "dump", tmp, out); A, B = json.loads(out.read_text()), json.loads((WORK/f"a{base}.json").read_text()); left = []
        for a, x in B.items():                        # every native attack of the right hand / both hands is replaced
            if 30000 <= int(a) < 34000 and any(e[0] == 1 for e in x["events"]) and a not in A: left.append(a)
        names[w] = left
        for a, x in A.items():
            n, m = by[x["clip"]]; assert n.startswith(w) and x["loop"] == B[a]["loop"]; H = [e for e in x["events"] if e[0] == 1]; two = int(a) % 10000 >= 2000 if int(a) < 31000 or 32000 <= int(a) < 33000 else int(a) >= 33000
            assert ("_2h" in n) == two or "guard" in n, (w, a, n)
            for e in H: assert 100000000+own*1000+M.i32(e[3], 8) in beh and beh[100000000+own*1000+M.i32(e[3], 8)]["refId"] in atk, (w, a, "hit without a row")
            if m.get("hit") and "air" not in n: assert len(H) == 1 and abs(H[0][1]-m["hit"][0]) < .002 and abs(H[0][2]-m["hit"][1]) < .035, (w, a, H)
            if "_air_l" in n and "loop" not in n or "air_heavy" in n: assert len(H) == 1 and abs(H[0][1]-m["hit"][0]) < .06, (w, a, H[0][1], m["hit"])
            if "light3" in n and w != "stagbreaker": assert not any(e[0] == 0 and M.i32(e[3]) in (4, 115) for e in x["events"]), (w, a)
            assert not any(e[0] == 66 and M.i32(e[3]) in M.GONE for e in x["events"]) and all(e[2] > e[1] >= 0 for e in x["events"]), (w, a)
    print("native attacks not replaced:", names)
    print("all checks passed", "(fresh stream)" if fresh else "(the stream already had our sections)")


if __name__ == "__main__": main()
