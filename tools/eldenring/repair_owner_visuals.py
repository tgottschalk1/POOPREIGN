"""Owner ELDEN RING visual notes 2026-12-13 (docs/OWNER_ENEMY_TEST_NOTES.txt): material + resident-effect repairs.

Root causes (all found offline; see ELDEN_RING_IMPORT_PROGRESS.md "2026-12-13 owner visual notes"):

* repair_shaders.py (2026-10-22) put materials whose ER shader Nightreign lacks on native templates and fed them the
  "best" texture it could find. Where the source material's only albedo / emissive was a shared noise or mask texture
  it picked that instead of a real colour map:
    - Placidusax fur (C[c4520]_Dragon): the Mask3Map c4520_test_a = an RGB noise mask -> "rainbow hairs".
    - Elden Beast shells (ura / inside / silhouette / tail backface, C[c2200]_Body): AAT100_Crystal_a/_g grey noise as
      albedo over the dark galaxy body -> "weird white tint".
    - Metyr's orb (C[c5200]_Sun, a distortion sphere): AAT100_Crystal_g as albedo -> "milky white".
    - Midra's robe (C[c5051]_Robe): AAT100_Crystal_g as a full-strength emissive on the glow template -> "super bright
      white shiny"; the frayed cloth got a grey strand texture on an opaque cloth template.
    - Scadutree Avatar stem rune (C[c5070]_Fire): AAT100_Crystal_a as full-strength emissive -> "shiny bit in the stem".
* Miquella's hair (C[c5220]_Mipuella_Hair) is UV-laid for the player hair atlas (AAT500_PCHair_3m / _n) but went onto
  C[Fur] with the AAT500_Hair_02 strand atlas -> only scattered strands draw, no golden hair cape in phase 2. It now
  uses Nightreign's own hair shader for that atlas (P[ChrCustomize][Hair], template C[c2120]_Hair_long(_cloth)).
* Malenia's Scarlet Aeonia bloom (C[c2120]_Arts_Petal) and Bayle's phantom wings (C[c5120]_Phantom_Wing) are always
  in the model; ELDEN RING shows them only through their own shader, faded in by TAE 198 Model Param Modifier events
  (MaterialExParam 10300 "C[PixelKill]_Int" in Malenia 3019 / 20002, 2000 "Arts_Fade[Int]" in Bayle 3025-3029).
  A native template has no such parameter, so they drew all the time. They get their original (absent) shader back,
  i.e. they draw nothing, as before 2026-10-22. Showing them during those clips needs a draw group + TAE 233 windows.
* Radagon's hair (C[c2190]_Hair_ColorBlend): the red comes from the shader's colour parameters (dropped by the remap);
  Hair2 also had the strand atlas bound as its colour map -> grey hair. Native C[Fur] tint = source color_0.
* Midra's head is ELDEN RING effect 650590 on dummy 30 (SpEffect 20010268 -> SpEffectVfx 20050400). Source NpcParam
  50510000 carries it resident (spEffectID20); the arena row 50510086 gets it from transformation clip 20000
  (TAE "Add SpEffect - Multiplayer" at 4.93 s), which a Boss Lab spawn never plays -> headless. The ER roster spec
  row 1150510086 now carries it in the same free slot (applied by the next full regulation rebuild).

    tools/.venv/Scripts/python.exe tools/eldenring/repair_owner_visuals.py            # stage (no mod/ writes)
    tools/.venv/Scripts/python.exe tools/eldenring/repair_owner_visuals.py --install  # game closed: live materials
    tools/.venv/Scripts/python.exe tools/eldenring/repair_owner_visuals.py --draw-groups [--install]  # + 3. / 8.

--draw-groups (faithful 3. / 8.): the bloom / wings become glow materials in a draw group that is off by default and
switched on by TAE 233 windows over the source fade windows (see DRAW_GROUPS). It stages c8730 / c8890 chrbnd and
anibnd copies under <work>/chr; --install copies them to mod/chr and the ER package (backups under backups/), and the
spec change (Bayle NpcParam modelDispMask0 = 0) needs the regulation reinstall like the Midra row.

Staging writes extracted/eldenring/integration/owner-visuals-<stamp>/ (entries + verified archive), updates the ER
package archive (extracted/eldenring/integration/package/material/) and the ER roster spec
(extracted/sekiro/roster_specs/cEldenRing.json), each after a backup copy. --install replaces only the listed entries
of the live shared mod/material/allmaterial.matbinbnd.dcx (other importers' materials are kept byte for byte), after a
backup under backups/. The regulation change needs `bash tools/ror2/reinstall_regulation.sh` (game closed).
"""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from binder_layout import aligned_bytes, require_alignment  # noqa: E402
from install_bosslab import closed  # noqa: E402
from soulstruct.containers import Binder  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "extracted/eldenring/integration"
TOOL = ROOT / "tools/NrTool/bin/out/NrTool.exe"
LIVE = ROOT / "mod/material/allmaterial.matbinbnd.dcx"
PACKAGE = OUT / "package/material/allmaterial.matbinbnd.dcx"
PRE_REMAP = OUT / "shaders-20261022-202923/previous_allmaterial.matbinbnd.dcx"  # before repair_shaders installed
SPEC = ROOT / "extracted/sekiro/roster_specs/cEldenRing.json"
NR_SHADERS = ROOT / "extracted/nightreign/shader/names.txt"

