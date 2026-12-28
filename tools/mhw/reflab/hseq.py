"""Print the hunter's action / motion sequence per label from a MhwRefLab session (hframe lines).

    tools/.venv/Scripts/python.exe tools/mhw/reflab/hseq.py [session.jsonl] [label regex]
"""
import json, re, sys
from pathlib import Path
LAB = Path("C:/GameMashups/MHWRefLab/records")
path = Path(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].endswith(".jsonl") else max(LAB.glob("session-*.jsonl"), key=lambda p: p.stat().st_mtime)
pat = re.compile(sys.argv[-1]) if len(sys.argv) > 1 and not sys.argv[-1].endswith(".jsonl") else None
label, t0, prev, pads = None, 0, None, []
for line in path.read_text(encoding="utf8").splitlines():
    r = json.loads(line)
    if r["ev"] == "hlabel":
        label, t0, prev = r["label"], r["t"], None
        if not pat or pat.search(label): print(f"== {label}")
    elif r["ev"] == "pad" and label and (not pat or pat.search(label)) and r["b"] != "0000":
        pads.append(r["t"] - t0)
    elif r["ev"] == "hframe" and label and (not pat or pat.search(label)):
        k = (tuple(r["a"]), tuple(r["m"]))
        if k != prev:
            print(f"   {r['t'] - t0:6.3f}s action {r['a']} motion {r['m'][0]}:{r['m'][1]} frame {r['f']:.1f}/{r['mx']:.0f}")
            prev = k
