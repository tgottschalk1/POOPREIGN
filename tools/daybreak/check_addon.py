"""Offline check of the assembled addon: every placed actor has its rows and model, every catalog entry can spawn."""
import json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import regulation as r
DST = Path(__import__("os").environ.get("POOPREIGN_DST", "C:/GameMashups/PoopreignDaybreak"))
p, _ = r.tables(DST/"mod"); P = {k: r.Raw(p[k]) for k in ("NpcParam", "NpcThinkParam")}
have = {f.name.lower() for d in (DST/"mod/chr", r.DB/"chr") for f in d.glob("c*.dcx")}
game = {m['model'] for m in json.loads((DST/"data/enemies.json").read_text(encoding="utf8"))["entries"] if m.get("model") and m.get("origin") == "existing"}
bad = []
man = json.loads((DST/"data/poopreign/native_manifest.json").read_text(encoding="utf8"))
n = 0
for e in man["encounters"]:
    if not any((q/"map/mapstudio"/f"{e['map']}.msb.dcx").exists() for q in (DST/"mod", r.DB)): bad.append(("map", e["slot"]))
    for m in e["members"]:
        n += 1
        if m["npc"] not in P["NpcParam"].by_id: bad.append(("npc row", e["slot"], m["npc"]))
        if m["think"] not in P["NpcThinkParam"].by_id: bad.append(("think row", e["slot"], m["think"]))
        if m["model"]+".chrbnd.dcx" not in have and m["model"] not in game: bad.append(("model", e["slot"], m["model"]))
seen = 0
for f in (DST/"bosses").rglob("boss.json"):
    text = re.sub(r"^\s*//.*$", "", f.read_text(encoding="utf8"), flags=re.M)   # boss files may carry // comments
    s = json.loads(text).get("spawn") or {}
    if s.get("npc_param", 0) > 0 and s["npc_param"] not in P["NpcParam"].by_id: bad.append(("boss.json npc", f.parent.name, s["npc_param"]))
    seen += 1
# the engine stops the game on purpose when a file inside a character archive does not start at a multiple of 16 (found 2026-12-24)
sys.path.insert(0, str(r.ROOT/"tools/eldenring"))
from binder_layout import align_bnd4
from soulstruct.dcx import decompress
MAGIC = (b"FLVE", b"TAE ", b"TPF\0", b"BND4", b"\x57\xe0\xe0\x57")
def crooked(raw):
    import struct
    from soulstruct.containers.core import BinderFlags
    d = decompress(raw)[0] if raw[:3] == b"DCX" else raw
    if d[:4] != b"BND4" or not align_bnd4(d)[1]: return 0
    flags = BinderFlags.from_byte(d[49], not bool(d[10])); size = struct.unpack_from("<Q", d, 32)[0]
    at, fmt = 16+(8 if flags.has_compression else 0), "<"+("Q" if flags.has_long_offsets else "I")
    starts = [struct.unpack_from(fmt, d, 0x40+i*size+at)[0] for i in range(struct.unpack_from("<i", d, 12)[0])]
    return sum(1 for s in starts if s % 16 and (d[s+4:s+8] == b"TAG0" or d[s:s+4] in MAGIC))   # small text entries are crooked in Daybreak's too
for f in (DST/"mod/chr").glob("*bnd.dcx"):
    if k := crooked(f.read_bytes()): bad.append(("alignment", f.name, k))
# the DLL plays the bosses' music from this list; without it, or without a file, the fight is silent
tracks = DST/"data/poopreign/music_status.json"
if not tracks.exists(): bad.append(("music", "no music_status.json: every imported boss is silent"))
else:
    songs = json.loads(tracks.read_text(encoding="utf8"))["tracks"]
    for k, v in songs.items():
        if not v.get("installed") or v.get("status") != "DECODED" or not (DST/"mod"/v["file"]).exists(): bad.append(("music", k, v["file"]))
    print(len(songs), "boss tracks")
# an online start without the redirector would take a modded game to the official servers
from build_addon import launcher_problems
bad += launcher_problems(DST)
print(len(man["encounters"]), "encounters,", n, "actors,", seen, "boss files; problems:", len(bad))
# definition files of enemies left to Daybreak stay in the folder but nothing can spawn them (not in the catalog)
live = {e["definition"].split("/")[-2] for e in json.loads((DST/"data/enemies.json").read_text(encoding="utf8"))["entries"] if e.get("definition")}
real = [b for b in bad if b[0] != "boss.json npc" or b[1] in live]
print("unused definitions of dropped enemies:", len(bad)-len(real), "| real problems:", len(real))
for b in real[:60]: print(b)
if real: sys.exit(1)
