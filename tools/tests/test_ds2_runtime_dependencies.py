"""Regressions for the SHARED DARK SOULS II runtime dependencies (tools/ds2), 2026-11-02.

    tools/.venv/Scripts/python.exe tools/tests/test_ds2_runtime_dependencies.py

Each check states a runtime fact that was wrong before this date and names what it broke. These are the dependencies
no per-model gate owns, so `validate_roster.py --assets` reported 0 DS2 problems while:

  * all four installed paired grabs pointed at c0000 receiver families that had never been installed, and the tool
    that installs them could not run at all (it read a Sekiro-workspace skeleton.json and patched mod/chr/c0000*,
    neither of which exists on a clean checkout);
  * every critical receiver named 12000 / 12100 (no DS2 model has either) or inherited the donor's 11050 / 11060,
    which the behaviour graph left unmapped on all 20 models;
  * 16 of 20 models reported effects "ok" with 0 effects built, because the DS2 effect binders had never been
    extracted and the native FFX template path pointed at a deleted build directory.

Checks that need an extracted character, the owner's DS2 install or an installed mod/ are skipped with a message, so
the file is useful on a fresh clone.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/ds2"))
sys.path.insert(0, str(ROOT / "tools/ds3"))
sys.path.insert(0, str(ROOT / "tools/convert"))
import build_ds2_enemy as ds2b  # noqa: E402
import ds2_fx_extract  # noqa: E402
import ds2_vfx  # noqa: E402
import sekiro_params  # noqa: E402
from ds2_common import GRAB_RECEIVER_ARCHIVES, NATIVE_PLAYER, OUT, PLAYER_BASE, read_json  # noqa: E402

FAILURES, SKIPPED = [], []


def check(name, condition, detail=""):
    print(f"{'PASS' if condition else 'FAIL'} {name}{(' - ' + detail) if detail else ''}")
    if not condition:
        FAILURES.append(name)


def skip(name, why):
    print(f"SKIP {name} - {why}")
    SKIPPED.append(name)


# --------------------------------------------------------------------------------- critical receivers

def test_a_receiver_row_is_omitted_rather_than_broken():
    """c6412 (Darklurker) has no a79 victim motion at all. Shipping 13641200 with defAnimId 12100 told the engine to
    play an animation the model does not have; omitting the row makes the native riposte simply not apply."""
    none = sekiro_params.receiver_rows("c6412", "human", {"backstab": None, "riposte": None}, backstab=False)
    check("a human receiver with no victim clip emits no row", none == [], str(none))
    large = sekiro_params.receiver_rows("c6409", "large", {"critical": None})
    check("a large receiver with no victim clip emits no row", large == [], str(large))


def test_existing_rosters_keep_their_receiver_rows():
    """receiver_rows is shared with Sekiro and DARK SOULS III: their callers pass real ids and must be unchanged."""
    human = sekiro_params.receiver_rows("c1010", "human", {"backstab": 12000, "riposte": 12100})
    check("Sekiro human receivers unchanged",
          [(r["id"], r["copy_from"], r["set"]["defAnimId"]) for r in human]
          == [(11101000, 11435000, 12000), (13101000, 13435000, 12100)], str(human))
    large = sekiro_params.receiver_rows("c4602", "large", {"backstab": 12000, "riposte": 12100})
    check("large receivers keep the donor defAnimId when no critical is given",
          [(r["id"], r["copy_from"], r["set"]) for r in large]
          == [(14460200, 14460000, {"DefChrId": 4602}), (17460200, 17460000, {"DefChrId": 4602})], str(large))


def test_criticals_resolve_to_the_characters_own_victim_motion():
    loco = {"dead": 170010, "posture_break": 161230}
    full = {79020010, 79030010, 79040010, 170010}
    receivers, roles, states, report = ds2b.critical_receivers(full, "human", loco)
    check("backstab resolves to CatchBackStab", receivers["backstab"] == 79020010, str(receivers))
    check("riposte resolves to CatchParryBreak", receivers["riposte"] == 79030010, str(receivers))
    check("the native receiver states are mapped onto them",
          {k: v["to"] for k, v in roles.items()} ==
          {"11000": 79020010, "11070": 79020010, "11001": 79020010, "11071": 79020010,
           "11010": 79030010, "11060": 79030010, "11011": 79030010, "11061": 79030010,
           "11012": 170010, "11062": 170010}, str(sorted(roles)))
    check("one native protocol per distinct clip", sorted(s["animation"] for s in states) == [170010, 79020010, 79030010],
          str(states))
    check("nothing is reported unsupported when the motions exist", report["unsupported"] == [], str(report))


def test_a_group_0_clip_is_never_mistaken_for_the_a79_victim_motion():
    """The shared roles() helper searches clip groups (group, 0), so for DS2 it matched nothing - but a naive port
    would have resolved logical 20010 against a000_020010 (an ordinary DS2 motion every model has)."""
    decoys = {20010, 30010, 40010, 12000, 12100, 170010}
    receivers, roles, _, report = ds2b.critical_receivers(decoys, "human", {"dead": 170010, "posture_break": 1})
    check("group-0 look-alikes do not resolve a receiver", receivers == {"backstab": None, "riposte": None}, str(receivers))
    check("no receiver role is mapped", roles == {}, str(roles))
    check("both criticals are reported unsupported", report["unsupported"] == ["backstab", "riposte"], str(report))


def test_a_large_model_falls_back_only_inside_the_critical_family():
    """c6400 / c6416 only have the backstab victim motion. The shared non-human logic (f(12100, 12000, 12110)) does
    fall back across critical kinds, so the stance-break critical plays CatchBackStab - a critical-receive motion of
    the same actor, recorded as inexact, never an ordinary hurt clip."""
    receivers, roles, _, report = ds2b.critical_receivers({79020010, 170010}, "large", {"dead": 170010, "posture_break": 1})
    check("the stance-break critical uses the backstab victim motion", receivers["critical"] == 79020010, str(receivers))
    check("it is recorded as not the exact source motion", report["detail"]["critical"]["exact"] is False,
          str(report["detail"]["critical"]))
    check("the preferred motion is named", report["detail"]["critical"]["preferred"] == "CatchGuardBreakSlash",
          str(report["detail"]["critical"]))
    check("only the large native states are mapped", sorted(roles) == ["11050", "11051", "11060", "11061"], str(sorted(roles)))


def test_a_clip_without_a_timeact_record_is_not_a_receiver():
    """c3000 (Ogre) and c3250 (Ruin Sentinels) convert a79_02_0010 / a79_04_0010 but their source timeact has no
    record for it, so there is no native receiver protocol to retime onto it. Their first rebuild shipped rows naming
    an animation with a clip and no TAE record - caught by tools/ds2/ds2_validate_globals.py, fixed here."""
    clips, tae = {79040010, 79020010, 170010}, {170010}
    receivers, roles, _, report = ds2b.critical_receivers(clips, "large", {"dead": 170010, "posture_break": 1}, tae)
    check("a clip with no timeact record does not resolve a receiver", receivers["critical"] is None, str(receivers))
    check("and no native state is mapped onto it", roles == {}, str(roles))
    check("it is reported unsupported", report["unsupported"] == ["critical"], str(report["unsupported"]))
    ok, _, _, _ = ds2b.critical_receivers(clips, "large", {"dead": 170010, "posture_break": 1}, clips)
    check("the same clip resolves once its timeact record exists", ok["critical"] == 79040010, str(ok))


def test_installed_models_agree_with_the_resolver():
    """Every DS2 model's installed clips, against the resolver: the roster-wide answer, from real data."""
    roster = read_json(ROOT / "data/ds2_roster.json")["models"]
    resolved, unsupported = {}, []
    for m in roster:
        native = OUT / "src" / m["chr"] / f"nr_animations_{m['dst']}"
        if not native.exists():
            continue
        clips = {int(p.stem[1:4]) * 1000000 + int(p.stem[5:]) for p in native.glob("a*.hkx")}
        tae = OUT / "src" / m["chr"] / "tae_ds3.json"
        tae_ids = {a["id"] for a in read_json(tae)} if tae.exists() else None
        receivers, _, _, report = ds2b.critical_receivers(clips, m["size"], {"dead": 0, "posture_break": 0}, tae_ids)
        resolved[m["dst"]] = {k: v for k, v in receivers.items() if v}
        if report["unsupported"]:
            unsupported.append(m["dst"])
    if not resolved:
        return skip("installed models agree with the resolver", "no converted DS2 clips under extracted/ds2/src")
    check("the human models with a79 clips get both receivers",
          all(len(resolved[d]) == 2 for d in ("c6403", "c6413", "c6417", "c6419", "c6420") if d in resolved),
          str({d: resolved.get(d) for d in ("c6403", "c6413", "c6417", "c6419", "c6420")}))
    check("c6412 is reported unsupported, not given a broken receiver", "c6412" not in resolved or not resolved["c6412"],
          str(resolved.get("c6412")))
    check("no model resolves 12000 / 12100",
          not any(v in (12000, 12100) for r in resolved.values() for v in r.values()), str(resolved))


