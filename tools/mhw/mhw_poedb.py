"""Monster part data from mhw.poedb.tw (community data mined from the game files; cited per monster): base HP and the
"Parts Broken" table (flinch value, cleave / sever value, kinsect extract colour), for think mode's part system.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_poedb.py [em101 ...]     (fetch + print the derived parts)

Pages are cached raw in extracted/mhw/poedb/<slug>.html (fetched once). poedb fills part names in with JavaScript, so
the rows come as part ids in MHW's part order; names are derived (ESTIMATE, documented in docs/MHW_MONSTER_AI.md):
first Red row = head (front), Green = tail (back; severable when its cleave value > 15), White = wings (left / right)
for flying monsters and legs (under) otherwise, Orange: the largest = body, for flyers the smallest = legs. Breaks:
head / wings at 2 flinches, tail sever at the cleave value (or 3 flinches), as on Rathalos (v8). The anger rows are
printed next to our own .dtt_agr reading as a cross-check.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/mhw"))
import mhw_roster  # noqa: E402

CACHE = ROOT / "extracted/mhw/poedb"
URL = "https://mhw.poedb.tw/eng/monster/{}/{}"  # MonsterType / name as poedb links it


def slug(e):
    from urllib.parse import quote
    return quote(e["name"])  # poedb's own links: spaces %20, apostrophe %27 ("Great_Jagras" is a stub page)


def page(e):
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{e['key']}.html"
    if not path.exists() or path.stat().st_size < 5000:
        subprocess.run(["curl", "-sL", "-A", "Mozilla/5.0", "-o", str(path), URL.format(e["game_id"], slug(e))], check=True)
    return path.read_text(encoding="utf8", errors="replace")


def parse(html):
    out = {"hp": None, "parts": [], "anger": {}}
    m = re.search(r"Base\s*HP</t[hd]>\s*<td>\s*([\d,]+)", html) or re.search(r"HP</th><td>([\d,]+)", html)
    if m:
        out["hp"] = int(m.group(1).replace(",", ""))
    i = html.find("Parts Broken")
    if i >= 0:
        body = html[i:html.find("</table>", i)]
        for row in re.findall(r"<tr>(.*?)</tr>", body, re.S):
            cells = re.findall(r"<td>(.*?)</td>", row, re.S)
            if len(cells) < 4:
                continue
            pid = re.search(r"data-part-id='(\d+)'", cells[0])
            name = re.sub(r"<[^>]+>", "", cells[0]).strip()
            colour = re.sub(r"<[^>]+>", "", cells[3]).strip()
            nums = lambda c: [int(x) for x in re.findall(r"\d+", re.sub(r"<[^>]+>", " ", c))]
            fl = nums(cells[1])
            out["parts"].append({"id": int(pid.group(1)) if pid else None, "name": name or None, "flinch": fl[0] if fl else None,
                                 "cleave": nums(cells[2]), "colour": colour})
    j = html.find("TriggerDamage")
    if j >= 0:
        seg = re.sub(r"<[^>]+>", "|", html[j - 200:j + 1500])
        for key in ("TriggerDamage", "Duration", "SpeedMultiplier", "DamageMultiplier", "DefenseMultiplier"):
            mm = re.search(key + r"\|+([^|]+)", seg)
            if mm:
                out["anger"][key] = mm.group(1).strip()
    return out


def derive(em, data, flies):
    """poedb rows -> think-mode parts (see the module doc: names are an ESTIMATE from part order and colours)."""
    rows = [r for r in data["parts"] if r["flinch"]]
    if not rows:
        return []
    named = {(r["name"] or "").lower(): r for r in rows}
    red = [r for r in rows if r["colour"] == "Red"]
    # a named row wins over the colour rule (Rajang's tail is Orange, Fatalis names every part)
    green = [named["tail"]] if "tail" in named else [r for r in rows if r["colour"] == "Green"]
    white = [r for r in rows if r["colour"] == "White"]
    orange = [r for r in rows if r["colour"] == "Orange"]
    parts = []
    head = named.get("head") or (red[0] if red else rows[0])
    parts.append({"name": "head", "flinch": head["flinch"], "break": 2 * head["flinch"], "zone": "front", "reaction": "head_break"})
    if green:
        t = green[-1]
        sever = max([c for c in t["cleave"] if c > 15], default=0)
        parts.append({"name": "tail", "flinch": t["flinch"], "break": sever or 3 * t["flinch"], "zone": "back",
                      "reaction": "tail_break" if sever else ""})
    rest = [r for r in red + orange if r is not head]
    if white and flies:
        w = named["wings"]["flinch"] if "wings" in named else max(x["flinch"] for x in white)
        parts += [{"name": "wing_l", "flinch": w, "break": 2 * w, "zone": "left", "thk_part": 2},
                  {"name": "wing_r", "flinch": w, "break": 2 * w, "zone": "right", "thk_part": 3}]
        if orange:
            parts.append({"name": "legs", "flinch": min(x["flinch"] for x in orange), "zone": "under"})
    elif white:
        parts.append({"name": "legs", "flinch": max(x["flinch"] for x in white), "zone": "under"})
    if rest:
        parts.append({"name": "body", "flinch": max(x["flinch"] for x in rest), "zone": "body"})
    for p in parts:
        if not p.get("reaction"):
            p.pop("reaction", None)
    return parts


if __name__ == "__main__":
    ems = sys.argv[1:] or [r[2] for r in mhw_roster.ROSTER]
    for em in ems:
        e = mhw_roster.entry(em)
        d = parse(page(e))
        print(e["name"], "hp", d["hp"], "anger", d["anger"])
        print("   rows", [(r["id"], r["name"], r["flinch"], r["cleave"], r["colour"]) for r in d["parts"]])
        (CACHE / f"{e['key']}.json").write_text(json.dumps(d, indent=1))


def think_parts(em, flies):
    """(hp_base, parts) for the think config, from the cached / fetched page."""
    e = mhw_roster.entry(em)
    d = parse(page(e))
    return d["hp"], derive(em, d, flies)
