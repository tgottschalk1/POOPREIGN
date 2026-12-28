"""Stage original material/shared-effect additions without replacing native entries.

FLVER vertex, face, skeleton and material data are retained. Only complete,
parsed material-definition path strings receive same-width model relocation.
Shared resource conflicts are recorded, never silently substituted or replaced.
"""
import copy
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

from archive import Archive
from soulstruct.containers import Binder
from binder_layout import aligned_bytes

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT / "extracted/eldenring/integration"
PACKAGE=OUT / "package"
SOURCE=ROOT / "extracted/eldenring/source/files"


def sha(raw):return hashlib.sha256(raw).hexdigest()


def leaf(path):return path.replace("\\","/").rsplit("/",1)[-1].lower()


def source_material_definition(definition, model, models):
    aliases=json.loads((ROOT / "content/eldenring/material_ids.json").read_text())["models"].get(model,{})
    stem=leaf(definition).rsplit('.',1)[0]
    for original, private in aliases.items():
        if stem==private.lower():
            definition=definition[:-len(leaf(definition))]+original+'.'+leaf(definition).rsplit('.',1)[1]
            # A private alias can name a different original model's shared
            # material. Do not turn that source name into the boss model.
            return definition
    inverse={v:k for k,v in models.items()}
    return re.sub(r"c\d{4}",lambda m:inverse.get(m[0],m[0]),definition)


def target_material_definition(definition, model, models):
    aliases=json.loads((ROOT / "content/eldenring/material_ids.json").read_text())["models"].get(model,{})
    stem=leaf(definition).rsplit('.',1)[0]
    for original,private in aliases.items():
        if stem==original.lower():
            return definition[:-len(leaf(definition))]+private+'.'+definition.rsplit('.',1)[1]
    return re.sub(r"c\d{4}",lambda m:models.get(m[0],m[0]),definition)


def material_paths(raw):
    # FLVER2 header + 0x40-byte dummy records + 0x20-byte material
    # records (local Soulstruct FLVER.STRUCT2 / Material.STRUCT2). Do not
    # deserialize/rebuild geometry just to read these two string pointers.
    if raw[:8]!=b"FLVER\0L\0" or struct.unpack_from("<I",raw,8)[0]<0x20000:
        raise ValueError("Only little-endian original FLVER2 materials are supported")
    dummies,count=struct.unpack_from("<ii",raw,0x14)
    if min(dummies,count)<0 or 0x80+0x40*dummies+0x20*count>len(raw):
        raise ValueError("Original FLVER material table is outside its file")
    encoding="utf-16-le" if raw[0x49] else "shift_jis"
    stride=2 if raw[0x49] else 1
    paths=set()
    for i in range(count):
        offset=struct.unpack_from("<i",raw,0x80+0x40*dummies+0x20*i+4)[0]
        if offset<0x80 or offset>=len(raw):raise ValueError("Original FLVER string offset is outside its file")
        end=offset
        while end+stride<=len(raw) and raw[end:end+stride]!=bytes(stride):end+=stride
        if end+stride>len(raw):raise ValueError("Unterminated original FLVER material string")
        paths.add(raw[offset:end].decode(encoding))
    return paths


