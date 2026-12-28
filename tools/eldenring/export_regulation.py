"""Export prepared native rows to the existing combined-regulation workflow.

This serializes a JSON append specification only. It never invokes NrTool,
builds a regulation, runs checks/tests, installs regulation.bin or changes the
shared builder. Source-derived parameter values stay under ignored extracted/.
"""
import hashlib
import json
from pathlib import Path

from archive import regulation
from param_codec import schema_for, Table
from soulstruct.containers import Binder

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT / "extracted/eldenring/integration"
TARGET=ROOT / "extracted/sekiro/roster_specs/cEldenRing.json"


def main():
    delta=json.loads((OUT / "native_delta.json").read_text())
    base=ROOT / "backups/sekiro_roster_base/regulation.bin"
    if not base.exists():raise FileNotFoundError("Frozen combined-regulation base is required; never refreeze it here")
    binder=Binder.from_bytes(regulation(base.parent,"NR"))
    entries={e.stem:e for e in binder.entries}
    tables={}
    occupied={}
    for path in sorted(TARGET.parent.glob("c*.json")):
        if path==TARGET:continue
        for row in json.loads(path.read_text())["rows"]:
            occupied[(row["param"],row["id"])]=str(path.relative_to(ROOT))
    poop=ROOT / "data/poopreign/regulation_rows.json"
    if poop.exists():
        for row in json.loads(poop.read_text())["rows"]:
            occupied[(row["param"],row["id"])]=str(poop.relative_to(ROOT))
    rows=[]
    for row in delta["rows"]:
        name,key=row["param"],row["id"]
        if (name,key) in occupied:raise ValueError(f"Uninstalled roster-spec collision: {(name,key)} in {occupied[(name,key)]}")
        if name not in tables:
            tables[name]=Table(entries[name].get_uncompressed_data(),schema_for(ROOT,"NR",name,int(binder.signature)))
        table=tables[name]
        if key in table.rows:raise ValueError(f"Import may not replace a frozen-base row: {(name,key)}")
        donor=46000000 if name in ("NpcParam","NpcThinkParam") else 0
        if donor not in table.rows:donor=next(iter(table.rows))
        fields=table.schema.decode(bytes.fromhex(row["body"]))
        values={k:v for k,v in fields.items() if table.schema.fields[k].kind!="dummy8"
                and not k.startswith(("pad","reserve","disableParamReserve"))}
        if any(isinstance(v,(list,dict,bytes)) for v in values.values()):
            raise ValueError(f"Combined builder cannot represent a non-scalar field in {name}")
        rows.append({"param":name,"id":key,"copy_from":donor,"name":"ER original import",
                     "set":values})
    report={"state":"PARTIAL_ENCOUNTERS_NOT_ENABLED","rows":rows,
            "source_delta_sha256":hashlib.sha256((OUT / "native_delta.json").read_bytes()).hexdigest(),
            "preserved_base_sha256":hashlib.sha256(base.read_bytes()).hexdigest(),
            "notes":"Append-only input for the established combined builder. No build/install/test has been run."}
    TARGET.parent.mkdir(parents=True,exist_ok=True)
    TARGET.write_text(json.dumps(report,indent=1)+"\n")
    (OUT / "regulation_spec.json").write_text(json.dumps({"path":str(TARGET.relative_to(ROOT)),
        "rows":len(rows),"tables":{n:sum(r['param']==n for r in rows) for n in sorted(tables)},
        "installed":False,"frozen_base_sha256":report["preserved_base_sha256"]},indent=2)+"\n")
    print(f"Exported {len(rows)} append-only rows to {TARGET.relative_to(ROOT)}; regulation was not built or installed")


if __name__=="__main__":main()
