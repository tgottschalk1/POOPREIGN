"""Reapply a validated scaling build without rerolling the installed native plan."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/poopreign"))
sys.path.insert(0, str(ROOT / "tools/convert"))
import native_encounters as native
import build_sekiro_regulation as regulation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="Completed combined-regulation build directory")
    args = parser.parse_args()
    native.closed()
    build = args.build.resolve()
    build.relative_to((ROOT / "extracted/sekiro/build").resolve())
    runtime = native.read(build / "scaling_runtime.json")
    policy_hash = hashlib.sha256(json.dumps(native.read(ROOT / "data/scaling.json"), sort_keys=True).encode()).hexdigest()
    if runtime["policy_sha256"] != policy_hash:
        raise ValueError("Staged regulation does not match the current scaling policy")
    for relative, expected in runtime.get("matchup_inputs", {}).items():
        if native.digest(ROOT / relative) != expected:
            raise ValueError("Staged regulation uses a different matchup file: " + relative)
    manifest, journal = native.read(native.MANIFEST), native.read(native.OWNED)
    source = Path(next(r["backup"] for r in journal["files"] if r["path"] == "mod/regulation.bin"))
    source = source.parents[2]  # staging/previous/mod/regulation.bin -> staging
    plan = native.read(source / "plan.json")
    if plan["seed"] != manifest["seed"] or plan["encounters"] != manifest["encounters"]:
        raise ValueError("The installed native plan does not match its staged source")
    staging = ROOT / "extracted/poopreign/native_package" / (f"balance-{datetime.now():%Y%m%d-%H%M%S}")
    staging.mkdir(parents=True)
    for name in ("plan.json", "rows.json"):
        shutil.copy2(source / name, staging / name)
    shutil.copytree(source / "mod", staging / "mod")
    for relative, expected in manifest["package_files"].items():
        if relative.startswith("mod/"):
            if native.digest(ROOT / relative) != expected or native.digest(staging / relative) != expected:
                raise ValueError("Installed/staged package differs: " + relative)
    import extra_msg  # imported weapons' text (data/msg_extra): applied to the staged copy before it is re-hashed
    extra_msg.apply(staging / "mod")
    for name, data in (("before_manifest.json", manifest), ("before_owned.json", journal)):
        native.write(staging / name, data)
    shutil.copy2(ROOT / "data/scaling_runtime.json", staging / "before_scaling_runtime.json")
    # The ownership journal restores native overrides before the new combined
    # base is installed. Never freeze or normalize the native adapter's clones.
    native.uninstall()
    native.closed()
    shutil.copy2(ROOT / "mod/regulation.bin", staging / "before_base_regulation.bin")
    shutil.copy2(build / "regulation.bin", ROOT / "mod/regulation.bin")
    shutil.copy2(build / "scaling_runtime.json", ROOT / "data/scaling_runtime.json")
    for script in ("gen_params.py", "index_installed_content.py"):
        subprocess.run([sys.executable, str(ROOT / "tools/poopreign" / script)], cwd=ROOT, check=True)
    base_hash = native.digest(ROOT / "mod/regulation.bin")
    appended = regulation.main(False, False, append_only=staging / "rows.json",
                               append_lot_variations=bool(plan.get("daytime_lot_rows")))
    shutil.copy2(appended / "regulation.bin", staging / "mod/regulation.bin")
    shutil.copy2(appended / "preservation.json", staging / "preservation.json")
    plan["regulation_sha256"] = base_hash
    plan["registry_files"] = {p: native.digest(ROOT / p) for p in plan["registry_files"]}
    native.write(staging / "plan.json", plan)
    native.install(staging, plan)
    after = native.read(native.MANIFEST)
    if after["encounters"] != manifest["encounters"] or after["night"] != manifest["night"]:
        raise RuntimeError("Native encounter choices unexpectedly changed")
    subprocess.run([sys.executable, str(ROOT / "tools/poopreign/validate_native_package.py")], cwd=ROOT, check=True)
    native.write(staging / "balance_receipt.json", dict(
        installed=True, scaling_build=str(build.relative_to(ROOT)), seed=after["seed"],
        encounters_preserved=len(after["encounters"]), nights=after["night"],
        scaling_policy_sha256=policy_hash, gameplay_tested=False))
    print(f"Balance installed; {len(after['encounters'])} encounter choices preserved. Receipt: {staging}")


if __name__ == "__main__":
    main()
