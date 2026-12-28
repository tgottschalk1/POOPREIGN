"""Convert a DS3 effect-model animation binder to native Havok, retaining its rig and clips."""
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bloodborne"))
import bb_anim_export
from soulstruct.containers import Binder


def convert(source, template, destination_id, work, tool, wanted):
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    normalized = work / "source.anibnd"
    shutil.copy2(source, normalized)
    for entry in Binder.from_path(source).entries:
        name = entry.name.replace("\\", "/").split("/")[-1].split("_", 1)[-1]
        path = work / name
        path.write_bytes(entry.data)
        tool("binder-set", normalized, entry.entry_id, name, path)
    exported = work / "export"
    report = bb_anim_export.export(normalized, exported, ("pc",))
    report["clips"] = [c for c in report["clips"] if c["anim_id"] in wanted]
    if any(c["status"] != "ok" for c in report["clips"]) or {c["anim_id"] for c in report["clips"]} != set(wanted):
        raise ValueError(f"{source}: effect animation export incomplete")
    name = f"s{destination_id:05d}"
    donor = Binder.from_path(template)
    native_skeleton = work / "template.hkx"
    native_skeleton.write_bytes(next(e.data for e in donor.entries if e.entry_id == 1000000))
    tool("nr-skeleton", native_skeleton, exported / "skeleton.json", name, work / "skeleton.hkx")
    tool("nr-anims", exported / "clips", name, work / "clips")
    output = work / f"{name}.anibnd"
    shutil.copy2(template, output)
    tool("binder-remove", output, *[e.entry_id for e in donor.entries if e.entry_id >= 1000000000])
    tool("binder-set", output, 1000000, f"{name}_skeleton.hkx", work / "skeleton.hkx")
    for clip in report["clips"]:
        tool("binder-set", output, 1000000000 + clip["anim_id"], f"{name}_{clip['nr_name']}.hkx", work / "clips" / f"{clip['nr_name']}.hkx")
    return output, exported / "skeleton.json"
