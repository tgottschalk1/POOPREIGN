"""Extract the samples of a DARK SOULS (REMASTERED) FSB4 bank (FMOD Ex) to files.

DSR character banks hold MP3 samples (mode 0x200); each sample's compressed bytes are plain MP3
frames written as <name>.mp3. Sample data is consecutive, each sample padded to 32 bytes and every MP3 frame padded to 4 bytes.
"""
import struct
import sys
from pathlib import Path


def samples(path):
    d = Path(path).read_bytes()
    magic, n, shdr, dsz, ver, mode = struct.unpack_from('<4sIIIII', d, 0)
    if magic != b'FSB4':
        raise ValueError(f'{path}: not FSB4')
    o, data = 48, 48 + shdr
    out = []
    for i in range(n):
        size, = struct.unpack_from('<H', d, o)
        name = d[o + 2:o + 32].split(b'\0')[0].decode()
        length, comp, loop_start, loop_end, smode, freq = struct.unpack_from('<IIIIII', d, o + 32)
        out.append({'name': name, 'mode': smode, 'freq': freq, 'samples': length, 'bytes': d[data:data + comp]})
        data += (comp + 31) // 32 * 32
        o += size
    if data != 48 + shdr + dsz:
        raise ValueError(f'{path}: sample layout mismatch ({data} != {48 + shdr + dsz})')
    return out


BITRATES = {1: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],      # MPEG1 L3
            0: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}       # MPEG2/2.5 L3
RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def unpad_mp3(raw):
    """FMOD pads every MP3 frame to a 4-byte boundary; rebuild a plain frame stream."""
    out, o = bytearray(), 0
    while o + 4 <= len(raw):
        h = raw[o:o + 4]
        if h[0] != 0xFF or h[1] & 0xE0 != 0xE0:
            o += 1
            continue
        version = (h[1] >> 3) & 3
        index, rate, pad = h[2] >> 4, (h[2] >> 2) & 3, (h[2] >> 1) & 1
        if version == 1 or index in (0, 15) or rate == 3:
            o += 1
            continue
        bitrate = BITRATES[1 if version == 3 else 0][index] * 1000
        hz = RATES[version][rate]
        size = (144 if version == 3 else 72) * bitrate // hz + pad
        out += raw[o:o + size]
        o = (o + size + 3) & ~3
    return bytes(out)


def extract(path, out_dir):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for s in samples(path):
        if not s['mode'] & 0x200:
            raise ValueError(f"{s['name']}: unsupported FSB4 codec mode {s['mode']:#x}")
        target = out_dir / (Path(s['name']).stem + '.mp3')
        target.write_bytes(unpad_mp3(s['bytes']))
        written[s['name']] = target.name
    return written


if __name__ == '__main__':
    print(extract(sys.argv[1], sys.argv[2]))
