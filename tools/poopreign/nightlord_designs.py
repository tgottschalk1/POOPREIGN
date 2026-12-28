"""Owner-authored final designs and installed native-adapter activation contracts.

Author approval alone cannot enable a fight. Native packages own arena/menu,
phases, HUD and completion; pending imports/counts never gain vanilla fallback.
"""
import math
from pathlib import Path

from difficulty import ROOT, read

DESIGNS = ROOT / "data/poopreign/custom_nightlords.json"
POOL = ROOT / "data/poopreign/pools/custom_nightlords.json"
VANILLA_BOSSES = ROOT / "data/poopreign/vanilla_nightlord_bosses.json"
WORKBOOK = ROOT / "docs/Nightreign_Custom_Nightlords.xlsx"
PREFIX = "custom.nightlord."


def activation_error(config, manifest=None, compiling=False):
    cfg = config.get("nightlord", {}).get("custom_pool", {})
    final = (manifest or {}).get("custom_nightlord")
    if cfg.get("enabled") or final:
        if cfg.get("selection_policy", "custom_only") != "custom_only" or cfg.get("allow_vanilla_fallback", False):
            return "Custom Nightlords require custom_only selection and no vanilla fallback."
        if compiling:
            return ""  # The compiler still requires a complete eligible design and emits the actual adapter.
        if not cfg.get("enabled"):
            return "Installed custom Nightlord arena requires nightlord.custom_pool.enabled; uninstall its native package before disabling it."
        if not final or final.get("adapter") != "custom_nightlord_native_v1" or not (manifest or {}).get("installed"):
            return "Custom Nightlord activation requires an installed final-arena/menu/completion adapter receipt; no vanilla fallback is permitted."
        if final.get("map") != "m19_00_00_00" or final.get("menu_row") != 0 or not final.get("encounter", "").startswith(PREFIX):
            return "Invalid custom Nightlord arena/menu/identity contract."
        if final.get("vanilla_fallback") is not False or not final.get("original_bosses_removed") or not final.get("segments") or not final.get("rounds"):
            return "Incomplete custom Nightlord spawn/completion contract; no vanilla fallback is permitted."
        if final.get("health_bar", {}).get("mode") != "shared_per_round" or final["health_bar"].get("show_future") is not False:
            return "Custom Nightlord HUD must share current-round health and hide future rounds."
        expected = {"mod/map/mapstudio/m19_00_00_00.msb.dcx", "mod/event/m19_00_00_00.emevd.dcx"}
        if not expected.issubset((manifest or {}).get("package_files", {})):
            return "Custom Nightlord receipt has no installed final map/event file hashes."
        slots = {e.get("slot") for e in (manifest or {}).get("encounters", [])}
        if not set(final["segments"]).issubset(slots):
            return "Custom Nightlord completion segments are missing from the installed actor manifest."
    return ""


def legacy_transfers():
    """Reserve historical source IDs, including shelved designs, against reuse."""
    if not DESIGNS.exists():
        return {}
    return {d["source"]["encounter_id"]: d["id"] for d in read(DESIGNS).get("entries", [])
            if d.get("source", {}).get("encounter_id")}


