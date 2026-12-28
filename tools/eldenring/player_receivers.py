"""Inventory/stage original shared player grab receivers; never replace c0000.

Uses the existing TAE asset reader and original archive/binder data. No game,
build, simulation, animation playback or test is invoked. Presence and byte
identity are static facts, not a claim that a grab functions in Nightreign.
"""
import hashlib
import json
from pathlib import Path
import subprocess

from archive import Archive
from source_data import SourceParams
from soulstruct.containers import Binder

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT / "extracted/eldenring/player_source"
INTEGRATION=ROOT / "extracted/eldenring/integration"


def leaf(path):return path.replace("\\","/").rsplit("/",1)[-1]


def main():
    models={int(m[1:]) for m in json.loads((INTEGRATION / "model_map.json").read_text())}
    params=SourceParams((ROOT / "extracted/eldenring/inspection/regulation.parambnd.dcx").read_bytes(),ROOT)
    throws=[]
    for key,_ in params.table("ThrowParam").items():
        fields=params.fields("ThrowParam",key)
        if fields["AtkChrId"] in models and fields["DefChrId"]==0:
            throws.append({"throw_id":key,"source_attacker":fields["AtkChrId"],"receiver":fields["defAnimId"]})
    ids=sorted({t["receiver"] for t in throws})
    records={}
    clips={"ER":{},"NR":{}}
    for game,title,executable,cache in (("ER","ELDEN RING","eldenring.exe","archives"),
                                       ("NR","ELDEN RING NIGHTREIGN","nightreign.exe","native_headers")):
        archive=Archive("C:/Program Files (x86)/Steam/steamapps/common/"+title+"/Game",executable,
                        ROOT / "extracted/eldenring" / cache)
        folder=OUT / game;folder.mkdir(parents=True,exist_ok=True)
        def binder(name):
            installed=ROOT / "mod/chr" / name
            raw=installed.read_bytes() if game=="NR" and installed.exists() else archive.read("/chr/"+name)
            if name=="c0000.anibnd.dcx":(folder / name).write_bytes(raw)
            return Binder.from_bytes(raw)
        base=binder("c0000.anibnd.dcx")
        tae=next(e.get_uncompressed_data() for e in base.entries if leaf(e.path)=="a00.tae")
        source_tae=folder / "a00.tae";source_tae.write_bytes(tae)
        output=folder / "receivers.json"
        with (folder / "receivers.log").open("wb") as stream:
            result=subprocess.run([str(ROOT / "tools/NrTool/bin/out/NrTool.exe"),"tae-dump",str(source_tae),game,
                "--json",str(output),"--ids","^("+"|".join(map(str,ids))+")$"],cwd=ROOT,stdout=stream,stderr=subprocess.STDOUT)
        if result.returncode:raise RuntimeError("Original player TAE reader failed; see "+str(folder / "receivers.log"))
        records[game]={a["id"]:a for a in json.loads(output.read_text(encoding="utf-8-sig"))}
        names={a["file"].replace(".hkt",".hkx") for a in records["ER"].values()}
        for name in ("c0000.anibnd.dcx","c0000_a00_hi.anibnd.dcx","c0000_a00_md.anibnd.dcx","c0000_a00_lo.anibnd.dcx",
                     "c0000_dlc01.anibnd.dcx","c0000_dlc02.anibnd.dcx"):
            if not archive.has("/chr/"+name):continue
            current=base if name=="c0000.anibnd.dcx" else binder(name)
            for entry in current.entries:
                filename=leaf(entry.path)
                if filename not in names and not filename.endswith(".compendium"):continue
                raw=entry.get_uncompressed_data()
                clips[game][name+"/"+filename]={"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}
                if game=="ER":
                    target=folder / "clips" / name / filename
                    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(raw)
        print(f"{game}: {len(records[game])} receiver TAE records, {len(clips[game])} selected clips/compendia indexed",flush=True)
    rows=[]
    for animation in ids:
        source=records["ER"].get(animation)
        native=records["NR"].get(animation)
        rows.append({"animation":animation,"source_tae_present":source is not None,
                     "native_tae_present":native is not None,"decoded_tae_identical":source==native,
                     "throw_rows":[t for t in throws if t["receiver"]==animation]})
    report={"state":"SHARED_PLAYER_DEPENDENCIES_STAGED_NOT_INSTALLED","receivers":rows,"clips":clips,
        "missing_native_tae":[r["animation"] for r in rows if not r["native_tae_present"]],
        "limitations":["No shared player binder was replaced or installed.",
            "Native receiver event records differ from ER; original receiver TAE/graph integration remains incomplete.",
            "Clip presence/hash identity does not establish skeleton, compendium or paired-grab runtime compatibility."]}
    (INTEGRATION / "player_receivers.json").write_text(json.dumps(report,indent=2)+"\n")
    print("Original shared player grab dependencies staged; no player-bank changes, builds or tests performed")


if __name__=="__main__":main()
