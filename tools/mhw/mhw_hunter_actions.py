"""Great Sword action -> motion table from a reference-lab session (hunter actions forced one by one).

Lab session (docs/MHW_GREATSWORD.md): `hunterweapon 0 1` (the game's own Player:ChangeWeapon), `hunterdump` (action
classes: nHmAction::Wp00::cCharge ...), then per action `record on a<id>` + `hunterforce 3 <id>`; the recorder logs
every motion the hunter starts ("hanim": LMT bank, motion, interpolation frames, current action).

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hunter_actions.py <session.jsonl>
      -> extracted/mhw/hunter/wp00_actions.json {action id: {"name", "motions": [[bank, motion, inter], ...]}}
Bank numbers are the hunter's loaded LMT list order (not file names); wp00 motions are the bank that holds them.
"""
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]


def main():
    session = Path(sys.argv[1])
    names, out = {}, {}
    for line in session.read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e.get("ev") == "hactionname" and e["set"] == 3:
            names[e["id"]] = e["name"].replace("nHmAction::", "").replace("Wp00::", "")
        if e.get("ev") == "hanim" and re.fullmatch(r"a\d+", e.get("label", "")):
            aid = int(e["label"][1:])
            out.setdefault(aid, {"name": names.get(aid, "?"), "motions": []})
            m = [e["lmt"], e["motion"], round(e["inter"], 1), e["action"]]
            if not out[aid]["motions"] or out[aid]["motions"][-1][:2] != m[:2]:
                out[aid]["motions"].append(m)
    dest = ROOT / "extracted/mhw/hunter/wp00_actions.json"
    dest.write_text(json.dumps({str(k): v for k, v in sorted(out.items())}, indent=1))
    for k, v in sorted(out.items()):
        print(k, v["name"], [tuple(m[:2]) for m in v["motions"]][:6])


if __name__ == "__main__":
    main()
