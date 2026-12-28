"""Repair owned ER archive alignment; no builds, games, simulations or tests.

Default: stage corrected archives. --install also replaces only files matching
the ER installers' recorded hashes, with backups and a per-file recovery journal.
Embedded file bytes, resource identities, registry and regulation are preserved.
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil

from binder_layout import repair_bytes
from install_bosslab import closed

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
PACKAGE = OUT / "package"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def atomic(path, raw):
    temporary = path.with_name(path.name + ".eralign.tmp")
    with temporary.open("xb") as stream:
        stream.write(raw)
    os.replace(temporary, path)


def main(install=False):
    if install:
        closed()
    partial_path, lab_path = OUT / "installed_partial.json", OUT / "bosslab_install.json"
    partial, lab = read(partial_path), read(lab_path)
    owned = dict(partial["files"])
    owned.update({p: item["installed"] for p, item in lab["files"].items()})
    archives = {p: expected for p, expected in owned.items()
                if p.startswith("mod/") and p.endswith(".dcx")}
    backup = OUT / ("binder-alignment-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    backup.mkdir()
    journal = dict(state="preparing", files=[], backup=str(backup), install_requested=install,
                   tests_run=False, game_launched=False)
    receipt = backup / "receipt.json"

    def record():
        atomic(receipt, (json.dumps(journal, indent=2) + "\n").encode())

    record()
    # Preflight every installed archive before touching the staging or live files.
    for relative, expected in archives.items():
        if sha((ROOT / relative).read_bytes()) != expected:
            raise RuntimeError("Archive changed outside the ER installers: " + relative)
    for path in (partial_path, lab_path, OUT / "assets.json", OUT / "native_package.json"):
        shutil.copy2(path, backup / path.name)
    try:
        for number, (relative, expected) in enumerate(sorted(archives.items()), 1):
            target = ROOT / relative
            old = target.read_bytes()
            corrected, moved = repair_bytes(old)
            staged = PACKAGE / relative.removeprefix("mod/")
            if not staged.is_file():
                raise RuntimeError("Owned archive has no staged counterpart: " + relative)
            staged_old = staged.read_bytes()
            if sha(staged_old) == expected:
                staged_new, staged_moved = corrected, moved
            else:
                staged_new, staged_moved = repair_bytes(staged_old)
            if not moved and not staged_moved:
                continue
            item = dict(path=relative, previous=expected, installed=sha(corrected), moved_entries=moved,
                        staged_previous=sha(staged_old), staged_installed=sha(staged_new), state="prepared")
            journal["files"].append(item)
            record()
            if staged_moved:
                copy = backup / "package" / staged.relative_to(PACKAGE)
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged, copy)
                atomic(staged, staged_new)
                item["state"] = "staged"
                record()
            if install and moved:
                closed()
                if sha(target.read_bytes()) != expected:
                    raise RuntimeError("Concurrent archive edit: " + relative)
                copy = backup / relative
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, copy)
                atomic(target, corrected)
                item["state"] = "installed"
                record()
                # Keep the existing installers' ownership records current after
                # each replacement; the recovery journal also holds old hashes.
                if relative in partial["files"]:
                    partial["files"][relative] = item["installed"]
                    atomic(partial_path, (json.dumps(partial, indent=2) + "\n").encode())
                if relative in lab["files"]:
                    lab["files"][relative]["installed"] = item["installed"]
                    atomic(lab_path, (json.dumps(lab, indent=2) + "\n").encode())
            print(f"{number}/{len(archives)} {relative}: {moved} payload offsets repaired", flush=True)
        # Refresh conversion caches and dedicated effect hashes without rerunning
        # source conversion (which would discard subsequent material relocation).
        assets_path = OUT / "assets.json"
        assets = read(assets_path)
        for item in assets["files"]:
            relative = "mod/" + item["destination"]
            correction = next((r for r in journal["files"] if r["path"] == relative), None)
            if correction:
                item["sha256"] = correction["staged_installed"]
            if relative in archives:
                item["binder_alignment"] = 16
        atomic(assets_path, (json.dumps(assets, indent=2) + "\n").encode())
        native_path = OUT / "native_package.json"
        native = read(native_path)
        for item in native["effects"]:
            correction = next((r for r in journal["files"] if r["path"] == "mod/" + item["destination"]), None)
            if correction:
                item["sha256"] = correction["staged_installed"]
        atomic(native_path, (json.dumps(native, indent=2) + "\n").encode())
        journal.update(state="installed_runtime_unverified" if install else "staged",
                       archives_read=len(archives), repaired_archives=len(journal["files"]))
        record()
        atomic(OUT / "binder_alignment_repair.json", receipt.read_bytes())
        print(f"Repaired {len(journal['files'])} archives; {journal['state']}; backups: {backup}", flush=True)
    except Exception:
        journal["state"] = "interrupted"
        record()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
