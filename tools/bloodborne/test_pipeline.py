"""End-to-end check of the Bloodborne import pipeline on the DARK SOULS III fixture (make_fixture.py), with assertions.

    tools/.venv/Scripts/python.exe tools/bloodborne/test_pipeline.py [--rebuild-fixture] [--skip-tool-build]

Runs every stage that works on real files before the owner's Bloodborne dump exists: dump detection + PSF, catalog,
PS4 texture tiling round trip, identification (placement -> NpcParam -> NpcThinkParam -> goal), extraction (hk2014
clips, TAE, AI disassembly), controller table, sound pack and the staged Nightreign package (no install, nothing in
mod/). Result: extracted/bloodborne/fixture/pipeline_test.json. Bloodborne-specific contents (BB TAE ids, BB params,
PS4 audio codecs, effects) and in-game behaviour are NOT covered; the result says so.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).parent))
from bb_common import ENV, OUT, PY, ROOT, nrtool, read_json, write_json  # noqa: E402

FIXTURE = OUT / "fixture"
TITLE = FIXTURE / "FIXTURE00"
ROSTER = FIXTURE / "roster.json"


def run(*args):
    result = subprocess.run([PY, *map(str, args)], cwd=ROOT, env=ENV, capture_output=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise AssertionError(f"{Path(args[0]).name} failed:\n{(result.stdout + result.stderr)[-1500:]}")
    return result.stdout


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rebuild-fixture", action="store_true")
    p.add_argument("--skip-tool-build", action="store_true")
    a = p.parse_args()
    tools = ROOT / "tools/bloodborne"
    checks = {}

    def check(name, ok, detail):
        checks[name] = {"ok": bool(ok), "detail": detail}
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)

    if a.rebuild_fixture or not TITLE.exists():
        run(tools / "make_fixture.py")
    out = run(tools / "bb_source.py", "status", "--game-dir", TITLE, "--roster", ROSTER)
    check("dump detection", "fixture:   True" in out and "APP_VER 01.09" in out, out.splitlines()[2:4])

    # PS4 tiling: deswizzled fixture textures equal the original PC textures, every mip.
    nrtool("bb-tpf", FIXTURE / "test_tex_ps4", TITLE / "dvdroot_ps4/chr/c5030_2.tpf.dcx")
    nrtool("bb-tpf", FIXTURE / "test_tex_pc", FIXTURE / "ds3_raw/c5030.texbnd.dcx")
    rows = read_json(FIXTURE / "test_tex_ps4/textures.json")

    def pixels(path):  # image data after the DDS header (the headerizer writes its own header flags)
        data = path.read_bytes()
        return data[148 if data[84:88] == b"DX10" else 128:]
    same = [r["name"] for r in rows if pixels(FIXTURE / "test_tex_ps4" / f"{r['name']}.dds")
            == pixels(FIXTURE / "test_tex_pc" / f"{r['name']}.dds")]
    check("PS4 texture round trip", rows and len(same) == len(rows) and all(r["platform"] == "PS4" for r in rows),
          f"{len(same)}/{len(rows)} textures: pixel data (all mips) identical after tiling + deswizzle")

    run(tools / "bb_identify.py", "--game-dir", TITLE, "--roster", ROSTER)
    ident = read_json(FIXTURE / "identity.json")["models"]["fixture"]
    check("identification", ident["status"] == "CONFIRMED" and ident["battle_goal"] == 503000,
          f"{ident['map']} npc {ident['npc_param']} goal {ident['battle_goal']} ({ident['evidence']})")

    run(tools / "bb_extract.py", "fixture", "--game-dir", TITLE, "--roster", ROSTER)
    src = FIXTURE / "src/c5030"
    manifest = read_json(src / "export/clips/manifest.json")
    ok = [c for c in manifest["clips"] if c["status"] == "ok"]
    rooted = [c for c in ok if c["root_motion"]]
    check("hk2014 animations", manifest["clips"] and len(ok) == len(manifest["clips"]),
          f"{len(ok)}/{len(manifest['clips'])} clips, {len(rooted)} with root motion, layouts {sorted({c['layout'] for c in ok})}")
    report = read_json(src / "extract_report.json")
    check("battle AI found + disassembled", report["ai"]["status"] == "FOUND" and report["ai"]["files"][0]["disassembly"],
          report["ai"]["files"][0])

    run(tools / "bb_tae_map.py", "--source", "DS3", "--out", FIXTURE / "tae_event_map_ds3_nr.json")
    run(tools / "bb_ai.py", "fixture", "--roster", ROSTER, "--fixture")
    ai = read_json(src / "ai.json")
    heads = [k for k in ai["attacks"] if k.startswith("9")]
    chains = [k for k, v in ai["attacks"].items() if v.get("combo_branches")]
    check("controller table from the goal", len(heads) >= 5 and chains, f"{len(heads)} acts, {len(chains)} with original combo chains")

    args = [tools / "build_bb_enemy.py", "fixture", "--game-dir", TITLE, "--roster", ROSTER]
    out = run(*args, *(["--skip-tool-build"] if a.skip_tool_build else []))
    work = Path(out.strip().splitlines()[-1].rsplit(" ", 1)[0])
    build = read_json(work / "build_report.json")
    package = sorted(p.name for p in (work / "package/chr").iterdir())
    check("staged Nightreign package", build["status"] == "staged" and {"c6299.chrbnd.dcx", "c6299.anibnd.dcx", "c6299.behbnd.dcx",
          "c6299_h.texbnd.dcx"} <= set(package), f"{package}; {build['requestable']} requestable clips, {build['attacks']} actions")
    tae = build["tae"]["counts"]
    check("attack events converted", tae.get("converted type 1 -> 1", 0) > 0, {k: v for k, v in tae.items() if k.startswith("converted")})
    audio = build["audio"]
    check("sound pack", audio.get("coverage", 0) >= 0.9, f"coverage {audio.get('coverage')} ({audio.get('fev_layout')} bank)")
    check("nothing installed", not (ROOT / "mod/chr/c6299.chrbnd.dcx").exists() and not (ROOT / "mod/audio/c6299").exists(),
          "fixture output stays in extracted/bloodborne/fixture")
    result = {"checks": checks, "all_passed": all(c["ok"] for c in checks.values()), "build": str(work),
              "not_covered": ["Bloodborne TAE event ids and BB param layouts (only the BB templates / paramdefs, not BB files)",
                              "PS4 hk2014 class layout (DS3 data selects the PC layout)", "PS4 audio codec",
                              "Bloodborne effects", "anything in the running game"]}
    write_json(FIXTURE / "pipeline_test.json", result)
    print(f"{'ALL PASSED' if result['all_passed'] else 'FAILED'} -> {FIXTURE / 'pipeline_test.json'}")
    return 0 if result["all_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
