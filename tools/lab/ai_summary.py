"""Compact view of an import-table AI config: attacks, selection bands, cooldowns, reposition odds.

    python tools/lab/ai_summary.py bosses/DarkSouls3/Yhorm/ai.json [more ai.json ...]

Per attack id: clip, min-max range, flags (ranged / close_ok / combo), then each band's weights as a share of the
band total, so "spam" (one clip taking most of a band) is visible at a glance. Read only.
"""
import json
import re
import sys
from pathlib import Path


def load(path):
    return json.loads(re.sub(r"^\s*//.*$", "", Path(path).read_text(encoding="utf-8"), flags=re.M))


def summary(path):
    a = load(path)
    print(f"== {path}")
    print(f"   idle {a.get('idle')} walk {a.get('walk')} run {a.get('run')} run_distance {a.get('run_distance')} "
          f"recover {a.get('recover_time')} offset {a.get('distance_offset_m', 0)}")
    rep = a.get("reposition", {})
    print(f"   reposition {rep}  odds {a.get('reposition_odds')}")
    for k, v in a["attacks"].items():
        flags = [f for f in ("ranged", "close_ok") if v.get(f)]
        if v.get("combo", -1) != -1:
            flags.append(f"combo->{v['combo']}@{v.get('combo_chance')}")
        if v.get("combo_branches"):
            flags.append(f"branches {[(b['chance'], b['clips']) for b in v['combo_branches']]}")
        if v.get("effects"):
            flags.append(f"effects {[e['kind'] for e in v['effects']]}")
        print(f"   {k:>8} clip {v['animation']:>8}  {v['min']:>5}-{v['max']:<6} {' '.join(flags)}")
    for b in a.get("bands", []):
        tot = sum(b["weights"].values()) or 1
        parts = ", ".join(f"{k}:{w * 100 // tot}%" for k, w in sorted(b["weights"].items(), key=lambda x: -x[1]))
        print(f"   band >= {b['min_dist']} m: {parts}")
    if a.get("source_cooldowns"):
        print(f"   cooldowns {a['source_cooldowns']}")
    if a.get("source_cooldown_weights"):
        print(f"   cooled weights {a['source_cooldown_weights']}")
    for key in ("heal", "hit_escape", "rear_attacks", "phases", "stagger", "low_hp_variant", "leap"):
        if key in a:
            print(f"   {key}: {json.dumps(a[key])[:200]}")


if __name__ == "__main__":
    for p in sys.argv[1:]:
        summary(p)
