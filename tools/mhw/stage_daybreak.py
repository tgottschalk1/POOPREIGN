"""Latest staged MHW builds -> stream "mhw" of the Daybreak addon: extracted/daybreak/mhw/{files,root,rows.json}.
Writes nothing live. NpcParam / NpcThinkParam stay as installed (balance streams own them); only draw-mask fields are edited.

    tools/.venv/Scripts/python.exe tools/mhw/stage_daybreak.py em118=c6714-20261223-170929 [...]
    tools/.venv/Scripts/python.exe tools/mhw/stage_daybreak.py --edits [encounters folder]   # after encounters_stream.py ran again

Encounter spawns are NpcParam clones of the INSTALLED rows, so they need the mask edits too: merge this stream after "encounters"."""
import json
from pathlib import Path
import shutil
import sys

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import mhw_roster  # noqa: E402
import mhw_tune  # noqa: E402
from mhw_tree import ROOT  # noqa: E402
import death_mist  # noqa: E402
import validate_roster  # noqa: E402

OUT = ROOT/"extracted/daybreak/mhw"
FALL, FUSE = 96714001, 96714002  # mhw_scale.py: Bazelgeuse's own scale mesh
SCALES = ROOT/"extracted/mhw/fidelity22/package/sfx/sfxbnd_c6714.ffxbnd.dcx"


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


def stage(em, work, rows, edits):
    report = read(work/"build_report.json")
    dst = report["dst"]
    assert report["status"] == "staged" and report["model"] == em and dst == mhw_roster.entry(em)["dst"], work
    source = next((work/"bosses/MHW").glob("*/boss.json")).parent
    errors = validate_roster.controller_errors(source, read(source/"boss.json"))
    if errors:
        raise ValueError((em, errors))
    clips = {c["id"]: c for c in read(source/"animations.json")["animations"]}
    ai = read(source/"ai.json")
    shutil.copytree(source, OUT/"root/bosses/MHW"/source.name, dirs_exist_ok=True)
    for p in (work/"package").rglob("*"):
        if p.is_file():
            t = OUT/"files"/p.relative_to(work/"package")
            t.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, t)
    for r in read(work/"spec.json")["rows"]:
        if r["param"] in ("NpcParam", "NpcThinkParam"):
            masks = {k: v for k, v in r["set"].items() if k.startswith("modelDispMask")}
            if masks:
                edits.append({"param": r["param"], "id": r["id"], "set": masks})
            continue
        if r["param"] == "Bullet" and r["set"].get("sfxId_Bullet") == 646612 and "scale" in r.get("name", "").lower():
            r["set"]["sfxId_Bullet"] = FUSE if "fuse" in r["name"].lower() else FALL
        old = rows.setdefault((r["param"], r["id"]), r)
        assert old == r, (em, r["param"], r["id"])
    if em == "em118":
        shutil.copy2(SCALES, OUT/"files/sfx"/SCALES.name)
    # death mist on the staged binders only
    deaths = {ai["death"], *(read(source/p["config"])["death"] for p in ai.get("phases", []))}
    entries = {}
    for cid in deaths:
        length = max(.5, clips[cid]["duration"])
        end = length-.04
        fade = max(end-death_mist.FADE, length*.55)
        entries[str(cid)] = {"mist": round(max(.1, fade-death_mist.LEAD), 3), "fade": [round(fade, 3), round(end, 3)]}
    config = work/"mist.json"
    config.write_text(json.dumps({"entries": entries}))
    chr_dir = OUT/"files/chr"
    death_mist.nr("flver-death-dummies", chr_dir/f"{dst}.chrbnd.dcx", 16, work/"mist_dummy.json")
    death_mist.nr("tae-death-mist", chr_dir/f"{dst}.anibnd.dcx", death_mist.TEMPLATE, config, work/"mist_tae.json")
    cache = next(p for p in (ROOT/"extracted/mhw/audio").glob(f"em*/{dst}_audio.json"))
    audio = read(cache)
    dest = OUT/"files/audio"/dst
    dest.mkdir(parents=True, exist_ok=True)
    for f in {n for ev in audio["clips"].values() for e in ev for n in e["files"]}:
        shutil.copy2(cache.parent/"wav"/f, dest/f)
    (dest/"audio.json").write_text(json.dumps(audio, indent=1))
    print(em, dst, source.name, work.name, len(clips), "clips", flush=True)


def with_clones(edits, encounters="encounters"):
    base = {e["id"]: e for e in edits if e["param"] == "NpcParam" and "clone_of" not in e}
    f = ROOT/"extracted/daybreak"/encounters/"rows.json"
    clones = [{"param": "NpcParam", "id": r["id"], "clone_of": r["copy_from"], "set": base[r["copy_from"]]["set"]}
              for r in (read(f)["rows"] if f.exists() else []) if r["param"] == "NpcParam" and r["copy_from"] in base]
    return [*base.values(), *(e for e in edits if e["param"] != "NpcParam"), *clones]


def main(args):
    if args[:1] == ["--edits"]:
        j = read(OUT/"rows.json")
        j["edit"] = with_clones(j["edit"], *args[1:2])
        (OUT/"rows.json").write_text(json.dumps(j, indent=1), encoding="utf8")
        print(len(j["edit"]), "edits")
        return
    if OUT.exists():
        shutil.rmtree(OUT)
    rows, edits = {}, []
    for a in args:
        em, build = a.split("=")
        stage(em, ROOT/"extracted/mhw/build"/build, rows, edits)
    if any(a.startswith("em013=") for a in args):
        for r in mhw_tune.speffect_rows():
            rows[r["param"], r["id"]] = r
    (OUT/"rows.json").write_text(json.dumps({"rows": list(rows.values()), "edit": with_clones(edits), "drop": []}, indent=1), encoding="utf8")
    print(len(rows), "rows", len(edits), "edits")


if __name__ == "__main__":
    main(sys.argv[1:])
