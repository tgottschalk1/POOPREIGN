"""Nightreign BND4 payload alignment, without changing embedded resources.

The local Soulstruct writer inserts ten bytes between entries. Nightreign's
CSSplitBinderData instead requires every embedded file to begin at a multiple
of 16, and deliberately crashes when this requirement is violated.
"""
import struct

from soulstruct.containers.core import BinderFlags
from soulstruct.dcx import DCXType, compress, decompress


def align_bnd4(raw):
    """Return (uncompressed binder, moved entries); preserve header identities/data."""
    if len(raw) < 0x40 or raw[:4] != b"BND4":
        raise ValueError("Expected a complete BND4 archive")
    order = ">" if raw[9] else "<"
    count = struct.unpack_from(order + "i", raw, 12)[0]
    header_size, entry_size = (struct.unpack_from(order + "Q", raw, at)[0] for at in (16, 32))
    flags = BinderFlags.from_byte(raw[49], not bool(raw[10]))
    if header_size != 0x40 or entry_size != flags.get_bnd_entry_header_size() or count < 0:
        raise ValueError("Unsupported BND4 header layout")
    headers_end = header_size + count * entry_size
    if headers_end > len(raw):
        raise ValueError("BND4 entry headers extend outside archive")
    offset_format = order + ("Q" if flags.has_long_offsets else "I")
    offset_in_header = 16 + (8 if flags.has_compression else 0)
    entries = []
    for index in range(count):
        header = header_size + index * entry_size
        size = struct.unpack_from(order + "q", raw, header + 8)[0]
        offset_at = header + offset_in_header
        start = struct.unpack_from(offset_format, raw, offset_at)[0]
        if size < 0 or start < headers_end or start + size > len(raw):
            raise ValueError(f"BND4 entry {index} extends outside archive")
        entries.append((start, offset_at, size))
    if not entries or all(start % 16 == 0 for start, _, _ in entries):
        return raw, 0
    # Keep names, path hashes and every entry header byte except data offsets.
    # Copy stored (possibly compressed) payloads directly, without recompression.
    output = bytearray(raw[:min(start for start, _, _ in entries)])
    previous_end, moved = len(output), 0
    first = True
    for start, offset_at, size in sorted(entries):
        if start < previous_end:
            raise ValueError("Overlapping BND4 entry payloads")
        previous_end = start + size
        output.extend(bytes((-len(output)) % 16))
        destination = len(output)
        if first:
            struct.pack_into(order + "Q", output, 40, destination)
            first = False
        struct.pack_into(offset_format, output, offset_at, destination)
        output.extend(raw[start:start + size])
        moved += destination != start
    output.extend(bytes((-len(output)) % 16))
    return bytes(output), moved


def aligned_bytes(binder):
    """Serialize an edited binder using the engine's required payload layout."""
    raw, _ = align_bnd4(bytes(binder.to_writer()))
    dcx_type = binder._get_dcx_type()
    return compress(raw, dcx_type) if dcx_type != DCXType.Null else raw


def repair_bytes(raw):
    """Repair an existing BND4/DCX, retaining exact bytes when already aligned."""
    packed = raw.startswith((b"DCX\0", b"DCP\0"))
    data, dcx_type = decompress(raw) if packed else (raw, DCXType.Null)
    if data[:4] != b"BND4":
        return raw, 0
    aligned, moved = align_bnd4(data)
    if not moved:
        return raw, 0
    return (compress(aligned, dcx_type) if packed else aligned), moved


def require_alignment(raw):
    """Reject malformed staged archives before an installer can publish them."""
    data = decompress(raw)[0] if raw.startswith((b"DCX\0", b"DCP\0")) else raw
    if data[:4] == b"BND4" and align_bnd4(data)[1]:
        raise ValueError("BND4 payloads are not 16-byte aligned; repair staging before installing")