# --------------------------------------------------------------------------------- effects honesty

def test_an_empty_effect_build_is_never_reported_as_converted():
    check("0 of 10 built is not a conversion claim",
          "NOT converted" in ds2b.vfx_limitation({"status": "none built", "wanted": 10, "jobs": {},
                                                  "skipped": {"84": "not in the DS2 effect binders"}}),
          ds2b.vfx_limitation({"status": "none built", "wanted": 10, "jobs": {}, "skipped": {}}))
    claim = ds2b.vfx_limitation({"status": "ok", "wanted": 10, "converted_sources": 10,
                                 "jobs": {f"{i}:None:0": i for i in range(10)}, "details": {}})
    check("a real conversion says how many", claim.startswith("source effects: 10 of 10"), claim)
    check("a character with no DS2 effect says so",
          ds2b.vfx_limitation({"status": "no effects"}).endswith("name no DS2 effect"),
          ds2b.vfx_limitation({"status": "no effects"}))
    mixed = ds2b.vfx_limitation({"status": "ok", "wanted": 13, "converted_sources": 13,
                                 "jobs": {f"{i}:None:0": i for i in range(17)}, "details": {}})
    check("native effects are not counted against source effects", mixed.startswith("source effects: 13 of 13"), mixed)


def test_the_effect_sources_are_reproducible_from_the_owners_installs():
    missing = [str(p) for p in (ds2_fx_extract.LOOSE / "sfx9999.ffxbnd.dcx",
                                ds2_fx_extract.LOOSE / "sfx9999res.ffxbnd") if not p.exists()]
    if missing:
        return skip("the effect sources are reproducible", f"DARK SOULS II not installed ({missing})")
    stamp = OUT / "fx_sources.json"
    if not stamp.exists():
        return skip("the effect sources are reproducible", "run tools/ds2/ds2_fx_extract.py first")
    report = read_json(stamp)
    check("the DS2 effect definitions are extracted", report["total_effects"] > 1000, str(report["total_effects"]))
    check("their textures are extracted", report["total_textures"] > 100, str(report["total_textures"]))
    import dlse
    built = {e["dir"] for e in report["effects"]}
    check("every directory dlse reads was extracted", {d.name for d in dlse.XML_DIRS} <= built,
          str({d.name for d in dlse.XML_DIRS} - built))
    check("every texture directory ds2_vfx reads was extracted",
          {d.name for d in ds2_vfx.TEXTURE_DIRS} <= {t["dir"] for t in report["textures"]},
          str([t["dir"] for t in report["textures"]]))