def design_dependencies(design, defs):
    from universal_pools import native_override_owners
    missing, unresolved, held = set(), set(), set()
    overrides = native_override_owners(defs)

    def actor(a):
        if "id" in a:
            id_ = a["id"]
            if id_ not in defs:
                missing.add(id_)
            else:
                d = defs[id_]
                if not d.get("spawnable") or str(d.get("status", "")).upper() not in ("PLAYABLE", "EXISTING", "IMPLEMENTED_PENDING_USER_TEST", "COMPLETE"):
                    held.add(id_)
                if d.get("universal_exclude_reason") or d.get("spawn_difficulty", {}).get("integration_hold"):
                    held.add(id_)
                model = d.get("spawn", {}).get("model")
                if d.get("native_assets") and model in overrides:
                    held.add(id_ + " (native model " + model + " shadowed by " + ", ".join(overrides[model]) + ")")
        elif "missing" in a:
            missing.add(a["missing"])
        elif "unspecified" in a:
            unresolved.add(a["unspecified"])
        elif "roster" in a:
            valid = a["roster"] == "every_boss" or (a["roster"] == "source_roster" and a.get("source") in ("ds1", "ds2", "ds3", "sekiro", "er", "ror2", "valheim", "minecraft") and a.get("role") in ("enemy", "boss"))
            if not valid or type(a.get("batch")) is not int or a["batch"] <= 0:
                unresolved.add("unsupported dynamic roster: " + a["roster"])
        if a.get("count") is None and "roster" not in a:
            unresolved.add("count: " + str(a.get("id") or a.get("missing") or a.get("unspecified")))

    for stage in design.get("stages", []):
        for a in stage.get("actors", []):
            actor(a)
        for branch in stage.get("branches", []):
            for a in branch.get("spawn", []):
                actor(a)
        for a in stage.get("intermission", {}).get("actors", []) if isinstance(stage.get("intermission"),dict) else []:
            actor(a)
        if stage.get("staggered") and not stage.get("stagger_s"):
            unresolved.add("staggered entrance timing")
        if stage.get("interpreted"):
            unresolved.add("legacy half-health trigger is an interpretation, pending owner timing")
    return sorted(missing), sorted(unresolved), sorted(held)


def pool_document(designs, defs):
    """Prepare status receipts without treating a design as installed combat."""
    pending, seen = [], set()
    for design in designs.get("entries", []):
        placement = design.get("placement", "custom_nightlord")
        if placement not in ("custom_nightlord", "night1", "night2", "poi"):
            raise ValueError("Unknown owner-authored encounter placement: " + str(placement))
        id_ = design.get("id", "")
        if not id_.startswith(PREFIX) or id_ in seen:
            raise ValueError("Custom Nightlord IDs must be unique and start with " + PREFIX)
        seen.add(id_)
        status = design.get("status", "DRAFT")
        if status not in ("DRAFT", "APPROVED", "SHELVED"):
            raise ValueError("Design status must be DRAFT, APPROVED or SHELVED: " + id_)
        rating = design.get("difficulty")
        if rating is not None and (isinstance(rating, bool) or not isinstance(rating, (int, float)) or not math.isfinite(rating) or not 1 <= rating <= 10):
            raise ValueError("Custom Nightlord difficulty must be 1..10: " + id_)
        if status == "APPROVED" and (rating is None or not design.get("name")):
            raise ValueError("Approved custom Nightlord needs a name and difficulty: " + id_)
        weight = design.get("weight", 1)
        if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not math.isfinite(weight) or weight <= 0:
            raise ValueError("Custom Nightlord weight must be positive: " + id_)
        if placement != "custom_nightlord":
            continue
        missing, unresolved, held = design_dependencies(design, defs)
        reason = "owner design is " + status.lower()
        if status == "APPROVED":
            reason = "native custom Nightlord package not installed; final HUD/flow need gameplay verification"
            if not design.get("stages"):
                reason += "; no authored stages"
            if missing:
                reason += "; missing actor definitions: " + ", ".join(missing)
            if unresolved:
                reason += "; unresolved design: " + ", ".join(unresolved)
            if held:
                reason += "; actors pending integration/verification: " + ", ".join(held)
        pending.append(dict(id=id_, name=design.get("name", id_), difficulty=rating,
                            pool="custom_nightlord", status=status, enabled=False, reason=reason))
    return dict(schema=1, comment="Custom-only final/day-3 authoring receipts. Runtime selection is compiled into the native final package; exporting metadata does not activate a fight. No vanilla/ordinary-boss fallback.",
                entries=[], pending=pending)


def pending_vanilla_bosses(root=ROOT, canonical_ids=()):
    path = Path(root) / "data/poopreign/vanilla_nightlord_bosses.json"
    if not path.exists():
        return []
    return [dict(encounter=e["id"], reason=e["integration_reason"], intended_pools=e["intended_pools"])
            for e in read(path)["entries"] if e.get("integration_status") != "IMPLEMENTED" or e.get("canonical_registry") not in canonical_ids]
