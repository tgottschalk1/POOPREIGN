"""Read staged animation events with the existing, prebuilt asset reader.

No build, test, simulation, or game process is started. Original TAE payloads
remain in their binders; decoded JSON is an inspection/dependency index.
"""
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET
from soulstruct.containers import Binder

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/source"


def main():
    reader = ROOT / "tools/NrTool/bin/out/NrTool.exe"
    if not reader.is_file():
        raise RuntimeError("Prebuilt NrTool asset reader is missing; do not build during parallel work")
    folder = OUT / "tae"
    folder.mkdir(parents=True, exist_ok=True)
    summary = []
    for source in sorted((OUT / "files/chr").glob("*.anibnd.dcx")):
        if not re.fullmatch(r"c\d{4}\.anibnd\.dcx", source.name):
            continue
        model = source.name[:5]
        output = folder / (model + ".json")
        if not any(e.path.lower().endswith(".tae") for e in Binder.from_path(source).entries):
            summary.append({"model": model, "external_tae": True,
                            "note": "This source binder contains no TAE; shared source animation dependency is required"})
            print(f"{model}: source binder uses external animation data", flush=True)
            continue
        result = subprocess.run([str(reader), "tae-dump", str(source), "ER", "--json", str(output)],
                                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = result.stdout.decode("utf-8", errors="replace")
        (folder / (model + ".txt")).write_text(text, encoding="utf-8")
        if result.returncode:
            summary.append({"model": model, "error": text[-2000:]})
            print(f"{model}: source TAE could not be decoded", flush=True)
            continue
        animations = json.loads(output.read_text(encoding="utf-8-sig"))
        effects, sounds, ffx, types = set(), set(), set(), {}
        for animation in animations:
            for event in animation["events"]:
                types[event["type"]] = types.get(event["type"], 0) + 1
                for field, value in event["params"].items():
                    number = re.match(r"^-?\d+", value)
                    if number is None:
                        continue
                    number = int(number[0])
                    if number < 0:
                        continue
                    if field == "SpEffect ID":
                        effects.add(number)
                    elif field == "Sound ID":
                        sounds.add(number)
                    elif field == "FFX ID":
                        ffx.add(number)
        row = {"model": model, "animations": len(animations), "event_types": types,
               "speffect_ids": sorted(effects), "sound_ids": sorted(sounds), "ffx_ids": sorted(ffx),
               "note": "Only explicitly named template fields indexed; dynamic Lua/HKS/event references remain separate"}
        summary.append(row)
        print(f"{model}: {len(animations)} source TAE animations indexed", flush=True)
    # A matching XML shape alone is insufficient: actual source/native payload
    # lengths differ for some types even when these template fields match.
    templates = {}
    for game in ("ER", "NR"):
        templates[game] = {int(e.attrib["id"]): {"name": e.attrib.get("name"),
                          "fields": [(f.tag, f.attrib.get("name")) for f in e]}
                           for e in ET.parse(ROOT / f"tools/smithbox/Assets/TAE/TAE.Template.{game}.xml").getroot()}
    report = {"state": "SOURCE_INSPECTION_ONLY", "models": summary,
              "template_differences": {key: {game: templates[game].get(key) for game in ("ER", "NR")}
                                       for key in templates["ER"].keys() | templates["NR"].keys()
                                       if templates["ER"].get(key) != templates["NR"].get(key)}}
    (folder / "index.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
