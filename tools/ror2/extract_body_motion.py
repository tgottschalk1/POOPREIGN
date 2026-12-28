"""Add RoR2's CharacterDirection and AimAnimator settings to existing extractions (extracted/ror2/<key>/gameplay.json
"direction" / "aim_animator"), as ror2_extract.py now does at extraction (ror2_extract.motion_components), without
re-extracting the whole character.
    tools/.venv/Scripts/python.exe tools/ror2/extract_body_motion.py [key...]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ror2"))
import ror2_extract as rx  # noqa: E402
import ror2_unity as u  # noqa: E402


def main(keys):
    roster = rx.roster()
    keys = keys or [k for k in roster if (rx.OUT / k / "gameplay.json").exists()]
    for key in keys:
        cfg = roster[key]
        path = rx.OUT / key / "gameplay.json"
        env = u.load(*cfg["bundles"], extra=[*u.AA.glob("static_monolith_skindefparams_*.bundle")])
        body = u.find_prefab(env, cfg["body"])
        mdl = next(go for go, _ in u.walk(body) if go.m_Name == cfg["mdl"])
        add = rx.motion_components(u.scripts(body), u.scripts(mdl))
        g = json.loads(path.read_text())
        g.update(add)
        path.write_text(json.dumps(g, indent=1, default=str))
        print(key, json.dumps(add)[:400], flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
