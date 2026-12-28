"""Read-only Terraria/tModLoader source inventory; never loads games or edits saves.

Modern .tmod index layout follows Terraria.ModLoader.Core.TmodFile.Read.
Only package metadata/indexes and the world format number are read; game code
is not executed. This is groundwork for an arena/source exporter, not a runtime.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]


def exact(stream, count):
    data = stream.read(count)
    if len(data) != count:
        raise ValueError("Truncated package metadata")
    return data


def string(stream):
    length = 0
    for index in range(5):
        byte = exact(stream, 1)[0]
        length |= (byte & 127) << (index * 7)
        if byte < 128:
            if length > 1024 * 1024:
                raise ValueError("Package string is too large")
            return exact(stream, length).decode("utf-8")
    raise ValueError("Invalid .NET string length")


def tmod_index(path):
    path = Path(path)
    with path.open("rb") as stream:
        if exact(stream, 4) != b"TMOD":
            raise ValueError("Not a tModLoader package")
        builder = string(stream)
        if tuple(int(x) for x in builder.split(".")) < (0, 11):
            raise ValueError("Legacy pre-0.11 packages require the original loader")
        content_hash = exact(stream, 20).hex()
        exact(stream, 256)  # Signature, not an assertion that it is verified.
        payload_size, = struct.unpack("<i", exact(stream, 4))
        if payload_size != path.stat().st_size - stream.tell():
            raise ValueError("Package payload length mismatch")
        name, version = string(stream), string(stream)
        count, = struct.unpack("<i", exact(stream, 4))
        if not 0 <= count <= 1000000:
            raise ValueError("Invalid package entry count")
        entries, offset, names = [], 0, set()
        for _ in range(count):
            filename = string(stream)
            length, packed = struct.unpack("<ii", exact(stream, 8))
            if min(length, packed) < 0 or packed > payload_size or filename in names:
                raise ValueError("Invalid or duplicate package entry")
            names.add(filename)
            entries.append(dict(name=filename, length=length, packed_length=packed, relative_offset=offset))
            offset += packed
        data_start = stream.tell()
        if data_start + offset != path.stat().st_size:
            raise ValueError("Package entry extents do not match its payload")
        for entry in entries:
            entry["offset"] = entry.pop("relative_offset") + data_start
    return dict(path=str(path), name=name, version=version, built_for_tmodloader=builder,
                package_content_sha1=content_hash, hash_verified=False, entry_count=count,
                entries=entries)


def inventory(steam, saves):
    steam, saves = Path(steam), Path(saves)
    games = steam / "steamapps/common"
    packages = []
    workshop = steam / "steamapps/workshop/content/1281930"
    for name in ("CalamityMod.tmod", "CalamityModMusic.tmod"):
        for path in sorted(workshop.glob("*/*/" + name)):
            index = tmod_index(path)
            entries = index.pop("entries")
            index["file_types"] = dict(Counter(Path(e["name"]).suffix.lower() for e in entries))
            index["sample_boss_entries"] = [e["name"] for e in entries if any(
                key in e["name"] for key in ("DesertScourgeHead", "DevourerofGodsHead", "SupremeCalamitas"))][:12]
            packages.append(index)
    worlds = []
    for folder in (saves / "Worlds", saves / "tModLoader/Worlds"):
        for path in sorted(folder.glob("*.wld")):
            with path.open("rb") as stream:
                version, = struct.unpack("<i", exact(stream, 4))
            worlds.append(dict(path=str(path), file_format=version,
                               modded_data_present=path.with_suffix(".twld").is_file()))
    return dict(schema=1, terraria_present=(games / "Terraria/Terraria.exe").is_file(),
                tmodloader_present=(games / "tModLoader/tModLoader.dll").is_file(),
                runtime_built=False, arena_imported=False, packages=packages, worlds=worlds)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--steam", type=Path, default=Path("C:/Program Files (x86)/Steam"))
    parser.add_argument("--saves", type=Path, default=Path.home() / "OneDrive/Documents/My Games/Terraria")
    parser.add_argument("--output", type=Path, default=ROOT / "extracted/terraria/source_inventory.json")
    args = parser.parse_args()
    report = inventory(args.steam, args.saves)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(dict(terraria_present=report["terraria_present"], tmodloader_present=report["tmodloader_present"],
                          packages=[{k: p[k] for k in ("name", "version", "built_for_tmodloader", "entry_count")} for p in report["packages"]],
                          world_formats=dict(Counter(w["file_format"] for w in report["worlds"]))), indent=2))
    print(args.output)


if __name__ == "__main__":
    main()
