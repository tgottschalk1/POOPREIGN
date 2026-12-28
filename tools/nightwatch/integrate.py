"""Joins the Nightwatch code to the main build. --dry only checks the places."""
import sys
from pathlib import Path
R=Path("C:/GameMashups/NightreignBossMashup"); dry="--dry" in sys.argv; todo=[]
def sub(p,prs):
    p=R/p; raw=p.read_bytes().decode("utf-8"); crlf="\r\n" in raw; t=raw.replace("\r\n","\n")
    for a,b in prs:
        assert t.count(a)==1,(str(p),t.count(a),a[:70]); t=t.replace(a,b)
    todo.append((p,raw,(t.replace("\n","\r\n") if crlf else t)))
sub("CMakeLists.txt",[("    src/lab/mhw_weapon.cpp\n","    src/lab/mhw_weapon.cpp\n    src/lab/callins.cpp\n    src/lab/gunner.cpp\n"),
("    add_test(NAME mhw_signature_rules COMMAND MhwSignatureTests)\n","""    add_test(NAME mhw_signature_rules COMMAND MhwSignatureTests)
    add_executable(CallinsTests tests/callins_test.cpp)
    target_include_directories(CallinsTests PRIVATE src)
    target_compile_options(CallinsTests PRIVATE ${NBL_WARNINGS})
    add_test(NAME nightwatch_callins_rules COMMAND CallinsTests)
    add_executable(GunnerTests tests/gunner_test.cpp src/lab/gunner.cpp)
    target_include_directories(GunnerTests PRIVATE src)
    target_link_libraries(GunnerTests PRIVATE imgui::imgui nlohmann_json::nlohmann_json)
    target_compile_options(GunnerTests PRIVATE ${NBL_WARNINGS})
    target_compile_definitions(GunnerTests PRIVATE ${NBL_DEFINES})
    add_test(NAME gunner_rules COMMAND GunnerTests)
    add_test(NAME gunner_data COMMAND GunnerTests "${CMAKE_SOURCE_DIR}")
""")])
sub("src/lab/lab.cpp",[('#include "lab/mhw_weapon.hpp"\n','#include "lab/mhw_weapon.hpp"\n#include "lab/callins.hpp"\n#include "lab/gunner.hpp"\n'),
('if (n.starts_with("mhw_") && n.ends_with(".json")','if ((n.starts_with("nw_") || n.starts_with("mhw_")) && n.ends_with(".json")'),
("poopreign::items::Recenter(shiftX,shiftZ);\n","poopreign::items::Recenter(shiftX,shiftZ);\n                  callins::Recenter(shiftX,shiftZ);\n"),
("    mhw_weapon::Tick(dt, g.menuOpen, g.root);\n","""    mhw_weapon::Tick(dt, g.menuOpen, g.root);
    gunner::Tick(dt, g.menuOpen, g.root);    // Nightwatch guns: before the items, they yield to healing and to the MHW weapons
    callins::SetRefill(&gunner::Refill);
    gunner::SetFoe(&callins::MayHurt);
    callins::Tick(dt, g.menuOpen, g.root);
"""),
("    mhw_weapon::Draw();","    gunner::Draw();\n    callins::Draw();\n    mhw_weapon::Draw();"),
('        else if (verb == "mhw" && !arg.empty()) {','''        else if (verb == "callin" && g.testMode && !arg.empty()) {  // callin <key> | callin stop | callin state
            const bool ok = arg == "state" || callins::Inject(arg);
            log::Info("lab: callin {} {} | {}", arg, ok ? "ok" : "refused", callins::Describe());
        }
        else if (verb == "gun" && !arg.empty()) {  // gun state | gun equip:nw_cinderhail | gun <input> <seconds>
            float s = 0.15f;
            words >> s;
            if (arg == "state") log::Info("lab: {}", gunner::Describe());
            else gunner::Inject(arg, s);
        }
        else if (verb == "mhw" && !arg.empty()) {''')])
sub("tools/daybreak/regulation.py",[('"loop", "items")','"loop", "items", "../nightwatch/data")')])
sub("tools/daybreak/chr_shared.py",[('for s in ("encounters/proof", "encounters", "hk", "weapons"):','for s in ("encounters/proof", "encounters", "hk", "weapons", "../nightwatch/data"):')])
t=(R/"tools/daybreak/encounters_stream.py").read_bytes().decode("utf-8"); line=next(l for l in t.replace("\r\n","\n").split("\n") if l.startswith("    guns = [x for w in map(read"))
sub("tools/daybreak/encounters_stream.py",[(line+"\n",line+'\n    guns += [read(p)["weapon"] for p in sorted((ROOT/"data/weapons").glob("nw_*.json"))]\n')])
icons=next(l for l in (R/"tools/daybreak/bowgun_icons.py").read_text(encoding="utf-8").split("\n") if l.startswith("ICONS ="))
sub("tools/daybreak/bowgun_icons.py",[(icons+"\n",icons+'''
NIGHTWATCH = ROOT / "extracted/nightwatch/data/icons"


def pic(i, kind):
    folder = NIGHTWATCH if (NIGHTWATCH / f"menu/mhw_icon_{i}_atlas.png").exists() else ICONS
    return folder / f"menu/mhw_icon_{i}_{kind}"


'''),("    return sorted(set(out))\n",'''    ids = ROOT / "data/nightwatch_ids.json"
    if ids.exists():
        doc = json.loads(ids.read_text(encoding="utf-8"))
        out += [w["icon"] for w in doc["weapons"].values()] + list(doc["goods_icons"].values())
    return sorted(set(out))
'''),('Image.open(ICONS / f"menu/mhw_icon_{i}_atlas.png")','Image.open(pic(i, "atlas.png"))'),
('''ICONS / f"menu/mhw_icon_{i}_{'hi' if q == 'h' else 'low'}.dds")''','''pic(i, "hi.dds" if q == "h" else "low.dds"))''')])
if dry: print("all places found in", len(todo), "files"); sys.exit()
bak=Path(__file__).parent/"nwbak"
bak.mkdir(exist_ok=True); assert not any((bak/p.name).exists() for p,_,_ in todo), "backups are already there: move them away first"
for p,raw,_ in todo: (bak/p.name).write_bytes(raw.encode("utf-8"))   # all backups before the first change
for p,_,new in todo: p.write_bytes(new.encode("utf-8")); print("patched", p.name)
