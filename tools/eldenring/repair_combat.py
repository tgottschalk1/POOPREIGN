"""Isolate conflicting original attacks and their projectile dependency paths.

Existing native rows are retained. Only ER-owned behavior/projectile bindings
are amended, through the combined regulation builder and preserved package.
"""
import argparse
import json
from pathlib import Path
import re
import struct

from repair_params import ROOT, OUT, WORK, read, write, digest, tables, main as install_rows
from source_data import SourceParams

IDS = ROOT / "content/eldenring/combat_ids.json"


def project_row(source, table, name, old, attack_map, bullet_map):
    source_values = {k.split("[")[0]: v for k, v in source.fields(name, old).items()}
    if name == "AtkParam_Npc" and source_values.get("finalDamageRateId", -1) != -1:
        raise ValueError("Source attack has a non-neutral unsupported final-damage rule")
    values = {k: v for k, v in source_values.items() if k in table.schema.fields
              and table.schema.fields[k].kind != "dummy8" and not k.startswith(("pad", "reserve", "unknown", "unk_"))}
    if name == "Bullet":
        for field in ("staminaDamp", "knockbackDamp"):
            if source_values[field] != 0:
                raise ValueError("Non-neutral projectile damping needs separate adaptation")
            values.pop(field, None)
        values["atkId_Bullet"] = attack_map.get(values["atkId_Bullet"], values["atkId_Bullet"])
        values["HitBulletID"] = bullet_map.get(values["HitBulletID"], values["HitBulletID"])
    donor = table.rows.get(old, table.rows[next(iter(table.rows))])
    body = table.schema.encode(values, original=donor)
    return {k: v for k, v in table.schema.decode(body).items() if table.schema.fields[k].kind != "dummy8"}


def plan():
    source = SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(), ROOT)
    installed = tables(ROOT / "mod", ("AtkParam_Npc", "BehaviorParam", "Bullet"))
    owned = {(row["param"], row["id"]) for row in read(OUT / "native_delta.json")["rows"]}
    original = read(OUT / "params.json")
    attacks = sorted({row["id"] for encounter in original["encounters"].values()
                      for row in encounter["collisions"] if row["table"] == "AtkParam_Npc"})
    bullets = {i for i in source.table("Bullet").keys()
               if source.fields("Bullet", i)["atkId_Bullet"] in attacks}
    # Reviewed boss projectiles also differ independently of their attack row
    # (Morgott lifetime/radius; Fortissax volley count/spread). The low shared
    # IDs 1000/1005/1020 require separate semantic HKS/event relocation first.
    bullets.update(row["id"] for encounter in original["encounters"].values()
                   for row in encounter["collisions"] if row["table"] == "Bullet" and row["id"] >= 1000000)
    # Follow the source projectile graph backwards as well as updating child
    # references. A source parent must never respawn its native conflicting child.
    while True:
        parents = {i for i in source.table("Bullet").keys() if source.fields("Bullet", i)["HitBulletID"] in bullets}
        if parents <= bullets:
            break
        bullets.update(parents)
    mapping = dict(schema=1, attacks={str(i): 1200000000 + i for i in attacks},
                   bullets={str(i): 1200000000 + i for i in sorted(bullets)})
    if IDS.exists():
        previous = read(IDS)
        if previous["schema"] != mapping["schema"] or any(
                mapping[name].get(old) != new for name in ("attacks", "bullets")
                for old, new in previous[name].items()):
            raise ValueError("A previously reserved combat ID changed")
    attack_map = {int(k): v for k, v in mapping["attacks"].items()}
    bullet_map = {int(k): v for k, v in mapping["bullets"].items()}
    # These dependencies are parameter-routed. Refuse to change them if a
    # direct compiled HKS or TAE literal also needs instruction-aware adaptation.
    direct = []
    relevant = set(attack_map) | set(bullet_map)
    models = read(OUT / "model_map.json")
    for model in models:
        hks = ROOT / "extracted/eldenring/source/files/action/script" / (model + ".hks")
        if hks.exists():
            raw = hks.read_bytes()
            for id_ in relevant:
                # Havok Script uses big-endian numeric constants in its 5.1
                # chunks, unlike the battle AI's little-endian Lua 5.0 numbers.
                if any(struct.pack(endian+kind,id_) in raw for endian in ('<','>') for kind in ('f','d')) or str(id_).encode() in raw:
                    direct.append(dict(model=model, id=id_, resource="HKS"))
        tae = ROOT / "extracted/eldenring/source/tae" / (model + ".json")
        if tae.exists():
            for animation in read(tae):
                for event in animation["events"]:
                    for field, value in event["params"].items():
                        match = re.match(r"^-?\d+", str(value))
                        if match and int(match[0]) in relevant:
                            direct.append(dict(model=model, id=int(match[0]), resource="TAE", field=field))
    if direct:
        write(WORK / "combat_direct_references.json", direct)
        raise ValueError("Direct source references need adaptation before private combat IDs can be installed")
    write(IDS, mapping)
    rows, expected = [], []
    def addition(name, old, new):
        table = installed[name]
        values = project_row(source, table, name, old, attack_map, bullet_map)
        donor = table.rows.get(old, table.rows[next(iter(table.rows))])
        body = table.schema.encode(values, original=donor)
        # Materialize NR-only fields from the exact same attack/projectile donor,
        # retaining engine defaults rather than an unrelated row's behavior.
        if new in table.rows:
            if table.rows[new] != body:
                raise ValueError(f"Private combat destination changed: {name} {new}")
            return
        rows.append(dict(param=name, id=new, copy_from=old if old in table.rows else next(iter(table.rows)), set=values))
    for old, new in attack_map.items():
        addition("AtkParam_Npc", old, new)
    for old, new in bullet_map.items():
        addition("Bullet", old, new)
    for name, id_ in sorted(owned):
        if name not in ("BehaviorParam", "Bullet"):
            continue
        table = installed[name]
        values = table.schema.decode(table.rows[id_])
        desired = {}
        if name == "BehaviorParam":
            target = attack_map if values["refType"] == 0 else bullet_map if values["refType"] == 1 else {}
            if values["refId"] in target:
                desired["refId"] = target[values["refId"]]
        else:
            for field, target in (("atkId_Bullet", attack_map), ("HitBulletID", bullet_map)):
                if values[field] in target:
                    desired[field] = target[values[field]]
        if desired:
            rows.append(dict(param=name, id=id_, amend_existing=True, set=desired))
            expected.append(dict(param=name, id=id_, set={k: values[k] for k in desired}))
    report = dict(rows=rows, expected=expected, input_regulation_sha256=digest(ROOT / "mod/regulation.bin"),
                  source_attack_ids=attacks, source_bullet_ids=sorted(bullets), direct_asset_references=direct)
    write(WORK / "combat_rows.json", report)
    print(f"Planned {len(attack_map)} original attack clones, {len(bullet_map)} projectile clones, {len(expected)} ER-owned binding amendments")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    report = plan()
    if report["rows"]:
        install_rows(args.install, WORK / "combat_rows.json")