def test_the_native_effect_template_resolves_without_the_lost_workspace():
    if not (ROOT / "tools/NrTool/bin/out/NrTool.exe").exists():
        return skip("the native effect template resolves", "NrTool is not built")
    try:
        template, native = ds2_vfx.native_binders()
    except Exception as error:                       # noqa: BLE001 - the point of the check is that it resolves
        return check("the native effect template resolves", False, str(error)[-200:])
    check("the native effect template resolves", template.exists() and native.exists(), f"{template} / {native}")
    check("the legacy workspace path is still preferred when present",
          ds2_vfx.LEGACY_NATIVE_VFX.exists() == str(template).startswith(str(ds2_vfx.LEGACY_NATIVE_VFX)),
          str(template))


def test_a_wanted_effect_that_the_install_does_not_define_is_distinguished():
    """"not in the DS2 effect binders" used to be reported both for an effect the owner's DS2 does not define and for
    "nothing was ever extracted" - the second case was the real one for all 20 models."""
    if not ds2_vfx.sources_ready():
        return skip("a missing effect is distinguished from a missing extraction", "the effect sources are not extracted")
    import dlse
    dlse.load.cache_clear()
    ir, info = ds2_vfx.translate(1780)
    check("a real DS2 effect translates", ir is not None, str(info)[:120])
    ir, info = ds2_vfx.translate(999999)
    check("an undefined effect id is reported as such", ir is None and info == "not in the DS2 effect binders", str(info))


# --------------------------------------------------------------------------------- shared player receivers

