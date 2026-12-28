"""What belongs to the Great Hollow map (owner 2026-12-23: nothing of ours goes there, it is too different from Limveld).

    from runs_great_hollow import patterns, own_tile, check

The game's own data says it, no list is typed in here:
- LotResultMapPatternFlag gives each layout (patternId) its MapPatternSet row and the event flags the game sets for it.
  Great Hollow = rows 1004, 1014 .. 1094 (named "Great Hollow (DLC)"), 80 of the 520 layouts. Exactly these set flag 7604,
  which is the test the DLL uses (poopreign::InGreatHollow, src/poopreign/great_hollow.hpp).
- Its open-world tiles are the m60 files with version 4 (m60_XX_YY_40). A grid cell without a version 4 can only show its
  _00 file there, so such a _00 tile is shared."""
FLAG = 7604


def patterns(db):
    """The patternIds of the Great Hollow, from any object with .table(name) -> {row id: fields}; three sources must agree."""
    rows = list(db.table("LotResultMapPatternFlag").values())
    by_set = {r["patternId"] for r in rows if 1000 <= r["patternSetId"] < 1100 and r["patternSetId"] % 10 == 4}
    by_flag = {r["patternId"] for r in rows if r["eventFlag"] == FLAG}
    if not by_set or by_set != by_flag: raise SystemExit(f"Great Hollow layouts unclear: {sorted(by_set ^ by_flag)}")
    lots = db.table("LotResultSmallBaseAndSpot").values()
    inside, outside = ({r["attachId"] for r in lots if (r["patternId"] in by_set) == side} for side in (True, False))
    if inside & outside: raise SystemExit(f"Great Hollow shares attach points with Limveld: {sorted(inside & outside)[:9]}")
    return by_set


def own_tile(name, folders):
    """Does the Great Hollow show this m60 tile file (m60_XX_YY_VV...)? `folders`: map/mapstudio folders with every tile version."""
    if not name.startswith("m60_"): return False
    return name[10:12] == "40" or name[10:12] == "00" and not any((f/f"{name[:9]}_40.msb.dcx").exists() for f in folders)


def check(db, edits, maps, folders):
    """Fails if an edited layout row or an open-world tile of ours is in the Great Hollow. Returns the number of things looked at."""
    gh = patterns(db); bad = []; seen = 0
    for e in edits:
        if not e["param"].startswith("LotResult"): continue
        seen += 1
        if db.table(e["param"])[e["id"]]["patternId"] in gh: bad.append((e["param"], e["id"], e["set"]))
    for name in maps:
        seen += 1
        if own_tile(name, folders): bad.append(name)
    if bad: raise SystemExit(f"OURS IN THE GREAT HOLLOW ({len(bad)}): {bad[:12]}")
    return seen
