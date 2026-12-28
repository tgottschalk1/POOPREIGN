"""Per-model coverage of the staged DARK SOULS II builds: what each build report actually proves.

    tools/.venv/Scripts/python.exe tools/ds2/ds2_build_coverage.py

Reads every extracted/ds2/build/<dst>-<ts>/build_report.json (newest per dst wins) and reports, per model, the
gates that ran and their results. A build directory without a report is a FAILED attempt and is counted as such -
the number of directories is not the number of validated models.

Gates reported (all are source/mesh checks, NOT in-game evidence):
  skin        flver-skin-check worst vertex displacement vs the source model (build fails above 0.35 m)
  bones       wide_bone_indices: any mesh skinned above bone 255, which Nightreign cannot draw (build fails)
  dummies     dummy_check worst movement of a hit/emitter anchor through conversion
  clips       converted animation count and how many the controller can request
  attacks     judges / attack rows / bullets from the DS2 behaviour tables
  bullets     bullets with no damage row, attacks with no hit shape, timed-child conversions
  tier        the Nightreign difficulty tier written onto the NpcParam row
  status      DS2 status build-up converted to native SpEffects
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from ds2_common import OUT, ROOT, read_json  # noqa: E402


OK_STATUS = ("staged", "installed")


def newest_reports():
    """{dst: (path, report)} newest SUCCESSFUL build per destination, plus every attempt that did not succeed.

    A build_report.json is written even when the build aborted (`status: "failed"`), so the presence of a report is
    NOT evidence of a validated model - only a status in OK_STATUS is."""
    builds, failed = {}, []
    for d in sorted((OUT / "build").glob("c6[0-9][0-9][0-9]-*")):
        report = d / "build_report.json"
        if not report.exists():
            failed.append({"build": d.name, "why": "no build_report.json (aborted before it was written)"})
            continue
        data = read_json(report)
        if data.get("status") not in OK_STATUS:
            failed.append({"build": d.name, "why": f"status {data.get('status')!r}",
                           "error": str(data.get("error", ""))[:200]})
            continue
        dst = d.name.split("-")[0]
        if dst not in builds or d.name > builds[dst][0].name:
            builds[dst] = (d, data)
    return builds, failed


def row(dst, d, report):
    t = report.get("translation") or {}
    skin = report.get("skin_check") or {}
    dummy = report.get("dummy_check") or {}
    tae = report.get("tae") or {}
    return {
        "dst": dst, "chr": report.get("source") if isinstance(report.get("source"), str) else report.get("model"),
        "build": d.name, "status": report.get("status"),
        "variants": [v if isinstance(v, str) else v.get("id") for v in (report.get("variants") or [])]
                    or list((report.get("balance") or {}).get("applied") or {}),
        "skin_worst_m": round(skin.get("worst_m", -1), 6), "skin_worse_meshes": len(skin.get("worse_meshes") or []),
        "wide_bone_indices": report.get("wide_bone_indices"),
        "dummies": dummy.get("dummies"), "dummy_worst_m": round(dummy.get("worst_m", -1), 8),
        "clips": tae.get("animations") or report.get("requestable"),
        "judges": t.get("judges"), "attacks": t.get("attacks"), "bullets": t.get("bullets"),
        "unresolved_events": len(t.get("unresolved") or []),
        "bullets_without_damage": len(t.get("bullets_without_damage") or []),
        "attacks_without_hit_shape": len(t.get("attacks_without_hit_shape") or []),
        "missing_dummies": len(t.get("missing_dummies") or {}),
        "per_variant_attack_rows": len(t.get("per_variant_attack_rows") or []),
        "emitters": len(t.get("emitters") or {}),
        "tier": {k: v.get("tier") for k, v in (report.get("difficulty_tier") or {}).items()},
        "statuses": len((report.get("statuses") or {}).get("applied") or {}),
        "status_unmapped": (report.get("statuses") or {}).get("no_nightreign_equivalent") or {},
        "grabs": len(report.get("grabs") or []),
        # A grab is only playable with the SHARED player receivers; the per-model status never saw them.
        "grabs_receiver_installed": report.get("grabs_receiver_installed"),
        # Critical receivers resolved against the model's own victim clips, and the ones the source actor lacks.
        "critical_receivers": (report.get("critical_receivers") or {}).get("resolved"),
        "critical_unsupported": (report.get("critical_receivers") or {}).get("unsupported"),
        "vfx": (report.get("vfx") or {}).get("status"),
        # status alone said "ok" for 16 models that built nothing: carry the counts next to it.
        "vfx_wanted": (report.get("vfx") or {}).get("wanted"),
        "vfx_converted": (report.get("vfx") or {}).get("converted_sources"),
        "vfx_effects": len(((report.get("vfx") or {}).get("jobs") or {})),
        "vfx_binder": (report.get("vfx") or {}).get("binder"),
        "audio": (report.get("audio") or {}).get("status"),
        "limitations": len(report.get("limitations") or []),
    }


def main(write=True):
    builds, failed = newest_reports()
    roster = read_json(ROOT / "data/ds2_roster.json")["models"]
    expected = {m["dst"]: m["chr"] for m in roster}
    rows = [row(dst, d, r) for dst, (d, r) in sorted(builds.items())]
    out = {"built": rows, "build_dirs_without_report": failed,
           "roster_models": len(expected), "models_with_a_report": len(rows),
           "models_never_built": sorted(set(expected) - set(builds))}
    if write:
        (ROOT / "logs/ds2_build_coverage.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    hdr = (f"{'dst':6} {'chr':6} {'skin_m':>9} {'bones':>5} {'dmy':>4} {'clips':>5} {'judge':>5} {'atk':>4} {'bul':>4} "
           f"{'unres':>5} {'nodmg':>5} {'noshape':>7} {'tier':>5} {'stat':>4} {'grab':>4} {'recv':>12} {'vfx':>14}")
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        tier = sorted({v for v in r["tier"].values() if v})
        # grab = wired grabs / shared receivers present; recv = criticals resolved / unsupported; vfx = converted of wanted
        receivers = r["grabs_receiver_installed"] or {}
        grab = f"{r['grabs']}{'+R' if r['grabs'] and receivers and all(receivers.values()) else ''}"
        recv = (f"{len(r['critical_receivers'] or {})}/{len(r['critical_receivers'] or {}) + len(r['critical_unsupported'] or [])}"
                if r["critical_receivers"] is not None else "?")
        vfx = (f"{r['vfx']}" if r["vfx_wanted"] is None
               else f"{r['vfx_converted'] if r['vfx_converted'] is not None else 0}/{r['vfx_wanted']} {r['vfx']}")
        print(f"{r['dst']:6} {str(r['chr']):6} {r['skin_worst_m']:9.6f} "
              f"{'OK' if r['wide_bone_indices'] is False else 'FAIL':>5} {str(r['dummies']):>4} {str(r['clips']):>5} "
              f"{str(r['judges']):>5} {str(r['attacks']):>4} {str(r['bullets']):>4} {r['unresolved_events']:>5} "
              f"{r['bullets_without_damage']:>5} {r['attacks_without_hit_shape']:>7} "
              f"{(str(tier[0]) if tier else '-'):>5} {r['statuses']:>4} {grab:>4} {recv:>12} {vfx:>14}")
    print(f"\nroster models {len(expected)} | with a build report {len(rows)} | "
          f"build dirs with NO report (failed attempts) {len(failed)}: {failed}")
    print(f"never built: {out['models_never_built']}")
    # Hard gates: the build itself would have refused these, so a report with one is a real defect.
    hard = [r for r in rows if r["wide_bone_indices"] or r["skin_worse_meshes"]]
    # Reported source-data gaps: DS2 rows that name a hit anchor the model does not have. ds2_params drops the shape
    # and records it (instead of emitting a sphere on the character root), so these are expected and are NOT a gate
    # failure - but they do mean that attack has no hit volume and is worth a look.
    gaps = [r for r in rows if r["bullets_without_damage"] or r["attacks_without_hit_shape"] or r["missing_dummies"]]
    print(f"models failing a hard gate (skin / bone budget): {[r['dst'] for r in hard] or 'none'}")
    for r in gaps:
        print(f"  reported source gap {r['dst']}: missing_dummies={r['missing_dummies']} "
              f"attacks_without_hit_shape={r['attacks_without_hit_shape']} "
              f"bullets_without_damage={r['bullets_without_damage']}")
    # Shared-dependency gaps: a per-model report cannot be "fully functional" while these hold (2026-11-02).
    # An absent key is NOT evidence of installed receivers: a report from before 2026-11-02 simply never looked.
    no_receiver = [r["dst"] for r in rows if r["grabs"]
                   and not (r["grabs_receiver_installed"] and all(r["grabs_receiver_installed"].values()))]
    empty_vfx = [r["dst"] for r in rows if (r["vfx_wanted"] or 0) > 0 and not r["vfx_effects"]]
    unresolved_crit = {r["dst"]: r["critical_unsupported"] for r in rows if r["critical_unsupported"]}
    unchecked_crit = [r["dst"] for r in rows if r["critical_receivers"] is None]
    for dst in no_receiver:
        print(f"  SHARED GAP {dst}: grabs wired, shared player receivers NOT installed "
              f"(tools/ds2/build_ds2_grabs.py --install)")
    for dst in empty_vfx:
        print(f"  SHARED GAP {dst}: {dict((r['dst'], r['vfx_wanted']) for r in rows)[dst]} wanted source effect(s), 0 built")
    if unchecked_crit:
        print(f"  STALE {unchecked_crit}: built before critical receivers were resolved against the model's own clips")
    for dst, kinds in sorted(unresolved_crit.items()):
        print(f"  UNSUPPORTED {dst}: no usable source victim motion for {kinds} - no converted a79 clip, or a clip "
              "with no record in its own timeact (the native critical does not apply instead of freezing)")
    out["hard_gate_failures"] = [r["dst"] for r in hard]
    out["reported_source_gaps"] = [r["dst"] for r in gaps]
    out["shared_dependency_gaps"] = {"grabs_without_receivers": no_receiver, "effects_wanted_none_built": empty_vfx,
                                     "critical_receivers_unsupported": unresolved_crit,
                                     "built_before_receiver_resolution": unchecked_crit}
    if write:
        (ROOT / "logs/ds2_build_coverage.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    else:
        print("(--no-write: logs/ds2_build_coverage.json not touched)")
    return out


if __name__ == "__main__":
    import argparse
    # The log is a snapshot of the installs: regenerating it mid-run is how it came to claim nine models were never
    # built while all 20 were installed. --no-write prints the same table without replacing the file.
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--no-write", action="store_true", help="print the coverage table without rewriting the log")
    main(write=not p.parse_args().no_write)
