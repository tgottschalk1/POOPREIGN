"""Assign the imported layout to one copy of a reused POI per native pattern."""
from collections import defaultdict


class DaytimeLots:
    def __init__(self, rows):
        self.by_piece = defaultdict(lambda: defaultdict(list))
        for row in rows:
            fields = row["fields"]
            if fields["smallBaseMapId"] > 0 and fields["attachId"] > 0:
                self.by_piece[fields["smallBaseMapId"]][fields["patternId"]].append(row)
        self.imported = {}
        self.fallbacks = {}

    def scope(self, map_name, hostile):
        """Return eligible parts and the selected native variation, if needed."""
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        patterns = self.by_piece.get(piece, {})
        if not any(len(rows) > 1 for rows in patterns.values()):
            return hostile, None
        variants = {p["EntityData"]["Variation"] for p in hostile if p["EntityData"]["Variation"] >= 0}
        rolled = {r["fields"]["variationId"] for rows in patterns.values() for r in rows}
        usable = sorted(variants & rolled)
        if len(usable) < 2:
            return [], None
        variation = usable[0]
        self.fallbacks[piece] = usable[1:]
        return [p for p in hostile if p["EntityData"]["Variation"] == variation], variation

    def register(self, map_name, variation):
        piece = int(map_name[1:3]) * 100 + int(map_name[4:6])
        self.imported[piece] = variation

    def amendments(self):
        updates = []
        for piece, imported in sorted(self.imported.items()):
            patterns = self.by_piece[piece]
            vanilla = self.fallbacks[piece]
            for pattern, rows in sorted(patterns.items()):
                matches = sorted((r for r in rows if r["fields"]["variationId"] == imported),
                                 key=lambda r: (r["fields"]["mapIndex"], r["id"]))
                for index, duplicate in enumerate(matches[1:]):
                    variation = vanilla[(pattern + index) % len(vanilla)]
                    updates.append(dict(param="LotResultSmallBaseAndSpot", id=duplicate["id"],
                                        amend_existing=True, set=dict(variationId=variation)))
        return updates

    def audit(self, amendments):
        changed = {row["id"]: row["set"]["variationId"] for row in amendments}
        for piece, variation in self.imported.items():
            for rows in self.by_piece[piece].values():
                if sum(changed.get(r["id"], r["fields"]["variationId"]) == variation for r in rows) > 1:
                    raise ValueError(f"Native pattern can still repeat imported piece {piece}")