def test_the_player_receiver_prerequisites_are_recoverable():
    import build_ds2_grabs as grabs
    have = {name: (ROOT / "mod/chr" / name).exists() or (PLAYER_BASE / name).exists() for name in GRAB_RECEIVER_ARCHIVES}
    if not all(have.values()):
        return skip("the player receiver prerequisites are recoverable",
                    f"not extracted yet: {[k for k, v in have.items() if not v]}")
    base, fetched = grabs.player_base()
    check("all three player archives resolve", sorted(base) == sorted(GRAB_RECEIVER_ARCHIVES), str(sorted(base)))
    check("an installed player archive wins over the vanilla cache",
          all((ROOT / "mod/chr" / n).exists() == (base[n].parent == ROOT / "mod/chr") for n in base),
          str({n: str(p.parent.name) for n, p in base.items()}))
    rig = NATIVE_PLAYER / "skeleton.json"
    if not rig.exists() and not grabs.LEGACY_SKELETON.exists():
        return skip("the native player rig is cached", "run tools/ds2/build_ds2_grabs.py")
    bones = read_json(rig if rig.exists() else grabs.LEGACY_SKELETON)["bones"]
    check("the native player rig has the fields the rebinder reads",
          len(bones) > 100 and all(k in bones[0] for k in ("name", "parent", "t", "r", "s")),
          f"{len(bones)} bones")
    check("the DS2 pipeline no longer requires the Sekiro Ogre workspace",
          "sekiro" not in str(rig) and rig.exists() or grabs.LEGACY_SKELETON.exists(), str(rig))


def test_a_rebuild_keeps_the_families_the_installed_rows_name():
    """Counting a rebuilt model's own family as taken shifted 78000-78030 to 78040-78070, which would have silently
    invalidated the four installed ThrowParam defAnimId values."""
    committed = ROOT / "data/ds2_grabs.json"
    if not committed.exists():
        return skip("a rebuild keeps the installed families", "data/ds2_grabs.json absent")
    builds = sorted((OUT / "build").glob("player-grabs-*/grabs.json"))
    if not builds:
        return skip("a rebuild keeps the installed families", "no staged player-grabs build")
    old = {c: [g["family"] for g in rows] for c, rows in read_json(committed)["models"].items()}
    new = {c: [g["family"] for g in rows] for c, rows in read_json(builds[-1])["models"].items()}
    check("a rebuild reproduces every installed receiver family", old == new, f"{old} vs {new}")
    verified = read_json(builds[-1]).get("verified") or {}
    check("the staged build verified its receiver clips, TAE records and graph slots",
          len(verified.get("slots") or []) == 5 * len(new) and verified.get("graph", {}).get("added"),
          str({k: verified.get(k) for k in ("bank_entries", "tae_animations")}))


def test_the_grab_receiver_report_is_a_real_stat():
    """build_ds2_enemy used to echo data/ds2_grabs.json, so four models reported "grabs: 1, installed" with no victim
    side installed anywhere."""
    source = (ROOT / "tools/ds2/build_ds2_enemy.py").read_text(encoding="utf-8")
    check("install_package stats mod/chr for the shared receivers",
          'report["grabs_receiver_installed"]' in source and "GRAB_RECEIVER_ARCHIVES" in source)
    check("validate_roster gates the shared receivers",
          "ds2 grab receivers" in (ROOT / "tools/validate_roster.py").read_text(encoding="utf-8"))
    # Whether the CURRENT mod/ satisfies those gates is the job of tools/ds2/ds2_validate_globals.py, which reads the
    # installed binders; this file stays independent of install state.
    check("the global validator checks the installed grab reports",
          "grabs_receiver_installed" in (ROOT / "tools/ds2/ds2_validate_globals.py").read_text(encoding="utf-8"))


def test_the_throw_row_prefix_classification():
    import ds2_validate_globals as globals_check
    kinds = {i: globals_check.KINDS.get(i // 1000000) for i in (11641700, 13641200, 14640000, 17640000, 34640000)}
    check("every installed DS2 ThrowParam row is classified", all(kinds.values()), str(kinds))
    check("a paired grab is not read as a critical receiver", kinds[34640000] == "paired grab", str(kinds))


for test in [v for k, v in sorted(globals().items()) if k.startswith("test_")]:
    print(f"\n== {test.__name__}")
    test()
print(f"\n{len(FAILURES)} failed, {len(SKIPPED)} skipped")
if FAILURES:
    print("FAILED:", ", ".join(FAILURES))
sys.exit(1 if FAILURES else 0)
