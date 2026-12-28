"""Export a DARK SOULS REMASTERED character's combat data (NpcParam, its BehaviorParam rows and the AtkParam_Npc rows
they reference) as JSON for the Nightreign param builder.

    python ds1_combat_export.py <npc param id> <behavior variation id> <out.json>
"""
import json
import sys
import os
from pathlib import Path

from soulstruct.darksouls1r.params import GameParamBND
from ds1_bullet_dependencies import collect as collect_bullets

GP = Path(os.environ.get("DS1_GAME_DIR", r"C:\Program Files (x86)\Steam\steamapps\common\DARK SOULS REMASTERED")) / "param/GameParam/GameParam.parambnd.dcx"


def row_dict(row):
    """internal (paramdef) field name -> value, numbers only"""
    out = {}
    values = row.get_binary_field_values()  # nickname -> value, same order as get_internal_names()
    for name, nick in zip(row.get_internal_names(), row.get_binary_field_names()):
        v = values[nick]
        name = name.split("[")[0].split(":")[0].strip()
        if isinstance(v, bool):
            v = int(v)
        if isinstance(v, (int, float)):
            out[name] = v
    return out


def main(npc_id, variation, out):
    npc_id, variation = int(npc_id), int(variation)
    g = GameParamBND.from_path(GP)
    npc = g.Characters[npc_id]
    behaviors = {}
    attacks = {}
    for rid, row in g.NonPlayerBehaviors.items():
        if 200000000 + variation * 1000 <= rid < 200000000 + (variation + 1) * 1000:  # "2" + variation + judge
            behaviors[rid] = row_dict(row)
            if behaviors[rid].get("refType") == 0:
                ref = behaviors[rid]["refId"]
                try:
                    attacks[ref] = row_dict(g.NonPlayerAttacks[ref])
                except (KeyError, IndexError):
                    print(f"behaviour {rid}: attack row {ref} missing")
    roots = [row['refId'] for row in behaviors.values() if row.get('refType') == 1]
    projectiles = collect_bullets(roots, lambda rid: row_dict(g.Bullets[rid]),
                                 lambda rid: row_dict(g.NonPlayerAttacks[rid]))
    Path(out).write_text(json.dumps({"npc": row_dict(npc), "behaviors": behaviors,
                                   "attacks": attacks, "projectile_dependencies": projectiles}, indent=1, default=str))
    print(f"npc {npc_id}: {len(behaviors)} behaviour rows, {len(attacks)} attack rows -> {out}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
