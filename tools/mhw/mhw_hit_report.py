"""Before / after table of the MHW hit data: staged addon builds of 2026-12-23 against the newest build of each monster.

    tools/.venv/Scripts/python.exe tools/mhw/mhw_hit_report.py [em ...]
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mhw_hit_audit as audit  # noqa: E402
import mhw_hurt as hurt  # noqa: E402

CUT = "20261224"


def newest(em, new):
    found = []
    for p in (audit.ROOT / "extracted/mhw/build").glob("c67*/build_report.json"):
        if (p.parent.name.split("-")[1] >= CUT) == new:
            r = json.loads(p.read_text(encoding="utf8"))
            if r.get("model") == em and r.get("status") == "staged":
                found.append((p.parent.name, p.parent, r))
    return max(found, key=lambda f: f[0])[1:] if found else None


def row(em, work, report):
    a = audit.audit(em, work, report)
    src = hurt.source_capsules(em)
    c = hurt.coverage(src, hurt.bodies_of(work / "ragdoll_source.json", json.loads((work / "model.json").read_text())))
    return (f"{a['power_err_median']} / {a['power_err_max']} %", f"{a['wrong_reaction']} of {a['melee']}", a["same_blow_twice"],
            a["hurts_without_source_power"], f"{round(100 * c[0])} / {round(100 * c[1])} %")


if __name__ == "__main__":
    import mhw_col
    ems = sys.argv[1:] or [p.name for p in sorted(mhw_col.FILES.glob("em*")) if p.name not in ("em001", "em127")]
    print("| monster | damage error, median / max | wrong reaction | one blow, two hit lists | hurts at source power 0 | hurt volume covered / inside source |")
    print("|---|---|---|---|---|---|")
    for em in ems:
        pair = [newest(em, new) for new in (False, True)]
        cells = [row(em, *x) if x else ("-",) * 5 for x in pair]
        print(f"| {em} | " + " | ".join(f"{b} -> {a}" for b, a in zip(*cells)) + " |", flush=True)
