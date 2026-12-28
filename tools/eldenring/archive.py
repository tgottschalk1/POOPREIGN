"""Read-only ER/NR BHD5 archive access using the owner's installed public keys.

No game launch, patching, binary compilation or source-installation writes.
Layout follows the locally available SoulsFormats BHD5 reader. Original headers
and extracted resources must remain under ignored extracted/.
"""
import base64
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:
    # This workspace venv uses the same Python installation/ABI as base_prefix.
    # Use its already-installed cryptography wheel without installing packages.
    sys.path.append(str(Path(sys.base_prefix) / "Lib/site-packages"))
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes


def tlv(data, offset):
    tag, length = data[offset], data[offset + 1]
    offset += 2
    if length & 0x80:
        count = length & 0x7f
        length = int.from_bytes(data[offset:offset + count], "big")
        offset += count
    return tag, data[offset:offset + length], offset + length


def public_keys(executable):
    raw = Path(executable).read_bytes()
    keys = re.findall(rb"-----BEGIN RSA PUBLIC KEY-----.*?-----END RSA PUBLIC KEY-----", raw, re.S)
    result = []
    for pem in keys:
        der = base64.b64decode(b"".join(pem.splitlines()[1:-1]))
        _, sequence, _ = tlv(der, 0)
        _, n, end = tlv(sequence, 0)
        _, e, _ = tlv(sequence, end)
        result.append((int.from_bytes(n, "big"), int.from_bytes(e, "big")))
    if not result:
        raise ValueError(f"No archive RSA public keys in {executable}")
    return result


def decrypt_header(raw, keys):
    if raw.startswith(b"BHD5"):
        return raw
    for n, e in keys:
        size = (n.bit_length() + 7) // 8
        if len(raw) % size:
            continue
        first = pow(int.from_bytes(raw[:size], "big"), e, n).to_bytes(size, "big")
        if not first[1:].startswith(b"BHD5"):
            continue
        return b"".join(pow(int.from_bytes(raw[i:i + size], "big"), e, n).to_bytes(size, "big")[1:]
                        for i in range(0, len(raw), size))
    raise ValueError("None of this installation's archive public keys decode the BHD5 header")


def path_hash(path):
    value = 0
    for c in ("/" + path.replace("\\", "/").lstrip("/")).lower():
        value = (value * 0x85 + ord(c)) & 0xffffffffffffffff
    return value


class Archive:
    def __init__(self, game_dir, executable, cache):
        self.root = Path(game_dir).resolve()
        self.cache = Path(cache).resolve()
        self.cache.mkdir(parents=True, exist_ok=True)
        if self.cache.is_relative_to(self.root):
            raise ValueError("Source archive cache must be outside the game installation")
        self.rows = {}
        self.header_hashes = {}
        keys = None
        for bhd in sorted(self.root.glob("*.bhd")):
            fingerprint = hashlib.sha256(bhd.read_bytes()).hexdigest()
            self.header_hashes[bhd.name] = fingerprint
            cached = self.cache / f"{bhd.stem}-{fingerprint}.bhd"
            if cached.exists():
                data = cached.read_bytes()
            else:
                if keys is None:
                    keys = public_keys(self.root / executable)
                data = decrypt_header(bhd.read_bytes(), keys)
                cached.write_bytes(data)
            order = ">" if data[4] == 0 else "<"
            count, buckets = struct.unpack_from(order + "ii", data, 16)
            for i in range(count):
                number, offset = struct.unpack_from(order + "ii", data, buckets + i * 8)
                for j in range(number):
                    hashed, padded, size, position, sha, aes = struct.unpack_from(order + "Qiiqqq", data, offset + j * 40)
                    key, ranges = None, []
                    if aes:
                        key = data[aes:aes + 16]
                        n_ranges, = struct.unpack_from(order + "i", data, aes + 16)
                        ranges = [struct.unpack_from(order + "qq", data, aes + 20 + k * 16) for k in range(n_ranges)]
                    self.rows[hashed] = (self.root / (bhd.stem + ".bdt"), position, padded, size, key, ranges)

    def has(self, path):
        return path_hash(path) in self.rows

    def read(self, path):
        bdt, offset, padded, size, key, ranges = self.rows[path_hash(path)]
        with bdt.open("rb") as stream:
            stream.seek(offset)
            raw = bytearray(stream.read(padded))
        if len(raw) != padded:
            raise ValueError(f"Truncated archive member {path}")
        if key:
            for start, end in ranges:
                if start == -1 or end == -1 or start == end:
                    continue
                if not 0 <= start <= end <= len(raw) or (end - start) % 16:
                    raise ValueError(f"Invalid AES source range in {path}")
                decoder = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
                raw[start:end] = decoder.update(bytes(raw[start:end])) + decoder.finalize()
        return bytes(raw[:size] if size > 0 else raw)

    def extract(self, path, output_root):
        target = Path(output_root).resolve() / path.lstrip("/")
        if not target.resolve().is_relative_to(Path(output_root).resolve()) or target.resolve().is_relative_to(self.root):
            raise ValueError("Extraction must stay in the designated local output tree")
        target.parent.mkdir(parents=True, exist_ok=True)
        bdt, offset, padded, size, key, ranges = self.rows[path_hash(path)]
        length = size if size > 0 else padded
        digest = hashlib.sha256()
        chunk_size = 8 * 1024 * 1024  # block-aligned; PCKs need not fit in RAM
        partial = target.with_name(target.name + ".partial")
        with bdt.open("rb") as stream, partial.open("wb") as output:
            stream.seek(offset)
            for position in range(0, padded, chunk_size):
                count = min(chunk_size, padded - position)
                raw = bytearray(stream.read(count))
                if len(raw) != count:
                    raise ValueError(f"Truncated archive member {path}")
                if key:
                    for start, end in ranges:
                        if start == -1 or end == -1 or start == end:
                            continue
                        if not 0 <= start <= end <= padded or start % 16 or end % 16:
                            raise ValueError(f"Invalid AES source range in {path}")
                        lo, hi = max(start, position), min(end, position + count)
                        if lo < hi:
                            decoder = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
                            raw[lo-position:hi-position] = decoder.update(bytes(raw[lo-position:hi-position])) + decoder.finalize()
                part = bytes(raw[:max(0, min(count, length - position))])
                digest.update(part)
                output.write(part)
        partial.replace(target)
        return {"path": path, "bytes": length, "sha256": digest.hexdigest()}


def regulation(game_dir, game="ER"):
    """Decrypt ER's regulation in memory; never overwrite a source file."""
    raw = (Path(game_dir) / "regulation.bin").read_bytes()
    # Smithbox Keys.cs at cbd477a8fd6d436b3e011c8548e1de8fd8876918.
    keys = {"ER": "99bffc366a6bc8c6f5827d093602d676c42892a01c207fb024d3af4e493fef99",
            "NR": "9a8ee90c4c01a43168a17d9d75e4a7d02107ebcf43d5acb0554f941601b57918"}
    key = bytes.fromhex(keys[game])
    decoder = Cipher(algorithms.AES(key), modes.CBC(raw[:16])).decryptor()
    return decoder.update(raw[16:]) + decoder.finalize()


def dictionary(root, game="ER"):
    path = Path(root) / f"tools/smithbox/Assets/File Dictionaries/{game}-File-Dictionary.json"
    return [row["Path"] for row in json.loads(path.read_text(encoding="utf-8-sig"))["Entries"]]
