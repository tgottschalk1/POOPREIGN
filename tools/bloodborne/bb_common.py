"""Shared paths and helpers for the Bloodborne import (tools/bloodborne, BLOODBORNE_IMPORT_PROGRESS.md).

The source is the owner's own decrypted PS4 dump of Bloodborne (loose files: <title dir>/eboot.bin, sce_sys/param.sfo,
dvdroot_ps4/chr/...). Nothing here decrypts, downloads or bypasses anything: without a dump every tool reports exactly
which files it needs. Location, in order: --game-dir, env BB_GAME_DIR, .local/bloodborne.json {"game_dir": ...}.

A test fixture (tools/bloodborne/make_fixture.py, DARK SOULS III files rearranged into the Bloodborne layout) carries
FIXTURE.json in its title directory; build steps stage fixture output but never install it.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PY = sys.executable
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
SMITHBOX = ROOT / "tools/smithbox"
OUT = ROOT / "extracted/bloodborne"
ROSTER = ROOT / "data/bloodborne_roster.json"
DICTIONARY = SMITHBOX / "Assets/File Dictionaries/BB-File-Dictionary.json"
ALIASES = SMITHBOX / "Assets/Aliases/BB/Characters.json"
ENV = {**os.environ, "MSYS_NO_PATHCONV": "1", "PYTHONIOENCODING": "utf-8"}
LANGUAGES = ("ded", "eng", "esa", "ese", "frf", "iti", "jaj", "ptb")


class MissingSource(RuntimeError):
    """The owner's Bloodborne files (or a fixture) are not available."""


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def roster(path=None):
    return read_json(path or ROSTER)


def model(key, path=None):
    for m in roster(path)["models"]:
        if m["key"] == key or m["id"] == key:
            return m
    raise KeyError(f"{key} is not in the Bloodborne roster")


def characters(m):
    """Every source character a roster entry may need: main, variants, phase models, unconfirmed candidates."""
    src = m["source"]
    ids = [src["chr"], *src.get("variants", []), *src.get("candidates", [])]
    ids += [p["chr"] for p in m.get("phases", []) if p.get("chr")]
    return list(dict.fromkeys(ids))


def configured_dir(cli=None):
    if cli:
        return Path(cli)
    if os.environ.get("BB_GAME_DIR"):
        return Path(os.environ["BB_GAME_DIR"])
    local = ROOT / ".local/bloodborne.json"
    if local.exists():
        value = read_json(local).get("game_dir")
        if value:
            return Path(value)
    return None


def locate(cli=None):
    """(title dir, data dir) of the configured dump. data dir holds chr/, param/, ... (dvdroot_ps4)."""
    base = configured_dir(cli)
    if base is None:
        raise MissingSource("No Bloodborne dump configured: pass --game-dir, set BB_GAME_DIR or write "
                            ".local/bloodborne.json {\"game_dir\": \"<folder with eboot.bin>\"}")
    base = base.resolve()
    if not base.is_dir():
        raise MissingSource(f"{base} does not exist")
    def has_data(d):
        return (d / "chr").is_dir() and (d / "param").is_dir()
    if has_data(base / "dvdroot_ps4"):
        return base, base / "dvdroot_ps4"
    if has_data(base):  # pointed at dvdroot_ps4 itself (title folder is its parent) or at a flat copy
        return (base.parent if base.name.lower() == "dvdroot_ps4" else base), base
    raise MissingSource(f"{base} has no dvdroot_ps4/chr + param folders (expected the dump's title folder)")


def is_fixture(title_dir):
    return (Path(title_dir) / "FIXTURE.json").exists()


def read_sfo(path):
    """PS4 param.sfo (PSF): {key: value}. Used for TITLE_ID / APP_VER / VERSION / CATEGORY."""
    d = Path(path).read_bytes()
    magic, _version, key_start, data_start, count = struct.unpack_from("<4sIIII", d, 0)
    if magic != b"\0PSF":
        raise ValueError(f"{path}: not a PSF file")
    out = {}
    for i in range(count):
        key_off, fmt, length, _max_len, data_off = struct.unpack_from("<HHIII", d, 20 + 16 * i)
        key = d[key_start + key_off:d.index(b"\0", key_start + key_off)].decode()
        raw = d[data_start + data_off:data_start + data_off + length]
        out[key] = struct.unpack("<I", raw[:4])[0] if fmt == 0x0404 else raw.rstrip(b"\0").decode("utf-8", "replace")
    return out


def write_sfo(path, values):
    """Inverse of read_sfo (fixtures only): str -> utf-8 (0x0204), int -> u32 (0x0404)."""
    keys = sorted(values)
    key_table, data, index = b"", b"", b""
    for k in keys:
        v = values[k]
        raw = struct.pack("<I", v) if isinstance(v, int) else v.encode() + b"\0"
        size = len(raw) if isinstance(v, int) else (len(raw) + 3) & ~3
        index += struct.pack("<HHIII", len(key_table), 0x0404 if isinstance(v, int) else 0x0204, len(raw), size, len(data))
        key_table += k.encode() + b"\0"
        data += raw.ljust(size, b"\0")
    key_table = key_table.ljust((len(key_table) + 3) & ~3, b"\0")
    key_start = 20 + len(index)
    blob = struct.pack("<4sIIII", b"\0PSF", 0x101, key_start, key_start + len(key_table), len(keys)) + index + key_table + data
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_bytes(blob)


def dictionary():
    """Smithbox's list of every file in the PS4 game: paths relative to dvdroot_ps4 ('/chr/c5000.chrbnd.dcx')."""
    return [e["Path"] for e in read_json(DICTIONARY)["Entries"]]


def aliases():
    return {e["ID"]: e["Name"] for e in read_json(ALIASES)}


def nrtool(*args, log=None, check=True, cwd=ROOT):
    """Run NrTool; output goes to log (if given) and is returned."""
    if not TOOL.exists():
        raise FileNotFoundError(f"{TOOL} missing: dotnet build -c Release -o bin/out in tools/NrTool")
    result = subprocess.run([str(TOOL), *map(str, args)], cwd=cwd, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
    if log:
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        Path(log).write_text(f"$ NrTool {' '.join(map(str, args))}\n{result.stdout}\n{result.stderr}", encoding="utf-8")
    if check and result.returncode != 0:
        tail = (result.stderr or result.stdout).strip().splitlines()[-3:]
        raise RuntimeError(f"NrTool {args[0]} failed: {' | '.join(tail)}")
    return result.stdout


def game_running():
    out = subprocess.run(["tasklist"], capture_output=True, encoding="utf-8", errors="replace").stdout
    return re.search(r"^nightreign\.exe", out, re.I | re.M) is not None
