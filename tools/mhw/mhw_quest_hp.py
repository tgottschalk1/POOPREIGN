"""Each imported MHW monster's real in-quest HP (solo) from mhw.poedb.tw quest pages (data mined from the game's quest
files): the monster's FIRST quest - the lowest-rank quest that hunts it (challenge / arena / special-arena / event
quests skipped). Base HP alone hides MHW's per-quest health multiplier (an MR Rajang's base HP is below a LR Great
Jagras's), so this is how the monsters compare when they are actually fought. Used by the HP scaling (owner
2026-11-30: Radobaan = Magma Wyrm Makar's HP, the rest relative as in MHW), see docs/MHW_HP_SCALING.md.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_quest_hp.py        (fetch once into extracted/mhw/poedb/quests, print)
"""
import html as htmllib
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "extracted/mhw/poedb"
QCACHE = CACHE / "quests"
OUT = ROOT / "data/mhw_quest_hp.json"
SKIP = re.compile(r"Learning the Clutch|Challenge|Arena|Special|Event|Slay|Satsui|Arch-Tempered|Tempered|Extreme|SDF|Opera|Bolero|Recess|Warfare|Throwdown|Triple|Twin", re.I)
RANK = {"": 0, "M": 100}
# the story quest that introduces the monster where the first listed one is a side quest it merely appears in
PREFER = {"great_jagras": "00103"}  # The Great Jagras Hunt (00102 "A Kestodon Kerfuffle" only has it as an extra)


def quests(key):
    h = (CACHE / f"{key}.html").read_text(encoding="utf8", errors="replace")
    i = h.find(">Quest <small>")
    seg = h[i:i + 80000]
    out = []
    for star, href, qid, name in re.findall(r"<tr><td>(M?★\d+)</td><td>.*?href='(/eng/quest/(\d+)/[^']*)'>([^<]*)</a>", seg):
        rank = RANK["M" if star.startswith("M") else ""] + int(star.lstrip("M★"))
        out.append({"star": star, "rank": rank, "id": qid, "name": htmllib.unescape(name), "href": href})
    return out


def quest_hp(q):
    QCACHE.mkdir(parents=True, exist_ok=True)
    path = QCACHE / f"{q['id']}.html"
    if not path.exists() or path.stat().st_size < 5000:
        subprocess.run(["curl", "-sL", "-A", "Mozilla/5.0", "-o", str(path), "https://mhw.poedb.tw" + q["href"]], check=True)
    t = re.sub(r"<[^>]+>", "|", path.read_text(encoding="utf8", errors="replace"))
    t = re.sub(r"\s*\|(\s*\|)*\s*", "|", t)
    # rows: Name|solo|Size|Health|Damage|...
    return {htmllib.unescape(n): (int(hp), float(part) / 100)
            for n, hp, part in re.findall(r"\|([^|]+)\|solo\|[^|]*%\|(\d+)\|[\d.]+%\|([\d.]+)%\|", t)}


def main():
    names = {p.stem: None for p in CACHE.glob("*.html")}
    result = {}
    for key in sorted(names):
        base = json.loads((CACHE / f"{key}.json").read_text()) if (CACHE / f"{key}.json").exists() else {}
        qs = sorted(quests(key), key=lambda q: (q["rank"], q["id"]))
        pick = next((q for q in qs if q["id"] == PREFER.get(key)), None) or             next((q for q in qs if not SKIP.search(q["name"])), qs[0] if qs else None)
        if not pick:
            print(key, "no quest"); continue
        hps = quest_hp(pick)
        disp = key.replace("_", " ")
        hp, part = next((v for n, v in hps.items() if n.lower().replace("'", "").replace("-", " ") == disp.replace("'", "")
                   or n.lower().replace("'", "").replace("-", " ").replace(" ", "") == disp.replace(" ", "")), (None, None))
        result[key] = {"quest_hp": hp, "part_hp_mult": part, "base_hp": base.get("hp"), "quest": f"{pick['star']} {pick['name']} ({pick['id']})",
                       "monsters_in_quest": {n: v[0] for n, v in hps.items()}}
        print(f"{key:14s} base {base.get('hp')!s:6s} quest {hp!s:7s} part x{part} {pick['star']:5s} {pick['name']}")
    OUT.write_text(json.dumps({"comment": __doc__.strip().splitlines()[0], "source": "https://mhw.poedb.tw quest pages (solo Health)",
                               "monsters": result}, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
