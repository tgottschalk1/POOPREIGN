"""Repair owned ER Havok resource references without running games or tests."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import shutil

from binder_layout import aligned_bytes
from havok import relocate_resource_strings, resource_compendia, to_nightreign
from install_bosslab import closed
from repair_binder_layout import atomic, sha
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main(install=False):
    if install:
        closed()
    partial_path, assets_path = OUT / "installed_partial.json", OUT / "assets.json"
    partial, assets = read(partial_path), read(assets_path)
    mapping = read(OUT / "model_map.json")
    inverse = {target: source for source, target in mapping.items()}
    archives = {p: h for p, h in partial["files"].items() if p.startswith("mod/chr/")
                and p.endswith((".behbnd.dcx", ".chrbnd.dcx", ".anibnd.dcx"))}
    backup = OUT / ("resource-names-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    for path in (partial_path, assets_path):
        shutil.copy2(path, backup / path.name)
    receipt = dict(state="preparing", files=[], backup=str(backup), tests_run=False, game_launched=False)

    def record():
        atomic(backup / "receipt.json", (json.dumps(receipt, indent=2) + "\n").encode())

    record()
    try:
        # Preflight ownership before writing anything to staging/live paths.
        for relative, expected in archives.items():
            if sha((ROOT / relative).read_bytes()) != expected:
                raise RuntimeError("ER archive changed outside its installer: " + relative)
            staged = OUT / "package" / relative.removeprefix("mod/")
            if sha(staged.read_bytes()) != expected:
                raise RuntimeError("Staged archive differs from the owned installation: " + relative)
        for relative, expected in sorted(archives.items()):
            target = ROOT / relative
            staged = OUT / "package" / relative.removeprefix("mod/")
            binder = Binder.from_bytes(target.read_bytes())
            source_model = inverse[Path(relative).name[:5]]
            original = Binder.from_path(ROOT / "extracted/eldenring/source/files/chr" /
                                        (source_model + Path(relative).name[5:]))
            originals = {entry.entry_id: entry for entry in original.entries}
            compendia = resource_compendia(original.entries)
            changes = []
            for entry in binder.entries:
                raw = entry.get_uncompressed_data()
                if raw[4:8] != b"TAG0":
                    continue
                source_raw = originals[entry.entry_id].get_uncompressed_data()
                converted, _ = to_nightreign(source_raw)
                updated, names = relocate_resource_strings(converted, mapping, compendia)
                if updated != raw:
                    entry.set_uncompressed_data(updated)
                    changes.append(dict(entry=entry.entry_id, path=entry.path, resource_strings=names,
                                        restored_original_semantic_labels=True, source_sha256=sha(source_raw)))
            if changes:
                raw = aligned_bytes(binder)
                item = dict(path=relative, previous=expected, installed=sha(raw), changes=changes, state="prepared")
                receipt["files"].append(item)
                record()
                for path, folder in ((staged, "package"), (target, "mod")):
                    if folder == "mod" and not install:
                        continue
                    if folder == "mod":
                        closed()
                    if sha(path.read_bytes()) != expected:
                        raise RuntimeError("Concurrent ER asset edit: " + str(path))
                    copy = backup / folder / relative.removeprefix("mod/")
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, copy)
                    atomic(path, raw)
                    item["state"] = "installed" if folder == "mod" else "staged"
                    record()
                if install:
                    partial["files"][relative] = item["installed"]
                    atomic(partial_path, (json.dumps(partial, indent=2) + "\n").encode())
                print(f"{relative}: relocated {sum(len(c['resource_strings']) for c in changes)} resource strings", flush=True)
            asset = next((a for a in assets["files"] if a["destination"] == relative.removeprefix("mod/")), None)
            if asset:
                asset.update(sha256=sha(staged.read_bytes()), resource_relocation=4)
        atomic(assets_path, (json.dumps(assets, indent=2) + "\n").encode())
        receipt.update(state="installed_runtime_unverified" if install else "staged",
                       archives_read=len(archives), repaired_archives=len(receipt["files"]))
        record()
        atomic(OUT / "resource_names_repair.json", (backup / "receipt.json").read_bytes())
        print(f"{receipt['state']}: {len(receipt['files'])} archives repaired; backups: {backup}", flush=True)
    except Exception:
        receipt["state"] = "interrupted"
        record()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
