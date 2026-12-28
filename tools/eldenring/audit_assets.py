"""Compare installed ER assets with the actual original files, offline.

Only resource identities, TAE owner/bank headers and the inspected NR CMSG type
metadata may differ. Mesh geometry, skinning, bone transforms, cloth simulation,
animation samples, event timing and dependencies must otherwise remain source.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

from convert_assets import tae_bank
from effect_relocation import relocate_tae
from havok import to_nightreign, relocate_resource_strings, resource_compendia, action_script_map
from shared_assets import material_paths, source_material_definition
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT / "extracted/eldenring/full_repair"
SOURCE = ROOT / "extracted/eldenring/source/files/chr"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def original_tae(installed, original, mapping):
    source_model = f"c{struct.unpack_from('<i', original, 0x50)[0] - 200000:04d}"
    normalized, _ = relocate_tae(installed, source_model, reverse=True)
    data = bytearray(normalized)
    # Independently normalize the three known metadata relocations back to ER;
    # every event/group/time/clip byte must then match the original file.
    if len(data) < 0x54 or data[:4] != b"TAE ":
        raise ValueError("Invalid installed TAE")
    struct.pack_into("<q", data, 0x30, struct.unpack_from("<q", original, 0x30)[0])
    struct.pack_into("<i", data, 0x50, struct.unpack_from("<i", original, 0x50)[0])
    data = bytes(data)
    for old, new in mapping.items():
        for encoding in ("ascii", "utf-16-le"):
            data = data.replace((new + ".sib").encode(encoding), (old + ".sib").encode(encoding))
    return data


def run():
    WORK.mkdir(parents=True, exist_ok=True)
    mapping = json.loads((ROOT / "extracted/eldenring/integration/model_map.json").read_text())
    inverse = {v: k for k, v in mapping.items()}
    models = {}
    for source, target in sorted(mapping.items()):
        record = dict(source=source, model=target, files=[], issues=[], meshes=0, animations=0,
                      original_cloth_files=0, event_tables=0)
        for path in sorted(SOURCE.glob(source + "*")):
            if not re.match(re.escape(source) + r"[._]", path.name):
                continue
            destination = ROOT / "mod/chr" / (target + path.name[5:])
            if not destination.exists():
                record["issues"].append("Missing installed resource: " + destination.name)
                continue
            original, installed = Binder.from_path(path), Binder.from_path(destination)
            originals = {e.entry_id: e for e in original.entries}
            entries = {e.entry_id: e for e in installed.entries}
            compendia = resource_compendia(original.entries)
            problems = []
            if originals.keys() != entries.keys():
                problems.append("Binder entry IDs differ from source")
            for id_, entry in originals.items():
                if id_ not in entries:
                    continue
                before, after = entry.get_uncompressed_data(), entries[id_].get_uncompressed_data()
                expected = before
                category = "original bytes"
                if before[:5] == b"FLVER":
                    # Only complete parsed MTD definition strings may differ;
                    # normalize those back before hashing ALL model bytes.
                    normalized = after
                    for definition in material_paths(after):
                        restored = source_material_definition(definition, target, mapping)
                        for encoding in ("utf-16-le", "shift_jis"):
                            normalized = normalized.replace((definition + "\0").encode(encoding), (restored + "\0").encode(encoding))
                    equal = normalized == before
                    category = "geometry, skinning, hierarchy, model parts and mesh labels"
                    record["meshes"] += 1
                elif before[:4] == b"TAE ":
                    equal = original_tae(after, before, mapping) == before
                    category = "original event payloads, groups and timing"
                    record["event_tables"] += 1
                elif before[4:8] == b"TAG0":
                    expected, _ = to_nightreign(before)
                    expected, _ = relocate_resource_strings(expected, mapping, compendia)
                    equal = after == expected
                    category = "original numeric Havok data with isolated resource references"
                    if path.name.endswith(".anibnd.dcx"):
                        record["animations"] += 1
                    if (entry.path or "").lower().endswith("_c.hkx"):
                        if before == after:
                            record["original_cloth_files"] += 1
                        else:
                            problems.append(f"Cloth payload changed from source: entry {id_}")
                else:
                    equal = before == after
                if not equal:
                    problems.append(f"Source mismatch in {category}: entry {id_}")
            record["files"].append(dict(path=destination.relative_to(ROOT).as_posix(), source_sha256=sha(path.read_bytes()),
                                        installed_sha256=sha(destination.read_bytes()), entries=len(entries), issues=problems))
            record["issues"].extend(f"{destination.name}: {p}" for p in problems)
        hks = ROOT / "extracted/eldenring/source/files/action/script" / (source + ".hks")
        installed_hks = ROOT / "mod/action/script" / (target + ".hks")
        if hks.exists():
            if not installed_hks.exists():
                record["issues"].append("Original HKS not installed")
            else:
                expected = hks.read_bytes()
                for old, new in mapping.items():
                    expected = expected.replace(old.encode(), new.encode())
                if expected != installed_hks.read_bytes():
                    record["issues"].append("Installed HKS differs from original fixed-width relocation")
        record["static_source_match"] = not record["issues"]
        record["runtime_visual_verification"] = False
        models[target] = record
        (WORK / "asset_audit.json").write_text(json.dumps(dict(models=models, game_launched=False), indent=2) + "\n")
        print(f"{source} -> {target}: {len(record['files'])} binders, {record['animations']} Havok animation resources, "
              f"{len(record['issues'])} source mismatches", flush=True)
    scripts={}
    for source,private in action_script_map().items():
        before=ROOT / 'extracted/eldenring/source/files/action/script' / source
        after=ROOT / 'mod/action/script' / private
        scripts[private]=dict(source=source,source_sha256=sha(before.read_bytes()),
                             installed_sha256=sha(after.read_bytes()) if after.exists() else None,
                             original_bytes_match=after.exists() and before.read_bytes()==after.read_bytes())
    (WORK / 'asset_audit.json').write_text(json.dumps(dict(models=models,shared_action_scripts=scripts,game_launched=False),indent=2)+'\n')
    return models


if __name__ == "__main__":
    run()
