"""Extract the owner's own DARK SOULS II effect sources (and the native template binders) for tools/ds2/ds2_vfx.py.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_fx_extract.py [--refresh]

ds2_vfx.py has always documented these inputs; nothing ever created them, so every DS2 build skipped all of its
effects ("not in the DS2 effect binders") while still reporting status "ok". This is the missing bootstrap. It is
idempotent: each output directory keeps a source.json stamp of the (name, size) of the binders it came from, and the
work is redone only when a source changed or --refresh is given.

DARK SOULS II keeps its BASE effects as loose files under <Game>/sfx (they are not inside GameDataEbl):

    sfx/sfx9999.ffxbnd.dcx          1776 DLsE definitions        -> extracted/ds2/fx_dlse
    sfx/sfx9999_Append.ffxbnd.dcx    349 overriding definitions  -> extracted/ds2/fx_dlse_append
    sfx/sfx9999res.ffxbnd            206 textures (TPF -> DDS)   -> extracted/ds2/fx_tex

The DLC effects (ids 8xxx: Sunken / Iron / Ivory King) are in the archive, each with its own resource binder; only
the Ivory King one actually carries textures, which is why ds2_vfx.TEXTURE_DIRS names fx_tex and fx_tex_5037:

    /sfx/sfx<n>.ffxbnd.dcx (+ _append)  -> extracted/ds2/fx_dlse_<n>     n = 5035, 5036, 5037
    /sfx/sfx<n>res.ffxbnd  (+ _append)  -> extracted/ds2/fx_tex_<n>      (5035 / 5036 are empty 64-byte binders)

The native Nightreign side of the pipeline (the FFX binder template and the collision source) is resolved the same
way, so a clean checkout no longer depends on an old build directory:

    /sfx/sfxbnd_c7500.ffxbnd.dcx         -> extracted/ds2/native_vfx/template_binder
    /sfx/sfxbnd_commoneffects.ffxbnd.dcx -> extracted/ds2/native_vfx/source_binder

Every output is under the ignored extracted/ tree; no source asset is copied into the repository.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import DS2, OUT, ROOT, fetch, nrtool, read_json, write_json  # noqa: E402

LOOSE = DS2 / "sfx"                       # the base binders are loose next to the executable, not in the archive
DLC = (5035, 5036, 5037)
# Where ds2_vfx / dlse look. Keep the names: dlse.XML_DIRS reads fx_dlse_append first (it overrides), then fx_dlse,
# then the DLC directories; ds2_vfx.TEXTURE_DIRS reads fx_tex then fx_tex_5037.
EFFECTS = {"fx_dlse": [LOOSE / "sfx9999.ffxbnd.dcx"], "fx_dlse_append": [LOOSE / "sfx9999_Append.ffxbnd.dcx"],
           **{f"fx_dlse_{n}": [f"/sfx/sfx{n}.ffxbnd.dcx", f"/sfx/sfx{n}_append.ffxbnd.dcx"] for n in DLC}}
TEXTURES = {"fx_tex": [LOOSE / "sfx9999res.ffxbnd", LOOSE / "sfx9999res_Append.ffxbnd"],
            **{f"fx_tex_{n}": [f"/sfx/sfx{n}res.ffxbnd", f"/sfx/sfx{n}res_append.ffxbnd"] for n in DLC}}
NATIVE = {"template_binder": "/sfx/sfxbnd_c7500.ffxbnd.dcx", "source_binder": "/sfx/sfxbnd_commoneffects.ffxbnd.dcx"}
NATIVE_DIR = OUT / "native_vfx"


def resolve(source):
    """A configured source -> an existing local path. str = a Nightreign/DS2 archive path (cached in the mirror)."""
    if isinstance(source, str):
        return fetch(source)
    if not source.exists():
        raise FileNotFoundError(f"{source} missing: DARK SOULS II (Scholar of the First Sin) must be installed "
                                "(set DS2_GAME_DIR if it is not in the default Steam folder)")
    return source


def stamp(paths):
    return [{"name": p.name, "bytes": p.stat().st_size} for p in paths]


def current(out, paths):
    """True when `out` was already built from exactly these sources."""
    marker = out / "source.json"
    return marker.exists() and read_json(marker).get("sources") == stamp(paths)


def extract_effects(name, sources, refresh):
    out = OUT / name
    paths = [resolve(s) for s in sources]
    if not refresh and current(out, paths):
        return {"dir": name, "effects": len(list(out.glob("*.xml"))), "reused": True}
    for path in paths:                     # later binders override earlier ones (the _append binders are overrides)
        nrtool("ffx-dlse", path, out, "all", log=out / f"ffx-dlse-{path.name}.log")
    count = len(list(out.glob("*.xml")))
    write_json(out / "source.json", {"sources": stamp(paths), "effects": count, "tool": "NrTool ffx-dlse"})
    return {"dir": name, "effects": count, "reused": False}


def extract_textures(name, sources, refresh):
    out = OUT / name
    paths = [resolve(s) for s in sources]
    if not refresh and current(out, paths):
        return {"dir": name, "textures": len(list(out.glob("s*.dds"))), "reused": True}
    for path in paths:
        nrtool("bb-tpf", out, path, log=out / f"bb-tpf-{path.name}.log")
    count = len(list(out.glob("s*.dds")))
    write_json(out / "source.json", {"sources": stamp(paths), "textures": count, "tool": "NrTool bb-tpf"})
    return {"dir": name, "textures": count, "reused": False}


def native_binders(refresh=False):
    """{role: path} of the native Nightreign FFX binders, cached under extracted/ds2/native_vfx."""
    out = {}
    for role, vfs in NATIVE.items():
        target = NATIVE_DIR / role / Path(vfs).name
        if refresh or not target.exists():
            nrtool("extract", vfs, target.parent)
        if not target.exists():
            raise FileNotFoundError(f"{vfs} is not in the Nightreign archive; the DS2 effect binder cannot be packed")
        out[role] = target
    return out


def ensure(refresh=False):
    """Create every DS2 effect prerequisite; returns a report with the ACTUAL counts, zeros included."""
    report = {"effects": [extract_effects(n, s, refresh) for n, s in EFFECTS.items()],
              "textures": [extract_textures(n, s, refresh) for n, s in TEXTURES.items()],
              "native": {k: str(v.relative_to(ROOT)) for k, v in native_binders(refresh).items()}}
    report["total_effects"] = sum(e["effects"] for e in report["effects"])
    report["total_textures"] = sum(t["textures"] for t in report["textures"])
    if not report["total_effects"]:
        raise RuntimeError("no DS2 effect definitions were extracted; tools/ds2/ds2_vfx.py cannot convert anything")
    write_json(OUT / "fx_sources.json", report)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--refresh", action="store_true", help="re-extract even when the source binders are unchanged")
    print(json.dumps(ensure(p.parse_args().refresh), indent=1))
