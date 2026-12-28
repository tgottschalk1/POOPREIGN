"""Dump the DARK SOULS REMASTERED GameParam tables as JSON (read-only), once, for fast offline analysis.

    tools/.venv/Scripts/python.exe tools/ds1/dsr_params_dump.py [--force]

Writes extracted/dsr/params/<Table>.json = {"table": name, "rows": {id: {"name": str, "fields": {internal: value}}}}.
Field names are the paramdef internal names (the same names tools/convert/ds1_combat_export.py uses). The source
GameParam is only read; output stays in the ignored extracted/ folder.
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/convert"))
OUT = ROOT / "extracted/dsr/params"
TABLES = ("Characters", "NonPlayerBehaviors", "NonPlayerAttacks", "Bullets", "SpecialEffects", "SpecialEffectVisuals",
          "AI", "Throws", "Knockbacks", "Ragdolls", "Spells", "Weapons", "Armor", "Rings", "Goods", "PlayerBehaviors",
          "PlayerAttacks", "CoolTime", "Movement", "Skeletons", "Players", "Cameras", "Terrains", "Objects",
          "ObjectActivations")


def load():
    """{table: {id: {"name", "fields"}}} from the dump (dumping first when absent)."""
    if not (OUT / "Characters.json").exists():
        dump()
    return {t: {int(k): v for k, v in json.loads((OUT / f"{t}.json").read_text(encoding="utf-8"))["rows"].items()}
            for t in TABLES if (OUT / f"{t}.json").exists()}


def table(name):
    if not (OUT / f"{name}.json").exists():
        dump()
    return {int(k): v for k, v in json.loads((OUT / f"{name}.json").read_text(encoding="utf-8"))["rows"].items()}


def dump(force=False):
    from ds1_combat_export import GP, row_dict
    from soulstruct.darksouls1r.params import GameParamBND
    OUT.mkdir(parents=True, exist_ok=True)
    g = GameParamBND.from_path(GP)
    for name in TABLES:
        path = OUT / f"{name}.json"
        if path.exists() and not force:
            continue
        param = getattr(g, name, None)
        if param is None:
            continue
        rows = {}
        for rid, row in param.items():
            try:
                rows[str(rid)] = {"name": getattr(row, "Name", "") or "", "fields": row_dict(row)}
            except Exception as error:  # a row the paramdef cannot decode: record it rather than hide it
                rows[str(rid)] = {"name": "", "fields": {}, "error": str(error)}
        path.write_text(json.dumps({"table": name, "source": str(GP), "rows": rows}, ensure_ascii=False), encoding="utf-8")
        print(f"{name}: {len(rows)} rows -> {path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    dump(parser.parse_args().force)