AMSN = "C_AMSN__snp_Texture2D_"
GLOW = "C_AMSN__Glow_snp_Texture2D_"
FUR = "C_Fur__snp_Texture2D_"
GALAXY = r"N:\GR\data\Model\chr\c2200\tex\c2200_Test_Galaxy_a.tif"


def candle(albedo, normal="", metallic="", **params):
    return dict(template="C[c2040]_Candle", samplers={AMSN + "2_AlbedoMap_0": albedo, AMSN + "7_NormalMap_4": normal,
                                                      AMSN + "0_MetallicMap_0": metallic}, params=params)


def glow(albedo, emissive, normal="", metallic="", **params):
    return dict(template="C[c2030]_Egg_Emissive", samplers={GLOW + "2_AlbedoMap_0": albedo, GLOW + "1_EmissiveMap": emissive,
                                                            GLOW + "7_NormalMap_4": normal, GLOW + "0_MetallicMap_0": metallic},
                params=params)


def fur(cloth, strand, strand_normal, **params):
    """C[Fur]: slot 8 = optional colour map (empty in vanilla C[c2131]_Hair), slot 1 = strand albedo + alpha."""
    return dict(template="C[c2010]_HD_Hair_Cloth" if cloth else "C[c2010]_HD_Hair",
                samplers={FUR + "8_AlbedoMap": "", FUR + "1_AlbedoMap": strand, FUR + "6_NormalMap": strand_normal},
                params=params)


def pc_hair(cloth, atlas="AAT500_PCHair", **params):
    """P[ChrCustomize][Hair] for meshes UV-laid on a player hair atlas (AAT500_PCHair_3m / _n, the eyebrows on
    AAT500_PCBeard_3m / _n; both global AAT textures); the template's Malenia shadow mask is cleared, as in vanilla
    P[HR_A_9980]_Hair."""
    hair = "P_ChrCustomize_Hair__snp_Texture2D_"
    return dict(template="C[c2120]_Hair_long_cloth" if cloth else "C[c2120]_Hair_long", params=params,
                samplers={hair + "0_NormalMap": atlas + "_n.tif", hair + "4_Mask3Map": atlas + "_3m.tif",
                          hair + "3_Mask1Map_1": ""}, require_source=atlas + "_3m")


