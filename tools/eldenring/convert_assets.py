"""Convert original ER character resources without replacing their graphs.

Only format metadata and character resource identities change. Animation IDs,
clips, numeric graph DATA, motion, hit-event timing, models and textures remain source
data. Output is an isolated import package, never the live mod directory.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

from archive import dictionary
from binder_layout import aligned_bytes
from effect_relocation import relocate_tae
from havok import to_nightreign, relocate_resource_strings, resource_compendia
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
SOURCE = ROOT / "extracted/eldenring/source/files"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def model_map(models):
    # Preserve model variant suffixes: c4511 relies on the c4510 family, as do
    # Messmer's component models. Allocate whole ten-model families together.
    index = OUT / "model_map.json"
    saved = json.loads(index.read_text()) if index.exists() else {}
    occupied = {int(match.group(1)) for p in dictionary(ROOT, "NR")
                if (match := re.search(r"/chr/c(\d{4})\.chrbnd\.dcx$", p))}
    occupied.update(int(p.name[1:5]) for p in (ROOT / "mod/chr").glob("c*.chrbnd.dcx") if p.name[1:5].isdigit())
    assigned = {int(v[1:]) // 10 * 10 for v in saved.values()}
    families = sorted({int(m[1:]) // 10 * 10 for m in models if m not in ("c0000", "c0100", "c1000")})
    for family in families:
        members = [m for m in models if int(m[1:]) // 10 * 10 == family]
        existing = {int(saved[m][1:]) // 10 * 10 for m in members if m in saved}
        if len(existing) > 1:
            raise ValueError("Inconsistent persisted ER resource family")
        if existing:
            target = existing.pop()
        else:
            target = next(i for i in range(8700, 9400, 10)
                          if i not in assigned and not set(range(i,i+10)) & occupied)
            assigned.add(target)
        for model in members:
            saved[model] = f"c{target + int(model[1:]) % 10:04d}"
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(json.dumps(saved, indent=2) + "\n")
    return saved


def tae_bank(raw, target=40):
    if raw[:4] != b"TAE " or raw[7] != 255 or struct.unpack_from("<I",raw,8)[0] != 0x1000d:
        raise ValueError("Only the inspected ER 64-bit SDT TAE format can be transferred")
    bank = struct.unpack_from("<q",raw,0x30)[0]
    if bank not in (36, 37, 40):
        raise ValueError(f"Uninvestigated TAE bank {bank}")
    output = bytearray(raw)
    struct.pack_into("<q",output,0x30,target)
    # All source event bytes, groups, mini headers and time arrays are retained.
    return bytes(output), {"from_bank": bank, "to_bank": target}


def convert_binder(raw, mapping):
    binder = Binder.from_bytes(raw)
    compendia = resource_compendia(binder.entries)
    report = []
    changed = False
    for entry in binder.entries:
        original_path = entry.path or ""
        renamed_path = re.sub(r"c\d{4}", lambda m: mapping.get(m[0],m[0]), original_path)
        if renamed_path != original_path:
            entry.path = renamed_path
            changed = True
        data = entry.get_uncompressed_data()
        if data[:4] == b"TAE ":
            data, info = tae_bank(data)
            # Internal TAE identity and SIB resource name have fixed-width
            # character IDs, so relocation does not shift any offsets.
            for source,target in mapping.items():
                for encoding in ("ascii", "utf-16-le"):
                    data = data.replace((source+".sib").encode(encoding), (target+".sib").encode(encoding))
            source_id = struct.unpack_from("<i",data,0x50)[0]
            source_model = f"c{source_id - 200000:04d}"
            data, effect_changes = relocate_tae(data, source_model)
            if source_model in mapping:
                updated = bytearray(data)
                struct.pack_into("<i",updated,0x50,200000+int(mapping[source_model][1:]))
                data = bytes(updated)
            entry.set_uncompressed_data(data)
            changed = True
            report.append({"entry": entry.entry_id, "tae": info, "effect_relocations": effect_changes,
                           "all_other_event_payloads_retained": True})
        elif data[4:8] == b"TAG0":
            converted, info = to_nightreign(data)
            converted, names = relocate_resource_strings(converted, mapping, compendia)
            if info or names:
                entry.set_uncompressed_data(converted)
                changed = True
                report.append({"entry": entry.entry_id, "havok_types": info,
                               "resource_strings": names, "object_data_retained_except_resource_strings": True})
    return (aligned_bytes(binder) if changed else raw), report


def convert():
    recipes = json.loads((ROOT / "content/eldenring/encounters.json").read_text(encoding="utf-8"))["encounters"]
    models = set()
    for recipe in recipes:
        manifest = json.loads((ROOT / "extracted/eldenring/source/encounters" / recipe["id"].split(".")[1] / "manifest.json").read_text(encoding="utf-8"))
        models.update(manifest["models_including_event_dependencies"])
    mapping = model_map(models)
    package = OUT / "package"
    previous_path = OUT / "assets.json"
    previous = ({r["destination"]:r for r in json.loads(previous_path.read_text())["files"]}
                if previous_path.exists() else {})
    records, failures = [], []
    for source,target in sorted(mapping.items()):
        for path in sorted((SOURCE / "chr").glob(source + "*")):
            if not re.match(re.escape(source) + r"[._]", path.name):
                continue
            relative = Path("chr") / (target + path.name[5:])
            destination = package / relative
            raw = path.read_bytes()
            try:
                cached = previous.get(relative.as_posix())
                if (cached and destination.exists() and cached.get("source_sha256") == digest(raw)
                        and cached.get("binder_alignment") == 16 and cached.get("resource_relocation") == 4
                        and cached.get("effect_relocation") == 1):
                    records.append(cached)
                    continue
                converted, changes = convert_binder(raw, mapping)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(converted)
                records.append({"source": str(path.relative_to(SOURCE)), "destination": relative.as_posix(),
                                "source_sha256": digest(raw), "sha256": digest(converted), "changes": changes,
                                "binder_alignment": 16, "resource_relocation": 4, "effect_relocation": 1})
            except Exception as exc:
                failures.append({"source": str(path), "reason": str(exc)})
        hks = SOURCE / "action/script" / (source + ".hks")
        if hks.exists():
            raw = hks.read_bytes()
            # Internal source paths are debug strings. Only fixed-width model
            # strings are relocated; all code/numeric constants stay original.
            converted = raw
            for old,new in mapping.items():
                converted = converted.replace(old.encode("ascii"), new.encode("ascii"))
            relative = Path("action/script") / (target + ".hks")
            destination = package / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(converted)
            records.append({"source": hks.relative_to(SOURCE).as_posix(), "destination": relative.as_posix(),
                            "source_sha256": digest(raw), "sha256": digest(converted), "original_bytecode_instructions": True})
        print(f"{source} -> {target}: original character resources converted", flush=True)
    # Private source common HKS dependencies named explicitly by the converted
    # character projects. Do not replace NR's c9997.hks or modifier.hks.
    from havok import action_script_map
    for original,private in action_script_map().items():
        source=SOURCE / 'action/script' / original
        relative=Path('action/script') / private
        destination=package / relative
        destination.parent.mkdir(parents=True,exist_ok=True)
        raw=source.read_bytes()
        destination.write_bytes(raw)
        records.append(dict(source=source.relative_to(SOURCE).as_posix(),destination=relative.as_posix(),
                            source_sha256=digest(raw),sha256=digest(raw),original_shared_hks=True))
    # Individual boss bundles get copied only to unoccupied script paths by the
    # package installer. Shared aicommon/HKS resources are never overwritten.
    for path in sorted((SOURCE / "script").glob("*.luabnd.dcx")):
        if path.name.startswith("aicommon"):
            continue
        relative = Path("script") / path.name
        target = package / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = path.read_bytes()
        target.write_bytes(raw)
        records.append({"source": relative.as_posix(), "destination": relative.as_posix(), "sha256": digest(raw),
                        "source_sha256": digest(raw), "original_ai_bundle": True})
    report = {"state": "ORIGINAL_ASSET_CONVERSION_UNTESTED", "model_map": mapping, "files": records,
              "failures": failures, "limitations": ["FXR/material/audio merging remains separate",
                  "TAE event-bank relocation is untested; no source payload or timing was replaced",
                  "Original battle bundles retain their common-function dependencies",
                  "Encounter phase events are not supplied by character asset conversion"]}
    (OUT / "assets.json").write_text(json.dumps(report,indent=2) + "\n", encoding="utf-8")
    print(f"Converted {len(records)} files; {len(failures)} conversion failures; not installed", flush=True)
    return report


if __name__ == "__main__":
    convert()
