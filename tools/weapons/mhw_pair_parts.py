"""Pack a two-piece MHW weapon (blade + shield, or two blades) the way Nightreign draws one.

The game draws the second piece of an isDualBlade item from entry 201 ("WP_A_<id>_1.flver") of the item's own part file,
at WepAbsorpPosParam slot 1 (weapon_mhw.PAIRED_ABSORP). The "_l" file is only the low-detail copy of the same two pieces
(ELDEN RING's wp_a_0638 / wp_a_0638_l). Until 2026-12-22 the shield sat in the _l file as entry 200 and never showed.

    tools/.venv/Scripts/python.exe tools/weapons/mhw_pair_parts.py [--install] [model ...]     (default: every two-piece one)
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from soulstruct.containers import Binder
from soulstruct.containers.tpf import TPF

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
PARTS = ROOT / "extracted/mhw/weapons"


def models():
    docs = [json.loads(p.read_text(encoding="utf-8")).get("weapon", {}) for p in (ROOT / "data/weapons").glob("mhw_*.json")]
    docs += json.loads((ROOT / "data/weapons/variants.json").read_text(encoding="utf-8"))["weapons"]
    return sorted(w["model"] for w in docs if w.get("paired_style"))


def pair(model):
    """Main + left piece in both files of a model; a no-op on files that already hold both."""
    base, low = (PARTS / f"wp_a_{model:04d}{s}.partsbnd.dcx" for s in ("", "_l"))
    main, left = ({e.entry_id: e.get_uncompressed_data() for e in Binder.from_path(p).entries} for p in (base, low))
    if 201 in main:
        return False
    a, b = TPF.from_bytes(main[100]), TPF.from_bytes(left[100])
    if {t.stem for t in a.textures} & {t.stem for t in b.textures}:
        raise SystemExit(f"{model}: the two pieces share texture names")
    a.textures = list(a.textures) + list(b.textures)
    name = f"WP_A_{model:04d}"
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        for file, data in (("t.tpf", bytes(a)), ("m.flver", main[200]), ("l.flver", left[200])):
            (tmp / file).write_bytes(data)
        for path, suffix in ((base, ""), (low, "_L")):
            for entry, entry_name, file in ((100, f"{name}{suffix}.tpf", "t.tpf"), (200, f"{name}{suffix}.flver", "m.flver"),
                                            (201, f"{name}_1{suffix}.flver", "l.flver")):
                r = subprocess.run([str(TOOL), "binder-set", str(path), str(entry), entry_name, str(tmp / file)],
                                   capture_output=True, text=True, cwd=ROOT)
                if r.returncode:
                    raise SystemExit(f"{model}: {(r.stdout + r.stderr)[-800:]}")
    return True


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--install"]
    if "--install" in sys.argv and "nightreign.exe" in subprocess.check_output(["tasklist"], text=True).lower():
        raise SystemExit("Close Nightreign first")
    for m in [int(a) for a in args] or models():
        done = pair(m)
        if "--install" in sys.argv:
            for s in ("", "_l"):
                shutil.copy2(PARTS / f"wp_a_{m:04d}{s}.partsbnd.dcx", ROOT / "mod/parts" / f"wp_a_{m:04d}{s}.partsbnd.dcx")
        print(m, "packed" if done else "already packed", flush=True)
