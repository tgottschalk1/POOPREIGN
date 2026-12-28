"""Index Valheim's SoftRef asset bundles: every AssetBundle container path -> its bundle file, plus the bundles each
one depends on. Writes extracted/valheim/bundle_index.json and bundle_deps.json.

    tools/.venv/Scripts/python.exe tools/valheim/vh_index.py
"""
import json
import os
import sys
from pathlib import Path

import UnityPy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vh_env import OUT, VH  # noqa: E402


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    index, deps, cabs = {}, {}, {}
    files = sorted(os.listdir(VH.bundles))
    for n, f in enumerate(files):
        try:
            env = UnityPy.load(str(VH.bundles / f))
        except Exception as e:  # noqa: BLE001
            print(f"{f}: {e}")
            continue
        externals = set()
        for name, af in env.files.items():  # the bundle's serialized files (CAB-...) and what they reference
            for sf in getattr(af, "files", {}).values():
                if hasattr(sf, "externals"):
                    cabs[Path(getattr(sf, "name", "")).name or name] = f
                    externals |= {e.path.rsplit("/", 1)[-1] for e in sf.externals if e.path.startswith("archive:/")}
        deps[f] = sorted(externals)
        for o in env.objects:
            if o.type.name != "AssetBundle":
                continue
            d = o.read()
            for path, _ in d.m_Container:
                index.setdefault(path, f)
            break
        if n % 100 == 0:
            print(f"{n}/{len(files)} bundles, {len(index)} assets", flush=True)
    (OUT / "bundle_index.json").write_text(json.dumps(index, indent=0))
    (OUT / "bundle_deps.json").write_text(json.dumps({"cabs": cabs, "externals": deps}, indent=0))
    print(f"{len(index)} assets in {len(files)} bundles")


if __name__ == "__main__":
    main()
