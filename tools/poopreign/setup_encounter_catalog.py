"""Materialize full rating coverage and vanilla Nightlord boss-pool intentions.

Metadata only: no controller export, tests, builds, game launch or installation.
Unclassified assets and incomplete imports get explicit provisional/reference
ratings and an integration hold; a number alone cannot certify a spawn adapter.
"""
import json
from pathlib import Path
import re

import difficulty
import universal_pools

ROOT = difficulty.ROOT
NIGHTLORDS = ROOT / "data/poopreign/vanilla_nightlord_bosses.json"


def write(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


def make_nightlords(defs):
    # Use all named final expeditions, including DLC and enhanced rows missing
    # from the older Limveld-only pool export. Row 100 is a mode, not a fight.
    names_path = ROOT / "tools/smithbox/Assets/PARAM/NR/Param Row Names/English/NightBossMenuParam.json"
    names = {r["ID"]: r["Entries"][0] for r in difficulty.read(names_path)["Entries"] if r["Entries"]}
    available = {r["id"] for r in difficulty.read(ROOT / "extracted/nightreign/params/NightBossMenuParam.json")["rows"]}
    old = difficulty.read(NIGHTLORDS) if NIGHTLORDS.exists() else {"entries": []}
    previous = {e["id"]: e for e in old["entries"]}
    rows = []
    for menu, name in sorted(names.items()):
        if menu == 100 or menu not in available:
            continue
        id_ = "vanilla.nightlord." + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
        enhanced = name.startswith("[")
        # Identification references only; these are not a complete source
        # contract and do not authorize selecting a lone body as the fight.
        subject = name.split(" / ")[-1].lower()
        references = sorted(k for k, d in defs.items() if subject in d.get("display_name", "").lower())
        rating = 10 if enhanced else 9.5
        row = dict(id=id_, display_name=name, source_game="Nightreign", kind="boss",
                   origin="existing", status="PENDING_ADAPTER", spawnable=False,
                   definition="data/poopreign/vanilla_nightlord_bosses.json",
                   original_menu_row=menu, variant="enhanced" if enhanced else "standard",
                   intended_pools=["boss", "field_boss", "poi", "night1", "night2"],
                   excluded_pools=["custom_nightlord"], source_registry_ids=references,
                   integration_status="PENDING_ADAPTER",
                   integration_reason="Complete vanilla Nightlord encounter/phase/arena adapter required; individual bodies are not a complete boss fight.",
                   default_rating=rating, weight=1,
                   notes="Owner moved the vanilla final fight into the general boss roster. Rating bands and clearance still constrain actual placements. This planning row does not enable an adapter.")
        # Preserve developer-owned completion work or owner edits on refresh.
        row.update(previous.get(id_, {}))
        rows.append(row)
    document = dict(schema=1, comment="Vanilla final Nightlord encounters belong to the GENERAL BOSS pool, never to the owner's custom Nightlord pool. All known menu fights included, one entry per complete fight; actor/phase references do not add votes. Pending adapters stay disabled.", entries=rows)
    write(NIGHTLORDS, document)
    return rows


def run():
    defs = universal_pools.definitions()
    nightlords = make_nightlords(defs)
    data = difficulty.read(difficulty.RATINGS)
    added = 0
    for id_, d in {**defs, **{e["id"]: e for e in nightlords}}.items():
        if d.get("spawn_difficulty"):
            continue  # Importer's inline metadata remains authoritative.
        p = data["entries"].get(id_)
        kind = d.get("kind", "unknown")
        model = d.get("model", d.get("spawn", {}).get("model", ""))
        is_lord = id_.startswith("vanilla.nightlord.") or (model.startswith("c") and model[1:].isdigit() and 7500 <= int(model[1:]) <= 7699)
        if p is None:
            added += 1
            p = dict(rating=d.get("default_rating", 6 if kind in ("boss", "miniboss") else 5),
                     role="boss" if kind in ("boss", "miniboss") else "enemy", weight=1,
                     integration_hold=True, rating_usage="pending_review",
                     confidence="provisional", evidence_scope="identity_unresolved",
                     source_progression="Source identity/progression not yet established; reference rating pending classification",
                     basis="Explicit coverage placeholder; not researched progression or proof of combat eligibility.")
        if is_lord and p.get("confidence") != "owner_directed":
            enhanced = d.get("variant") == "enhanced" or "everdark" in d.get("display_name", "").lower()
            p.update(rating=10 if enhanced else 9.5, role="boss", confidence="estimated",
                     evidence_scope="source_role_context", progression_rating=10 if enhanced else 9.5,
                     challenge_adjustment=0, source_progression="Nightreign final Nightlord encounter" + (" / enhanced variant" if enhanced else ""),
                     basis="Owner: vanilla Nightlords move to the general boss pool. Standard finale anchor 9.5, enhanced anchor 10; not individual comparative gameplay measurements.")
        # Neutral props/unknown discovered assets are shown for completeness,
        # but their provisional score must not silently approve later imports.
        if kind not in ("boss", "miniboss", "enemy"):
            p.update(integration_hold=True, rating_usage="reference_only",
                     integration_note="Unclassified/non-independent registry item; classify and review explicitly before independent combat selection.")
        if id_.startswith("mhw.") and not d.get("spawn_difficulty"):
            p.update(integration_hold=True, integration_note="Claude-owned active import: provisional central rating only. Importer must supply/review spawn_difficulty before eligibility. Import files untouched.",
                     source_progression="Active external import; provisional integration rating pending importer review")
        if id_.startswith("vanilla.nightlord."):
            p.update(integration_hold=True, rating_usage="complete_encounter_pending",
                     integration_note=d["integration_reason"])
        data["entries"][id_] = p
    data["coverage_policy"] = dict(scope="Every registered identity plus complete vanilla Nightlord planning rows has an effective numeric rating; inline importer metadata takes precedence.",
                                   unclassified="Explicit provisional/reference rating with integration_hold; never silent combat eligibility.",
                                   future_imports="New import requires explicit reviewed progression metadata; coverage placeholders cannot approve it.")
    write(difficulty.RATINGS, data)
    print(f"Added {added} explicit coverage records; catalogued {len(nightlords)} vanilla final fights for the general boss pool. Metadata only; no tests or installation.")


if __name__ == "__main__":
    run()
