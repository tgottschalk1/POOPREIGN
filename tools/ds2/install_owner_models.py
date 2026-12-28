"""Verify the staged model-only repair; --install is reserved for the coordinator."""
import argparse
from datetime import datetime
import shutil
import subprocess

from ds2_common import OUT, ROOT, read_json
from stage_owner_models import DEST, sha


def main(install=False):
    models = read_json(DEST / "manifest.json")["models"]
    changes = []
    if not models:
        raise ValueError("No staged DS2 models")
    for model in models:
        if model["status"] != "STAGED_PENDING_GAMEPLAY":
            raise ValueError(f"Unverified package: {model['dst']}")
        if read_json(DEST / model["dst"] / "contents_check.json")["status"] != "PASS":
            raise ValueError(f"Payload verification failed: {model['dst']}")
        for f in model["files"]:
            live, staged = [(ROOT / f[key]).resolve() for key in ("live", "staged")]
            if not live.is_relative_to(ROOT / "mod/chr") or not staged.is_relative_to(DEST):
                raise ValueError("Manifest path outside the DS2 repair directories")
            if sha(live) != f["before_sha256"]:
                raise ValueError(f"Installed file changed since staging; restage before installing: {live}")
            if sha(staged) != f["after_sha256"]:
                raise ValueError(f"Staged file changed: {staged}")
            if f["before_sha256"] != f["after_sha256"]:
                changes.append((live, staged, f["after_sha256"]))
    print(f"{len(models)} verified DS2 packages; {len(changes)} changed binders.")
    if not install:
        return
    processes = subprocess.run(["tasklist", "/FI", "IMAGENAME eq nightreign.exe", "/FO", "CSV", "/NH"],
                               capture_output=True, text=True, check=True).stdout
    if '"nightreign.exe"' in processes.lower():
        raise RuntimeError("Close Nightreign before installing DS2 repairs")
    backup = OUT / "owner_test_20261208/install_backup" / datetime.now().strftime("%Y%m%d-%H%M%S") / "chr"
    backup.mkdir(parents=True, exist_ok=False)
    for live, _, _ in changes:
        shutil.copy2(live, backup / live.name)
    for live, staged, expected in changes:
        shutil.copy2(staged, live)
        if sha(live) != expected:
            raise ValueError(f"Install hash mismatch: {live}")
    print(f"Installed DS2 model repairs; backup: {backup}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    main(parser.parse_args().install)
