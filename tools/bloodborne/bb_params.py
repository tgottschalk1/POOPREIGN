"""Nightreign param rows for one Bloodborne boss from its actual source params (NrTool source-param-export, BB schema).

    tools/.venv/Scripts/python.exe tools/bloodborne/bb_params.py export <params dir> [--game-dir DIR]
    (rows are built by build_bb_enemy.py through variant_rows())

Row selection and layout are the Sekiro importer's (tools/convert/sekiro_params.py: NpcParam / NpcThinkParam copies of
the native donor, every BehaviorParam judge the played clips emit, AtkParam_Npc hit spheres / damage / poise damage,
Bullet physics with native stand-in visuals). Bloodborne differences applied here:
  - its own id namespace: attacks / bullets at BB_ATK_BASE + source id (Sekiro and RoR2 use 600000000, HK 684217000);
    NPC rows 60000000 + model * 1000 as for every import (Bloodborne models are c6200-c6299)
  - knockback from Bloodborne's AtkParam.knockbackDist (Sekiro reads knockbackDist_DirectHit)
  - Bloodborne-only mechanics are reported, not dropped: NpcParam part damage rates / weak part (limb breaks), rally
    (AtkParam atkRegainHp / regainable*), and the status build-up of SpEffects the attacks apply (slow poison, ...).
    They feed the controller / reviewed 'hit_effects', exactly as Sekiro's Mist Noble enfeeble does.
"""
import argparse
from contextlib import contextmanager
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "convert"))
import sekiro_params  # noqa: E402
from bb_common import OUT, locate, nrtool  # noqa: E402

BB_ATK_BASE = 720000000
PARAMS = ("NpcParam", "NpcThinkParam", "MoveParam", "BehaviorParam", "AtkParam_Npc", "Bullet", "SpEffectParam")
STATUS_FIELDS = ("poizonAttackPower", "diseaseAttackPower", "bloodAttackPower", "curseAttackPower", "freezeAttackPower",
                 "registPoizonChangeRate", "fixedDamage", "slipDamage", "effectEndurance")


def export(params_dir, game_dir=None):
    """Every row of the params the importer reads, as source-param-export JSON (sekiro_params.table format)."""
    _, data = locate(game_dir)
    binder = data / "param/gameparam/gameparam.parambnd.dcx"
    params_dir = Path(params_dir)
    params_dir.mkdir(parents=True, exist_ok=True)
    done = []
    for name in PARAMS:
        try:
            nrtool("source-param-export", binder, "BB", name, ".*", params_dir / f"{name}.json", log=params_dir / f"{name}.log")
            done.append(name)
        except RuntimeError as ex:
            print(f"WARNING {name}: {ex}")
    return done


@contextmanager
def source(params_dir):
    """sekiro_params reading Bloodborne tables in the Bloodborne namespace; restored afterwards."""
    saved = (sekiro_params.PARAMS, sekiro_params.ATK_BASE, dict(sekiro_params._cache))
    sekiro_params.PARAMS, sekiro_params.ATK_BASE = Path(params_dir), BB_ATK_BASE
    sekiro_params._cache.clear()
    try:
        yield sekiro_params
    finally:
        sekiro_params.PARAMS, sekiro_params.ATK_BASE = saved[0], saved[1]
        sekiro_params._cache.clear()
        sekiro_params._cache.update(saved[2])


def variant_rows(params_dir, v, model, tae, clips_used):
    """(rows, info) for one boss variant; v as for sekiro_params.variant_rows (npc, kind, size, index, name...)."""
    with source(params_dir) as sp:
        rows, info = sp.variant_rows(v, model, tae, clips_used)
        attacks = sp.table("AtkParam_Npc")
        npc = sp.table("NpcParam")[v["npc"]]
        effects = sp.table("SpEffectParam") if (Path(params_dir) / "SpEffectParam.json").exists() else {}
    statuses, rally = {}, {}
    for row in rows:
        row["name"] = row.get("name", "").replace("Sekiro", "Bloodborne")
        if row["param"] != "AtkParam_Npc" or row["id"] < BB_ATK_BASE:
            continue
        a = attacks.get(row["id"] - BB_ATK_BASE)
        if a is None:
            continue
        row["set"]["knockbackDist"] = a.get("knockbackDist", 0)
        for i in range(5):
            effect = effects.get(a.get(f"spEffectId{i}", -1))
            if effect and any(effect.get(f, 0) for f in STATUS_FIELDS):
                statuses[a[f"spEffectId{i}"]] = {f: effect[f] for f in STATUS_FIELDS if effect.get(f, 0)}
        if a.get("atkRegainHp", 0) or a.get("regainableSlotId", 0):
            rally[row["id"] - BB_ATK_BASE] = {k: a.get(k, 0) for k in ("atkRegainHp", "regainableSlotId", "regainableTimeScale",
                                                                       "regainableHpRateScale", "wepRegainHpScale")}
    info["bloodborne"] = {
        "part_damage": {k: npc[k] for k in npc if k.startswith("partsDamageRate") or k == "weakPartsDamageRate"},
        "move_param": npc.get("moveAnimId"),
        "status_effects": statuses, "rally_attacks": rally,
        "note": "Part damage, rally and status build-up are Bloodborne mechanics without a native row: listed for the "
                "controller / reviewed hit_effects, not invented as Nightreign rows."}
    return rows, info


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=["export"])
    p.add_argument("params_dir", nargs="?", default=str(OUT / "params"))
    p.add_argument("--game-dir")
    a = p.parse_args()
    print(f"exported {export(a.params_dir, a.game_dir)} -> {a.params_dir}")


if __name__ == "__main__":
    main()