PLACIDUSAX_FUR = dict(g_DiffuseMapColor=(1.0, 0.95, 0.9), C_Fur__snp_0_color_0=(1.0, 0.95, 0.9, 1.0, 1.0))
RADAGON_HAIR = dict(C_Fur__snp_0_color_0=(0.649648, 0.326369, 0.091715, 1.0, 3.0))
MIQUELLA_HAIR = dict(g_DiffuseMapColor=(0.8, 0.8, 0.8), P_ChrCustomize__Hair__snp_0_color_4=(0.9, 0.74, 0.46, 1.0, 0.8))
FIXES = {
    # 1. Placidusax: source fur = AAT500_Hair_02 strands (Texture2D_7_AlbedoMap / _0_NormalMap), tint color_2 ~ (1, .95, .9)
    "C[c8800]_Fur": fur(False, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", g_AlphaRef=(40, 20), **PLACIDUSAX_FUR),
    "C[c8800]_Fur_cloth": fur(True, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", g_AlphaRef=(40, 20), **PLACIDUSAX_FUR),
    "C[c8800]_Fur2_cloth": fur(True, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", g_AlphaRef=(30, 30), **PLACIDUSAX_FUR),
    # 2. Elden Beast: the body shells take the galaxy body texture instead of grey crystal noise
    "C[c8760]_Body_Backface_01": candle(GALAXY),
    "C[c8760]_Body_Backface_02": candle(GALAXY),
    "C[c8760]_Silhouette": candle(GALAXY),
    "C[c8760]_Tail_Backface": glow(GALAXY, r"N:\GR\data\Model\chr\c2200\tex\c2200_Tail_Branch_em.tif"),
    "C[c8760]_Tail_Backface_cloth": dict(template="C[c2041]_Fur2_Cloth", samplers={AMSN + "2_AlbedoMap_0": GALAXY,
                                                                                    AMSN + "7_NormalMap_4": ""}, params={}),
    # 4. Metyr: the "sun" is a distortion sphere in ELDEN RING; a near-black opaque orb is the closest native look
    "C[c8930]_Sun": dict(candle(r"N:\GR\data\Model\parts\tex\AAT100_Crystal_g.tif", g_DiffuseMapColor=(0.01, 0.012, 0.02)),
                         noise_ok=True),  # the source albedo itself, darkened to near black
    # 5. Midra: robe without the grey-noise emissive (source alpha test kept); frayed cloth like its non-cloth twin
    #    C[c8881]_Frayed (native C[Fur], AAT500_Hair_01, colour (1, .927, .776) x 1.7)
    "C[c8881]_Robe": candle(r"N:\GR\data\Model\chr\c5051\tex\c5051_Robe_a.tif", r"N:\GR\data\Model\chr\c5051\tex\c5051_Robe_n.tif",
                            r"N:\GR\data\Model\chr\c5051\tex\c5051_Robe_m.tif", g_AlphaRef=(64, 0)),
    "C[c8881]_Frayed_Cloth": fur(True, "AAT500_Hair_01_a.tif", "AAT500_Hair_01_n.tif", g_AlphaRef=(80, 100),
                                 C_Fur__snp_0_color_0=(1.0, 0.92666, 0.776471, 1.0, 1.7)),
    # 6. Scadutree Avatar: stem rune = dim gold (source color_2 0.72 / 0.57 / 0.17), no white-noise emissive
    "C[c8950]_Rune": dict(candle(r"N:\GR\data\Model\parts\tex\AAT100_Crystal_g.tif", g_DiffuseMapColor=(0.72, 0.57, 0.17)),
                          noise_ok=True),  # the source albedo (Crystal_g) tinted, no emissive
    # 7. Promised Consort phase 2: Miquella's golden hair cape (#12# / #13#) and eyebrows on the PC-hair shader
    "C[c8940]_hair": pc_hair(False, **MIQUELLA_HAIR),
    "C[c8940]_hair_DisableCast": pc_hair(False, g_GX_bDisableShadowCasting=True, **MIQUELLA_HAIR),
    "C[c8940]_hair_cloth": pc_hair(True, **MIQUELLA_HAIR),
    "C[c8940]_Miquella_eyebrow": pc_hair(False, atlas="AAT500_PCBeard", g_AlphaRef=(50, 0), **MIQUELLA_HAIR),
    # 9. Radagon: C[c2190]_Hair_ColorBlend tints grey strands red with color_0 (0.65, .33, .09) blended by Crystal_g
    #    noise; the remap dropped the colours and bound the strand atlas AAT500_Hair_02_a as Hair2's colour map (slot 8)
    #    -> grey hair. Hair2 loses that colour map like Placidusax; both hair materials get the source colour_0 as the
    #    native C[Fur] tint (strength 3, within vanilla C[Fur] 1-5, for the ~0.35 grey strands); Hair keeps its own
    #    UV-laid c2190_Hair2_a / _n.
    "C[c8750]_Hair2": fur(False, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", g_AlphaRef=(40, 0), **RADAGON_HAIR),
    "C[c8750]_Hair2_Cloth": fur(True, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", g_AlphaRef=(40, 0), **RADAGON_HAIR),
    "C[c8750]_Hair": dict(fur(False, "AAT500_Hair_02_a.tif", "AAT500_Hair_02_n.tif", **RADAGON_HAIR),
                          samplers={FUR + "8_AlbedoMap": r"N:\GR\data\Model\chr\c2190\tex\c2190_Hair2_a.tif",
                                    FUR + "0_NormalMap": r"N:\GR\data\Model\chr\c2190\tex\c2190_Hair2_n.tif",
                                    FUR + "1_AlbedoMap": "AAT500_Hair_02_a.tif", FUR + "6_NormalMap": "AAT500_Hair_02_n.tif"}),
}
# 3. / 8.: shader-faded effect meshes; original material back (shader absent in Nightreign -> not drawn)
HIDE = {"C[c8730]_Arts_Petal": "C[c2120]_Arts_Petal.spx", "C[c8890]_HU_Wing": "C[c5120]_Phantom_Wing.spx"}
# 5. Midra head flame: resident like source NpcParam 50510000 (same slot)
RESIDENT = [dict(npc=1150510086, field="spEffectID20", effect=20010268, source_npc=50510000,
                 evidence="c5051 TAE anim 20000 4.933 s Add SpEffect - Multiplayer 20010268; "
                          "SpEffect 20010268 effectEndurance -1, vfxId 20050400 -> midst SFX 650590 dummy 30")]

# 3. / 8. faithful (--draw-groups): the effect mesh goes into a draw group that is off by default (NpcParam
# modelDispMask), gets a native glow material (Egg_Emissive, source textures, source g_GlowScale / shadow flag) and is
# switched on by TAE 233 "Change Character Draw Mask" over the source TAE 198 fade windows. The engine keeps a draw mask
# until the next change, so every other clip switches it off at frame 0, and the window clip switches it off again at
# the window's end; windows never overlap. Source windows (TAE 198, MaterialExParam 10300 / 2000):
#   c2120 3019 0.5-3.467 + 3.467-10.2, 20002 0.5-3.6 + 3.6-10.2; c5120 3025 0-0.867 + 0.867-8.367, 3026 0-0.633 +
#   0.633-7.067, 3027 0-0.867 + 0.867-4.567, 3028 0-0.867 + 0.867-3.333, 3029 4.267-5.133 + 5.133-15.033.
CHR = "N:\\GR\\data\\Model\\chr\\"
DRAW_GROUPS = {
    "c8730": dict(  # Malenia: the bloom has no draw group; #22# is unused by c8730 and off in 1121200056 (+ its copy 57)
        material="C[c8730]_Arts_Petal", mask=22, rename=("c2120_Arts_Petal", "#22#Arts_Petal"), npc_masks=[],
        fix=glow(CHR + r"c2120\tex\c2120_Arts_Petal_a.tif", CHR + r"c2120\tex\c2120_Arts_Petal_em.tif"),
        windows={3019: (0.5, 10.2), 20002: (0.5, 10.2)}),
    "c8890": dict(  # Bayle: the phantom wings are the only #00# mesh of c8890; 1151200085 shows #00# -> off
        material="C[c8890]_HU_Wing", mask=0, rename=None,
        npc_masks=[dict(npc=1151200085, field="modelDispMask0", value=0, before=1)],
        fix=glow(CHR + r"c5120\tex\c5120_HU_wing_a.tif", CHR + r"c5120\tex\c5120_HU_wing_em.tif",
                 CHR + r"c5120\tex\c5120_HU_wing_n.tif"),
        windows={3025: (0.0, 8.367), 3026: (0.0, 7.067), 3027: (0.0, 4.567), 3028: (0.0, 3.333), 3029: (4.267, 15.033)}),
}
SOURCE_PARAMS = ("g_GlowScale", "g_GX_bDisableShadowCasting")  # copied from the ER material (pre-remap copy)
PACKAGE_CHR = OUT / "package/chr"
LIVE_CHR = ROOT / "mod/chr"
TAE_TEMPLATE = ROOT / "extracted/bloodborne/fixture/build/c6299-20261025-200726/donor/c4350.anibnd.dcx.unpacked/c4350.tae"
TAE_ENTRY = 5000000
PERSIST = 100.0  # end time of the frame-0 / after-window events (the source TAE's own "whole clip" length)

# --- MATBIN (SoulsFormats layout): header 0x38, params 0x28 each, samplers 0x30 each, values at absolute offsets
PTYPES = {0: ("?", 1), 4: ("i", 1), 5: ("i", 2), 8: ("f", 1), 9: ("f", 2), 10: ("f", 3), 11: ("f", 4), 12: ("f", 5)}


def utf16(data, offset):
    end = offset
    while data[end:end + 2] != b"\0\0":
        end += 2
    return data[offset:end].decode("utf-16-le")


def matbin(data):
    """(shader, {param: (type, value offset, values)}, [(sampler type, path)])"""
    magic, version, shader, _, _, nparams, nsamplers = struct.unpack_from("<4siqqIii", data, 0)
    if magic != b"MAB\0" or version != 2:
        raise ValueError("not a MATBIN v2")
    params, pos = {}, 0x38
    for _ in range(nparams):
        name, value, _, kind = struct.unpack_from("<qqIi", data, pos)
        fmt, count = PTYPES[kind]
        params[utf16(data, name)] = (kind, value, struct.unpack_from("<" + fmt * count, data, value))
        pos += 0x28
    samplers = []
    for _ in range(nsamplers):
        kind, path = struct.unpack_from("<qq", data, pos)
        samplers.append((utf16(data, kind), utf16(data, path)))
        pos += 0x30
    return utf16(data, shader), params, samplers


def patch_params(data, values):
    """Overwrite existing parameter values in place (same type and size; layout unchanged)."""
    out = bytearray(data)
    _, params, _ = matbin(data)
    for name, value in values.items():
        if name not in params:
            raise KeyError(f"template has no parameter {name}")
        kind, offset, old = params[name]
        fmt, count = PTYPES[kind]
        value = value if isinstance(value, (tuple, list)) else (value,)
        if len(value) != count:
            raise ValueError(f"{name}: {count} values expected, got {len(value)}")
        struct.pack_into("<" + fmt * count, out, offset, *value)
    return bytes(out)


def leaf(path):
    return path.replace("\\", "/").rsplit("/", 1)[-1].lower()


def entries(binder, names):
    found = {leaf(e.path): e for e in binder.entries}
    missing = [n for n in names if n.lower() + ".matbin" not in found]
    if missing:
        raise KeyError(f"materials absent from {binder}: {missing}")
    return {n: found[n.lower() + ".matbin"] for n in names}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def tool(*args):
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    env.pop("NR_MATBIN_ARCHIVE", None)
    r = subprocess.run([str(TOOL), *map(str, args)], capture_output=True, text=True, env=env)
    if r.returncode:
        raise RuntimeError(f"NrTool {args[0]}: {(r.stdout + r.stderr)[-800:]}")
    return r.stdout


def material_plan(draw_groups):
    """(fixes, hidden): the --draw-groups step turns the two hidden effect materials into glow materials."""
    if not draw_groups:
        return FIXES, HIDE
    fixes, hidden = dict(FIXES), dict(HIDE)
    for group in DRAW_GROUPS.values():
        hidden.pop(group["material"])
        fixes[group["material"]] = dict(group["fix"], params=dict(group["fix"]["params"]), source_params=SOURCE_PARAMS)
    return fixes, hidden


def build_entries(work, draw_groups=False):
    """{material name: new MATBIN bytes} from the current live archive."""
    FIXES, HIDE = material_plan(draw_groups)  # noqa: N806 (shadows the default plan)
    nr_shaders = {n.rsplit(".", 1)[0].lower() for n in NR_SHADERS.read_text().split()}
    entries(Binder.from_path(LIVE), list(FIXES) + list(HIDE))  # every target exists in the live archive
    checked = [n for n, f in FIXES.items() if f.get("require_source") or f.get("source_params")]
    source = entries(Binder.from_path(PRE_REMAP), checked + list(HIDE))
    for name in checked:
        for key in FIXES[name].get("source_params", ()):
            FIXES[name]["params"][key] = matbin(source[name].get_uncompressed_data())[1][key][2]
    checked = [n for n in checked if FIXES[n].get("require_source")]
    for name in checked:  # the ER material (pre-remap copy) must really use the atlas the new template expects
        _, _, original = matbin(source[name].get_uncompressed_data())
        if not any(FIXES[name]["require_source"].lower() in p.lower() for _, p in original):
            raise ValueError(f"{name}: source material does not use {FIXES[name]['require_source']}")
    plan = dict(archive=str(LIVE), out=str(work / "remapped.matbinbnd.dcx"), keep=["AAT"],
                remaps=[dict(name=n, template=f["template"], samplers={k: v for k, v in f["samplers"].items()})
                        for n, f in FIXES.items()])
    (work / "plan.json").write_text(json.dumps(plan, indent=1), encoding="utf-8")
    print(tool("matbin-remap", work / "plan.json").strip())
    remapped = entries(Binder.from_path(work / "remapped.matbinbnd.dcx"), list(FIXES))
    result = {}
    for name, fix in FIXES.items():
        data = patch_params(remapped[name].get_uncompressed_data(), fix["params"])
        shader, params, samplers = matbin(data)
        if shader.rsplit(".", 1)[0].lower() not in nr_shaders:
            raise RuntimeError(f"{name}: {shader} is not a Nightreign shader")
        for key, value in fix["params"].items():
            got = params[key][2]
            want = value if isinstance(value, (tuple, list)) else (value,)
            if any(abs(float(a) - float(b)) > 1e-5 for a, b in zip(got, want)):
                raise RuntimeError(f"{name}: {key} readback {got} != {want}")
        bad = [p for _, p in samplers if re.search(r"c4520_test|c2120_hair_shadow" if fix.get("noise_ok") else
                                                    r"crystal_|c4520_test|c2120_hair_shadow", p, re.I)]
        if bad:
            raise RuntimeError(f"{name}: noise / foreign texture still bound: {bad}")
        result[name] = data
    for name, shader in HIDE.items():
        data = source[name].get_uncompressed_data()
        got = matbin(data)[0]
        if not got.endswith(shader) or got.rsplit("\\", 1)[-1].rsplit(".", 1)[0].lower() in nr_shaders:
            raise RuntimeError(f"{name}: pre-remap material has shader {got}, expected the absent {shader}")
        result[name] = data
    return result, FIXES, HIDE


def apply(archive, new, backup_dir):
    """Replace exactly the named entries of an archive (others kept byte for byte); aligned write + read-back."""
    binder = Binder.from_path(archive)
    targets = entries(binder, list(new))
    backup_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(archive, backup_dir / archive.name)
    for name, entry in targets.items():
        entry.set_uncompressed_data(new[name])
    raw = aligned_bytes(binder)
    tmp = archive.with_name(archive.name + ".owner.tmp")
    tmp.write_bytes(raw)
    check = entries(Binder.from_path(tmp), list(new))
    if any(check[n].get_uncompressed_data() != new[n] for n in new) or len(Binder.from_path(tmp).entries) != len(binder.entries):
        tmp.unlink()
        raise RuntimeError(f"read-back of {archive} differs")
    os.replace(tmp, archive)
    return sha(raw)


def stage_spec(work, draw_groups=False):
    spec = json.loads(SPEC.read_text(encoding="utf-8"))
    rows = {(r["param"], r["id"]): r for r in spec["rows"]}
    changed = []
    for rule in [m for g in DRAW_GROUPS.values() for m in g["npc_masks"]] if draw_groups else []:
        row = rows[("NpcParam", rule["npc"])]
        value = row["set"].get(rule["field"])
        if value == rule["value"]:
            continue
        if value != rule["before"]:
            raise RuntimeError(f"NpcParam {rule['npc']} {rule['field']} is {value}, expected {rule['before']}")
        row["set"][rule["field"]] = rule["value"]
        changed.append(rule)
    for rule in RESIDENT:
        row = rows[("NpcParam", rule["npc"])]
        value = row["set"].get(rule["field"])
        if value == rule["effect"]:
            continue
        if value not in (-1, None):
            raise RuntimeError(f"NpcParam {rule['npc']} {rule['field']} is occupied ({value})")
        if rule["effect"] in [v for k, v in row["set"].items() if k.startswith("spEffectID")]:
            raise RuntimeError(f"NpcParam {rule['npc']} already carries {rule['effect']} in another slot")
        if ("SpEffectParam", rule["effect"]) not in rows:
            raise RuntimeError(f"SpEffect {rule['effect']} is not in the ER spec")
        row["set"][rule["field"]] = rule["effect"]
        changed.append(rule)
    if draw_groups:  # the off-by-default group must stay off in every row of the model
        for model, group in DRAW_GROUPS.items():
            for npc in {"c8730": (1121200056, 1121202056), "c8890": (1151200085,)}[model]:
                if rows[("NpcParam", npc)]["set"].get(f"modelDispMask{group['mask']}", 0) != 0:
                    raise RuntimeError(f"NpcParam {npc} shows draw group {group['mask']}")
    if changed:
        shutil.copy2(SPEC, work / "previous_cEldenRing.json")
        tmp = SPEC.with_name(SPEC.name + ".owner.tmp")
        tmp.write_text(json.dumps(spec, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, SPEC)
    return changed


def binder_entry(binder, test):
    found = [e for e in binder.entries if test(e)]
    if len(found) != 1:
        raise RuntimeError(f"expected one matching entry, found {len(found)}")
    return found[0]


def rename_material(raw, old, new):
    """FLVER2: rewrite one material name in place (UTF-16, same slot, new name no longer than the old)."""
    if raw[:6] != b"FLVER\0" or len(new) > len(old):
        raise ValueError("not a FLVER2 or the new material name is longer")
    dummies, materials = struct.unpack_from("<ii", raw, 0x14)
    out, names = bytearray(raw), []
    for index in range(materials):
        offset = struct.unpack_from("<i", raw, 0x80 + dummies * 0x40 + index * 0x20)[0]
        names.append((utf16(raw, offset), offset))
    hits = [offset for name, offset in names if name == old]
    if [n for n, _ in names].count(new) == 1 and not hits:
        return raw, False  # already renamed
    if len(hits) != 1:
        raise RuntimeError(f"material {old} found {len(hits)} times")
    if raw.count(struct.pack("<i", hits[0])) != 1:
        raise RuntimeError(f"material name of {old} is shared")
    out[hits[0]:hits[0] + 2 * len(old)] = new.encode("utf-16-le") + bytes(2 * (len(old) - len(new)))
    return bytes(out), True


def tae_id_fixed(tae, model_id=None):
    """SoulsFormats asserts the TAE header ID (0x50) equals the ID copies at 0x90/0x94; convert_assets renamed only the
    first. Returns the TAE with 0x50 set to model_id (default: the 0x90 copy) and the previous value."""
    out = bytearray(tae)
    previous, copy = struct.unpack_from("<ii", tae, 0x50)[0], struct.unpack_from("<i", tae, 0x90)[0]
    struct.pack_into("<i", out, 0x50, copy if model_id is None else model_id)
    return bytes(out), previous


def tae_dump(path):
    out = path.with_suffix(".json")
    env = {**os.environ, "MSYS_NO_PATHCONV": "1"}
    r = subprocess.run([str(TOOL), "tae-dump", str(path), "ER", "--json", str(out)], capture_output=True, text=True,
                       env=env, cwd=ROOT / "tools/smithbox")
    if r.returncode:
        raise RuntimeError(f"tae-dump {path}: {(r.stdout + r.stderr)[-600:]}")
    return {a["id"]: a for a in json.loads(out.read_text(encoding="utf-8"))}


def mask_config(model, group, animations):
    """NrTool tae-draw-masks config: show windows in the source clips, off at frame 0 everywhere else."""
    mask, config = str(group["mask"]), {}
    for anim_id, anim in animations.items():
        if anim_id in group["windows"]:
            start, end = group["windows"][anim_id]
            windows = ([dict(start=0.0, end=start, masks={mask: 0})] if start > 0 else []) + [
                dict(start=start, end=end, masks={mask: 1}), dict(start=end, end=PERSIST, masks={mask: 0})]
        elif anim["header"].startswith("import-other") and not anim["events"]:
            continue  # takes the imported clip's events; an own event would replace them
        else:
            windows = [dict(start=0.0, end=PERSIST, masks={mask: 0})]
        config[str(anim_id)] = windows
    missing = set(group["windows"]) - set(animations)
    if missing:
        raise RuntimeError(f"{model}: window clips absent from the TAE: {sorted(missing)}")
    return dict(animations=config)


def stage_draw_groups(work):
    """Stage c8730 / c8890 chrbnd (material rename) and anibnd (TAE 233) copies under work/chr; returns the plan."""
    if not TAE_TEMPLATE.is_file():
        raise FileNotFoundError(TAE_TEMPLATE)
    out, scratch, plan = work / "chr", work / "tae_scratch", {}
    out.mkdir(parents=True)
    scratch.mkdir()
    journal = ROOT / "extracted/eldenring/full_repair/owner_visuals_20261213_draw_groups.json"
    previous = json.loads(journal.read_text(encoding="utf-8")) if journal.exists() else {}
    for model, group in DRAW_GROUPS.items():
        done = previous.get("draw_groups", {}).get(model) if previous.get("state", "").startswith("installed") else None
        if done and all(sha((d / (model + s)).read_bytes()) == r["sha256"]
                        for s, r in done["files"].items() for d in (LIVE_CHR, PACKAGE_CHR)):
            plan[model] = dict(done, already_installed=True)  # rerun after the install: nothing to change
            continue
        files = {}
        for suffix in (".chrbnd.dcx", ".anibnd.dcx"):
            live, package = LIVE_CHR / (model + suffix), PACKAGE_CHR / (model + suffix)
            if sha(live.read_bytes()) != sha(package.read_bytes()):
                raise RuntimeError(f"{live.relative_to(ROOT)} differs from the ER package copy; refusing to stage")
            files[suffix] = package
        # chrbnd: material rename (draw group prefix)
        chrbnd = Binder.from_path(files[".chrbnd.dcx"])
        flver = binder_entry(chrbnd, lambda e: e.path.lower().endswith(".flver"))
        renamed = False
        if group["rename"]:
            data, renamed = rename_material(flver.get_uncompressed_data(), *group["rename"])
            flver.set_uncompressed_data(data)
        # anibnd: TAE 233 windows. NrTool writes in place -> only ever on a scratch copy.
        anibnd = Binder.from_path(files[".anibnd.dcx"])
        tae_entry = binder_entry(anibnd, lambda e: e.entry_id == TAE_ENTRY and e.path.lower().endswith(".tae"))
        fixed, model_id = tae_id_fixed(tae_entry.get_uncompressed_data())
        tae_entry.set_uncompressed_data(fixed)
        before_path = scratch / f"{model}_before.anibnd.dcx"
        before_path.write_bytes(aligned_bytes(anibnd))
        before = tae_dump(before_path)
        existing = [a for a, v in before.items() if any(e["type"] == 233 for e in v["events"])]
        if existing:
            raise RuntimeError(f"{model}: TAE already has draw-mask events in {existing[:5]} (already staged?)")
        config = mask_config(model, group, before)
        (scratch / f"{model}_draw_masks.json").write_text(json.dumps(config, indent=1), encoding="utf-8")
        edited_path = scratch / f"{model}_edited.anibnd.dcx"
        shutil.copy2(before_path, edited_path)
        tool("tae-draw-masks", edited_path, TAE_TEMPLATE, scratch / f"{model}_draw_masks.json",
             scratch / f"{model}_draw_masks_report.json")
        after = tae_dump(edited_path)
        added = json.loads((scratch / f"{model}_draw_masks_report.json").read_text())["added"]
        expected = sum(len(w) for w in config["animations"].values())
        for anim_id, anim in before.items():  # every source event kept, exactly the planned 233 events added
            new = after[anim_id]["events"]
            plain = [e for e in new if e["type"] != 233]
            planned = config["animations"].get(str(anim_id), [])
            if len(plain) != len(anim["events"]) or len(new) - len(plain) != len(planned):
                raise RuntimeError(f"{model} anim {anim_id}: event readback differs")
        if added != expected or set(after) != set(before):
            raise RuntimeError(f"{model}: {added} draw-mask events added, {expected} planned")
        edited_tae = binder_entry(Binder.from_path(edited_path), lambda e: e.entry_id == TAE_ENTRY).get_uncompressed_data()
        restored, _ = tae_id_fixed(edited_tae, model_id)
        tae_entry.set_uncompressed_data(restored)
        staged = {}
        for suffix, binder in ((".chrbnd.dcx", chrbnd), (".anibnd.dcx", anibnd)):
            raw = aligned_bytes(binder)
            require_alignment(raw)
            path = out / (model + suffix)
            path.write_bytes(raw)
            check = Binder.from_path(path)
            original = Binder.from_path(files[suffix])
            if [(e.entry_id, e.path) for e in check.entries] != [(e.entry_id, e.path) for e in original.entries]:
                raise RuntimeError(f"{path.name}: entry list changed")
            changed = [e.path for e, o in zip(check.entries, original.entries)
                       if e.get_uncompressed_data() != o.get_uncompressed_data()]
            if len(changed) > 1:
                raise RuntimeError(f"{path.name}: more than one entry changed: {changed}")
            staged[suffix] = dict(path=str(path.relative_to(ROOT)), sha256=sha(raw), base_sha256=sha(files[suffix].read_bytes()),
                                  changed=changed)
        meshes = tool("flver-meshes", out / (model + ".chrbnd.dcx"))
        if group["rename"] and f"mat '{group['rename'][1]}' {group['material']}.matxml" not in meshes:
            raise RuntimeError(f"{model}: renamed material not found by flver-meshes")
        plan[model] = dict(material=group["material"], mask=group["mask"], renamed=group["rename"] if renamed else None,
                           windows={str(k): v for k, v in group["windows"].items()}, tae_events_added=added,
                           npc_masks=group["npc_masks"], files=staged)
    shutil.rmtree(scratch)
    return plan


def install_chr(plan, backup_dir):
    """Copy the staged chrbnd / anibnd to mod/chr and the ER package (both must still be the staged base)."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    for model, item in plan.items():
        if item.get("already_installed"):
            continue
        for suffix, record in item["files"].items():
            staged = (ROOT / record["path"]).read_bytes()
            for target in (LIVE_CHR / (model + suffix), PACKAGE_CHR / (model + suffix)):
                current = sha(target.read_bytes())
                if current == record["sha256"]:
                    continue
                if current != record["base_sha256"]:
                    raise RuntimeError(f"{target} changed since staging; not replaced")
                folder = backup_dir / ("mod" if target.parent == LIVE_CHR else "package")
                folder.mkdir(exist_ok=True)
                shutil.copy2(target, folder / target.name)
                tmp = target.with_name(target.name + ".owner.tmp")
                tmp.write_bytes(staged)
                if sha(tmp.read_bytes()) != record["sha256"]:
                    tmp.unlink()
                    raise RuntimeError(f"write of {target} differs")
                os.replace(tmp, target)
    # ownership journals (as repair_effects.repair_tae): other ER repair tools refuse files whose digest they do not own
    partial_path, assets_path = OUT / "installed_partial.json", OUT / "assets.json"
    partial, assets = (json.loads(p.read_text(encoding="utf-8")) for p in (partial_path, assets_path))
    for model, item in plan.items():
        for suffix, record in item["files"].items():
            relative = f"chr/{model}{suffix}"
            if record["sha256"] == record["base_sha256"]:
                continue
            partial["files"]["mod/" + relative] = record["sha256"]
            for row in assets["files"]:
                if row["destination"] == relative:
                    row["sha256"] = record["sha256"]
                    row["owner_visuals_draw_group"] = dict(mask=item["mask"], material=item["material"],
                                                           tae_events_added=item["tae_events_added"])
    for path, data in ((partial_path, partial), (assets_path, assets)):
        shutil.copy2(path, backup_dir / path.name)
        tmp = path.with_name(path.name + ".owner.tmp")
        tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
        os.replace(tmp, path)


def main(install=False, draw_groups=False):
    work = OUT / ("owner-visuals-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    (work / "entries").mkdir(parents=True)
    if install:
        closed()
    done = ROOT / "extracted/eldenring/full_repair/owner_visuals_20261213_draw_groups.json"
    if not draw_groups and done.exists() and json.loads(done.read_text(encoding="utf-8"))["state"].startswith("installed"):
        raise SystemExit("the draw-group step is installed; rerun with --draw-groups (without it the bloom / wings "
                         "materials would go back to hidden)")
    new, FIXES, HIDE = build_entries(work, draw_groups)  # noqa: N806
    for name, data in new.items():
        (work / "entries" / (name + ".matbin")).write_bytes(data)
    # verified full archive (live + these entries) for inspection with `NrTool matbin`
    staged = work / "allmaterial.matbinbnd.dcx"
    shutil.copy2(LIVE, staged)
    staged_sha = apply(staged, new, work / "scratch")
    shutil.rmtree(work / "scratch")
    receipt = dict(state="staged", date=datetime.now().isoformat(timespec="seconds"),
                   materials={n: dict(sha256=sha(d), **({"hidden_original_shader": HIDE[n]} if n in HIDE else
                                                        {"template": FIXES[n]["template"], "params": FIXES[n]["params"]}))
                              for n, d in new.items()},
                   staged_archive=str(staged.relative_to(ROOT)), staged_archive_sha256=staged_sha)
    if PACKAGE.exists() and (install or not draw_groups):  # glow bloom / wings only together with their chr files
        receipt["package_archive_sha256"] = apply(PACKAGE, new, work / "previous_package")
    if draw_groups:
        receipt["draw_groups"] = stage_draw_groups(work)
    receipt["spec_changes"] = stage_spec(work, draw_groups)
    if install:
        closed()
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = ROOT / "backups" / f"material_owner_visuals_{stamp}"
        if draw_groups:  # chr first: with the old (hidden) materials the new draw group shows nothing either way
            install_chr(receipt["draw_groups"], backup / "chr")
            receipt["chr_backup"] = f"backups/material_owner_visuals_{stamp}/chr"
        receipt.update(state="installed_rendering_unverified", live_before=sha(LIVE.read_bytes()),
                       live_after=apply(LIVE, new, backup), backup=f"backups/material_owner_visuals_{stamp}/{LIVE.name}")
    (work / "receipt.json").write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    name = "owner_visuals_20261213" + ("_draw_groups" if draw_groups else "")
    journal = ROOT / "extracted/eldenring/full_repair" / (name + ".json")
    if not install and journal.exists() and json.loads(journal.read_text(encoding="utf-8"))["state"].startswith("installed"):
        journal = journal.with_name(name + "_staged.json")  # keep the install receipt
    journal.write_text(json.dumps(receipt, indent=1), encoding="utf-8")
    print(f"{receipt['state']}: {len(new)} materials ({len(HIDE)} hidden), spec changes {len(receipt['spec_changes'])}"
          + (f", draw groups {', '.join(receipt['draw_groups'])} (chr staged under {work / 'chr'})" if draw_groups else "")
          + f"; {work}")
    if receipt["spec_changes"] or install:
        print("regulation: run `bash tools/ror2/reinstall_regulation.sh` (game closed) for the spec rows "
              "(Midra head effect" + (", Bayle modelDispMask0" if draw_groups else "") + ")")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", action="store_true", help="also replace the entries in the live mod/ archive")
    parser.add_argument("--draw-groups", action="store_true",
                        help="3. / 8. faithful: Malenia bloom / Bayle wings as glow materials in an off-by-default draw "
                             "group shown by TAE 233 windows (c8730 / c8890 chrbnd + anibnd, NpcParam 1151200085)")
    args = parser.parse_args()
    main(args.install, args.draw_groups)
