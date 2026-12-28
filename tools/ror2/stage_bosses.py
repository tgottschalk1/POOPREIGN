"""Which stages a RoR2 teleporter boss really spawns on, and the boss track each stage plays (read-only).
stage_bosses.py -> extracted/ror2/stage_bosses.json: {scene: {bossTrack, stageOrder, champions: {card: [dccs, weight]}}}"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ror2_unity as U, UnityPy
files = [str(p) for p in U.AA.glob("ror2-*.bundle") if p.stat().st_size < 60_000_000] + [str(p) for p in U.AA.glob("calmwater_monoscripts_*.bundle")]
want = ("SceneDef", "MusicTrackDef", "DirectorCardCategorySelection", "DccsPool", "FamilyDirectorCardCategorySelection", "CharacterSpawnCard")
env = UnityPy.load(*files)
out = {w: {} for w in want}
for o in env.objects:
    if o.type.name != "MonoBehaviour": continue
    try:
        m = o.read(check_read=False); n = m.m_Script.read().m_ClassName
    except Exception: continue
    if n in out:
        try: out[n][f"{o.assets_file.name}:{o.path_id}"] = {"name": m.m_Name, "tree": o.read_typetree(), "ext": [e.path for e in o.assets_file.externals]}
        except Exception as e: out[n][f"{o.assets_file.name}:{o.path_id}"] = {"name": m.m_Name, "err": str(e)[:80]}
Path("extracted/ror2/stage_raw.json").write_text(json.dumps(out, default=lambda x: str(x)), encoding="utf8")
print({k: len(v) for k, v in out.items()})
