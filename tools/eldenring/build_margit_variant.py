"""Restore Margit's original AI on the already installed c8740 source assets.

This encounter-only variant leaves the owner's shelved Morgott import and all
existing ER AI files unchanged. New rows use the combined append-only builder.
"""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

from install_bosslab import closed
from lua_bindings import build_bundle
from repair_ai import bindings
from source_data import SourceParams
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
GOAL, NPC, THINK = 600061, 1121300014, 1121300000


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf8")


def build(install=False):
    if install:
        closed()
    work = ROOT / "extracted/eldenring/margit_variant" / datetime.now().strftime("%Y%m%d-%H%M%S")
    work.mkdir(parents=True)
    source = ROOT / "extracted/eldenring/source/files/script/213000_battle.luabnd.dcx"
    identities = json.loads((ROOT / "content/eldenring/runtime_ids.json").read_text())
    battle = {int(k):v for k,v in identities["battle_goals"].items()}
    logic = {int(k):v for k,v in identities["logic_goals"].items()}
    if any(value == GOAL for key,value in battle.items() if key != 213000):
        raise ValueError("Margit private goal collides with an existing ER binding")
    battle[213000] = GOAL
    battle[213001] = 610061  # source after-attack goal is registered by this same bundle
    raw, edits = build_bundle(source, 213000, GOAL, "battle", battle, logic)
    staged = work / f"{GOAL:06d}_battle.luabnd.dcx"
    staged.write_bytes(raw)
    checked = bindings(Binder.from_path(staged))
    if checked["missing_names"] or GOAL not in checked["defined_goal_constants"].values() or 610061 not in checked["defined_goal_constants"].values() or checked["unresolved_private_goals"]:
        raise ValueError("Margit AI export/constant validation failed")
    if bindings(Binder.from_path(source))["instructions"] != checked["instructions"]:
        raise ValueError("Original Margit AI instructions changed")
    params = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    npc = params.fields("NpcParam",21300014)
    # Preserve the imported model's private behavior variation and hitboxes;
    # source Margit supplies its own HP, costume/start state and area correction.
    fields = {k:v for k,v in npc.items() if k.startswith("modelDispMask") or k.startswith("spEffectID")}
    fields.update(hp=npc["hp"], getSoul=0, teamType=6)
    think = params.fields("NpcThinkParam",21300000)
    allowed = json.loads((ROOT / "extracted/nightreign/installed_params/NpcThinkParam.json").read_text())["rows"][0]["fields"]
    think = {k:v for k,v in think.items() if k in allowed}
    think.update(logicId=logic[10000], battleGoalID=GOAL)
    spec = dict(rows=[dict(param="NpcParam",id=NPC,copy_from=1121300534,name="Authored Margit source variant",set=fields),
                      dict(param="NpcThinkParam",id=THINK,copy_from=1121300500,name="Authored Margit original AI",set=think)])
    write(work / "rows.json",spec)
    receipt = dict(installed=False, source=str(source.relative_to(ROOT)), source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
                   model="c8740", goal=GOAL, npc=NPC, think=THINK, relocations=edits, validation=checked)
    write(work / "receipt.json",receipt)
    if install:
        target = ROOT / "mod/script" / staged.name
        if target.exists():
            raise ValueError("Refusing to overwrite existing Margit AI; inspect its prior receipt first")
        closed()
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(staged,target)
        try:
            subprocess.run([sys.executable,str(ROOT / "tools/convert/build_sekiro_regulation.py"),"--append-only",str(work / "rows.json"),"--install"],cwd=ROOT,check=True)
        except BaseException:
            if target.read_bytes() == raw:
                target.unlink()
            raise
        path = ROOT / "bosses/Nightreign/Margit/boss.json"
        definition = json.loads(path.read_text())
        definition.update(status="IMPLEMENTED_PENDING_USER_TEST",origin="import",native_assets=False,
                          spawn=dict(model="c8740",npc_param=NPC,think_param=THINK,chara_init_param=-1),
                          notes="Original Margit goal213000 relocated to private goal600061, with source NPC21300014 costume/HP/start effects and existing original ER c8740 model/TAE/attack assets. Intro20000 from event10002860. Existing shelved Morgott and other imported AI files are unchanged. No source progression/music/cutscene flags are written; owner combat test pending.")
        write(path,definition)
        path = ROOT / "data/enemies.json"
        catalog = json.loads(path.read_text())
        next(e for e in catalog["entries"] if e["id"]==definition["id"])["status"] = definition["status"]
        write(path,catalog)
        # Preserve the variant on future combined roster and ER AI rebuilds.
        write(ROOT / "extracted/sekiro/roster_specs/cEldenRingMargit.json",spec)
        identities["battle_goals"]["213000"] = GOAL
        identities["after_attack_goals"]["213001"] = 610061
        write(ROOT / "content/eldenring/runtime_ids.json",identities)
        integration = ROOT / "extracted/eldenring/integration"
        native = json.loads((integration / "native_package.json").read_text())
        native["ai_goal_map"]["213000"] = GOAL
        native["think_map"]["21300000"] = THINK
        write(integration / "native_package.json",native)
        partial = json.loads((integration / "installed_partial.json").read_text())
        partial["files"]["mod/script/"+staged.name] = hashlib.sha256(raw).hexdigest()
        write(integration / "installed_partial.json",partial)
        receipt.update(installed=True,installed_sha256=hashlib.sha256(raw).hexdigest())
        write(work / "receipt.json",receipt)
    print(work)


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install",action="store_true")
    build(parser.parse_args().install)
