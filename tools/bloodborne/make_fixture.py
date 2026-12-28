"""Build a Bloodborne-layout TEST FIXTURE from the owner's DARK SOULS III install (no Bloodborne data involved).

    tools/.venv/Scripts/python.exe tools/bloodborne/make_fixture.py [--chr c5030] [--ds3-dir DIR]

DARK SOULS III is Bloodborne's direct engine successor and uses the same file formats for everything the importer
reads first: FLVER2 (0x2001x), hk_2014.1.0-r1 Havok packfiles, TAE3, Lua 5.0 AI, FMOD Ex FEV1/FSB4 sound banks,
BND4/DCX_DFLT binders. The fixture puts one DS3 character into the PS4 dump layout so every pipeline step runs on real
data before the owner's Bloodborne dump exists:

    extracted/bloodborne/fixture/FIXTURE00/
        FIXTURE.json                     marker: synthetic, never installable
        sce_sys/param.sfo                synthetic PSF (exercises the SFO reader)
        dvdroot_ps4/chr/<c>.chrbnd.dcx   DS3 model archive, unchanged
        dvdroot_ps4/chr/<c>.anibnd.dcx   DS3 skeleton + hk2014 animations + TAE, unchanged
        dvdroot_ps4/chr/<c>_2.tpf.dcx    the DS3 texbnd's textures re-tiled as PS4 (exercises the deswizzle path)
        dvdroot_ps4/action/script/<c>.hks, script/aicommon.luabnd.dcx, mtd/allmaterialbnd.mtdbnd.dcx
        dvdroot_ps4/sound/sprj_<c>.fev/.fsb   the DS3 FMOD Ex banks under Bloodborne's bank names
        roster.json                      one fixture roster entry (dst c6299, the last id of the reserved block)

What it cannot test: Bloodborne-specific contents (BB TAE event ids, BB param layouts, BB AI goal ids, PS4 audio
codecs, BB FFX effects) and anything at runtime in Nightreign. Files stay in ignored extracted/.
"""
import argparse
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import OUT, nrtool, write_json, write_sfo  # noqa: E402

DS3 = Path("C:/Program Files (x86)/Steam/steamapps/common/DARK SOULS III/Game")
TITLE = "FIXTURE00"
# DS3 c5030 (Nameless King on the King of the Storm) uses the rider textures of c5019.
SHARED_TEXTURES = {"c5030": ["c5019"]}


def build(chr_id, ds3_dir):
    root = OUT / "fixture" / TITLE
    if root.exists():
        shutil.rmtree(root)
    data = root / "dvdroot_ps4"
    raw = OUT / "fixture" / "ds3_raw"
    raw.mkdir(parents=True, exist_ok=True)
    wanted = {f"/chr/{chr_id}.chrbnd.dcx": f"chr/{chr_id}.chrbnd.dcx",
              f"/chr/{chr_id}.anibnd.dcx": f"chr/{chr_id}.anibnd.dcx",
              f"/action/script/{chr_id}.hks": f"action/script/{chr_id}.hks",
              "/script/aicommon.luabnd.dcx": "script/aicommon.luabnd.dcx",
              "/mtd/allmaterialbnd.mtdbnd.dcx": "mtd/allmaterialbnd.mtdbnd.dcx",
              f"/sound/fdp_{chr_id}.fev": f"sound/sprj_{chr_id}.fev",
              f"/sound/fdp_{chr_id}.fsb": f"sound/sprj_{chr_id}.fsb"}
    sources = {}
    for vfs, dst in wanted.items():
        nrtool("game-extract", "DS3", ds3_dir, vfs, raw)
        target = data / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(raw / Path(vfs).name, target)
        sources[dst] = vfs
    # Identification inputs: every map placement file, map AI and English text, plus DS3's params, which DS3 keeps in
    # its encrypted regulation (Data0.bdt) and Bloodborne ships as param/gameparam/gameparam.parambnd.dcx.
    listing = nrtool("game-list", "DS3", ds3_dir, r"^/map/mapstudio/m\d\d_\d\d_00_00\.msb\.dcx$|^/script/m\d\d_\d\d_00_00\.luabnd\.dcx$|^/msg/engus/(item|menu)\w*\.msgbnd\.dcx$")
    for line in listing.splitlines():
        vfs = line.split()[0] if line.startswith("/") else None
        if vfs:
            nrtool("game-extract", "DS3", ds3_dir, vfs, data / Path(vfs).parent.relative_to("/"))
            sources[vfs.lstrip("/")] = vfs
    (data / "param/gameparam").mkdir(parents=True)
    nrtool("ds3-gameparam", ds3_dir / "Data0.bdt", data / "param/gameparam/gameparam.parambnd.dcx")
    sources["param/gameparam/gameparam.parambnd.dcx"] = "Data0.bdt (decrypted DS3 regulation)"
    nrtool("game-extract", "DS3", ds3_dir, f"/chr/{chr_id}.texbnd.dcx", raw)
    nrtool("bb-tpf-synth", raw / f"{chr_id}.texbnd.dcx", data / f"chr/{chr_id}_2.tpf.dcx")
    sources[f"chr/{chr_id}_2.tpf.dcx"] = f"/chr/{chr_id}.texbnd.dcx (re-tiled for PS4)"
    for other in SHARED_TEXTURES.get(chr_id, []):  # the model also uses another character's textures
        nrtool("game-extract", "DS3", ds3_dir, f"/chr/{other}.texbnd.dcx", raw)
        nrtool("bb-tpf-synth", raw / f"{other}.texbnd.dcx", data / f"chr/{other}_2.tpf.dcx")
        sources[f"chr/{other}_2.tpf.dcx"] = f"/chr/{other}.texbnd.dcx (re-tiled for PS4)"
    write_sfo(root / "sce_sys/param.sfo", {"TITLE_ID": TITLE, "APP_VER": "01.09", "VERSION": "01.00", "CATEGORY": "gd",
                                           "TITLE": "Bloodborne import fixture (DARK SOULS III data)"})
    write_json(root / "FIXTURE.json", {"synthetic": True, "installable": False, "source_game": "DARK SOULS III",
                                       "source_dir": str(ds3_dir), "chr": chr_id, "tae_template": "DS3", "param_schema": "DS3", "files": sources})
    write_json(OUT / "fixture/roster.json", {
        "comment": "Fixture roster for tools/bloodborne/test_pipeline.py only (DARK SOULS III data in the Bloodborne layout).",
        "dst_block": [6200, 6299], "source_title_ids": [TITLE], "required_version": "01.09",
        "models": [{"key": "fixture", "id": "fixture.ds3_" + chr_id, "name": f"Fixture {chr_id} (DS3 data)", "priority": 0,
                    "kind": "boss", "size": "large", "source": {"chr": chr_id, "evidence": "fixture"}, "dst": "c6299",
                    "tae_template": "DS3", "identify_name": "King of the Storm", "texture_sources": SHARED_TEXTURES.get(chr_id, []),
                    # Reviewed from the DS3 c5030 clip list (2000-2003 walk set, 5000-5003 turns); DS3 has no MoveParam.
                    "loco": {"idle": 20, "walk": 2000, "back": 2001, "left": 2002, "right": 2003, "death": 11010,
                             "turn": {"left90": 5000, "right90": 5001, "left180": 5002, "right180": 5003}}}]})
    print(f"fixture -> {root}")
    return root


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--chr", default="c5030")
    p.add_argument("--ds3-dir", default=str(DS3))
    a = p.parse_args()
    build(a.chr, Path(a.ds3_dir))


if __name__ == "__main__":
    main()