def main():
    models=json.loads((OUT / "model_map.json").read_text())
    materials_only="--materials-only" in sys.argv[1:]
    previous=json.loads((OUT / "shared_assets.json").read_text()) if materials_only else None
    source_archive=None
    common_names=["sfxbnd_commoneffects.ffxbnd.dcx","sfxbnd_commoneffects_dlc01.ffxbnd.dcx",
                  "sfxbnd_commoneffects_dlc02.ffxbnd.dcx"]
    missing=[name for name in common_names if not (SOURCE / "sfx" / name).exists()]
    if missing:
        source_archive=Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game",
                               "eldenring.exe",ROOT / "extracted/eldenring/archives")
        for name in missing:source_archive.extract("/sfx/"+name,SOURCE)
    archive=Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING NIGHTREIGN/Game",
                    "nightreign.exe",ROOT / "extracted/eldenring/native_headers")
    report={"bases":{},"materials":[],"missing_materials":[],"conflicts":[],"effects":[]}
    def original(relative):
        installed=ROOT / "mod" / relative
        raw=installed.read_bytes() if installed.exists() else archive.read("/"+relative)
        report["bases"][relative]={"sha256":sha(raw),"installed_override":installed.exists()}
        return Binder.from_bytes(raw)
    material_relative="material/allmaterial.matbinbnd.dcx"
    material=original(material_relative)
    native={leaf(e.path):e for e in material.entries}
    source_entries={}
    # DLC materials live in separate original banks, including DLC02 despite
    # the source paths still saying mtd_DLC01. Resolve exact material names
    # against those banks rather than assigning a native material substitute.
    for group in ("allmaterial","allmaterial_dlc01","allmaterial_dlc02"):
        for suffix in (".matbinbnd.dcx",".matbinbnd.devpatch.dcx"):
            relative="material/"+group+suffix
            path=SOURCE / relative
            if not path.exists():
                if source_archive is None:
                    source_archive=Archive("C:/Program Files (x86)/Steam/steamapps/common/ELDEN RING/Game",
                                           "eldenring.exe",ROOT / "extracted/eldenring/archives")
                if not source_archive.has("/"+relative):continue
                source_archive.extract("/"+relative,SOURCE)
            source=Binder.from_path(path)
            for entry in source.entries:source_entries[leaf(entry.path)]=entry
    next_id=max(e.entry_id for e in material.entries)+1
    def relocate(text):return re.sub(r"c\d{4}",lambda m:models.get(m[0],m[0]),text)
    for path in sorted((PACKAGE / "chr").glob("*.chrbnd.dcx")):
        binder=Binder.from_path(path)
        changed=False
        for entry in binder.entries:
            if not entry.path.lower().endswith(".flver"):continue
            raw=entry.get_uncompressed_data()
            for definition in sorted(material_paths(raw)):
                key=leaf(definition).rsplit(".",1)[0]+".matbin"
                # Idempotent reruns see an already relocated FLVER string.
                source_definition=source_material_definition(definition,path.name[:5],models)
                source_key=leaf(source_definition).rsplit('.',1)[0]+'.matbin'
                target_definition=target_material_definition(source_definition,path.name[:5],models)
                target_key=leaf(target_definition).rsplit(".",1)[0]+".matbin"
                if source_key not in source_entries:
                    if target_key not in native:report["missing_materials"].append({"model":path.name,"material":definition})
                    continue
                original_entry=source_entries[source_key]
                if target_key in native:
                    if native[target_key].get_uncompressed_data()!=original_entry.get_uncompressed_data():
                        report["conflicts"].append({"kind":"material","name":target_key,"model":path.name})
                    elif target_key in {private.lower()+'.matbin' for private in json.loads((ROOT / 'content/eldenring/material_ids.json').read_text())['models'].get(path.name[:5],{}).values()}:
                        native[target_key].path=target_material_definition(original_entry.path,path.name[:5],models)
                else:
                    addition=copy.deepcopy(original_entry)
                    addition.entry_id=next_id;next_id+=1
                    addition.path=target_material_definition(addition.path,path.name[:5],models)
                    material.entries.append(addition);native[target_key]=addition
                    report["materials"].append({"source":original_entry.path,"destination":addition.path,
                                                "sha256":sha(original_entry.get_uncompressed_data())})
                if target_definition!=definition:
                    for encoding in ("utf-16-le","shift_jis"):
                        before=(definition+"\0").encode(encoding)
                        after=(target_definition+"\0").encode(encoding)
                        if len(before)!=len(after):raise ValueError("Material relocation must retain string width")
                        if before in raw:raw=raw.replace(before,after);changed=True
            entry.set_uncompressed_data(raw)
        if changed:path.write_bytes(aligned_bytes(binder))
        print(f"{path.name}: original material references staged",flush=True)
    destination=PACKAGE / material_relative
    destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_bytes(aligned_bytes(material))
    # NR loads these two common banks. Merge DLC02 source entries into NR's
    # DLC01 bank, which preserves its existing effects and textures in place.
    if materials_only:
        report["effects"]=previous["effects"]
        report["conflicts"].extend(r for r in previous["conflicts"] if r["kind"]=="effect")
        report["bases"].update({k:v for k,v in previous["bases"].items() if k.startswith("sfx/")})
    effect_groups=[] if materials_only else [
        (["sfxbnd_commoneffects.ffxbnd.dcx"],"sfxbnd_commoneffects.ffxbnd.dcx"),
        (["sfxbnd_commoneffects_dlc01.ffxbnd.dcx","sfxbnd_commoneffects_dlc02.ffxbnd.dcx"],"sfxbnd_commoneffects_dlc01.ffxbnd.dcx")]
    for source_names,target_name in effect_groups:
        relative="sfx/"+target_name
        merged=original(relative)
        existing={leaf(e.path):e for e in merged.entries}
        next_id=max((e.entry_id for e in merged.entries),default=-1)+1
        added=0
        for name in source_names:
            for entry in Binder.from_path(SOURCE / "sfx" / name).entries:
                key=leaf(entry.path)
                if key in existing:
                    if existing[key].get_uncompressed_data()!=entry.get_uncompressed_data():
                        report["conflicts"].append({"kind":"effect","bank":target_name,"name":key,
                                                    "source_bank":name})
                    continue
                addition=copy.deepcopy(entry);addition.entry_id=next_id;next_id+=1
                merged.entries.append(addition);existing[key]=addition;added+=1
        # NR reads each effect file type from its own id range (fxr 0+, tpf 100000+, flver 200000+, anibnd 300000+,
        # ffxreslist 400000 + fxr id): "max id + 1" put every ER addition in the reslist range, where none of them was
        # ever read as an effect (2026-11-28, tools/fx_bank_ids.py).
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
        import fx_bank_ids
        fx_bank_ids.normalize(merged)
        destination=PACKAGE / relative
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_bytes(aligned_bytes(merged))
        report["effects"].append({"destination":relative,"added":added,"existing_entries_preserved":True})
    report["state"]="APPEND_ONLY_SHARED_RESOURCES_STAGED_UNTESTED"
    report["limitations"]=["Conflicting shared source effects/materials remain unresolved and are not overwritten.",
        "Shader compatibility, native effect loading and texture ID collisions are untested."]
    (OUT / "shared_assets.json").write_text(json.dumps(report,indent=2)+"\n")
    print(f"Staged {len(report['materials'])} original materials; {sum(r['added'] for r in report['effects'])} shared effects/textures; "
          f"{len(report['conflicts'])} conflicts recorded; not installed",flush=True)


if __name__=="__main__":main()
