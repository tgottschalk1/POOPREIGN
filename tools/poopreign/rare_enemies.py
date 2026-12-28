"""Independent rare-enemy rolls; ordinary draws never include these identities."""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "data/poopreign/rare_enemies.json"


class RareEnemyPolicy:
    def __init__(self, config):
        self.config = config
        self.entries = config.get("entries", [])
        self.chances = {}
        self.identities = set()
        total = 0.0
        for entry in self.entries:
            chance = entry["probability_per_enemy_slot"]
            if isinstance(chance, bool) or not isinstance(chance, (int, float)) or not math.isfinite(chance) or not 0 < chance <= .01:
                raise ValueError("Rare enemy probability must be explicit and at most 1% per enemy slot")
            ids = {entry["registry"], *entry.get("aliases", [])}
            if ids & self.identities:
                raise ValueError("Repeated rare enemy identity/alias")
            self.identities |= ids
            for id_ in ids:
                self.chances[id_] = chance
            total += chance
        if total > .01:
            raise ValueError("Combined rare enemy chance exceeds 1% per enemy slot")

    @classmethod
    def load(cls):
        return cls(json.loads(POLICY.read_text(encoding="utf-8")))

    def is_rare(self, entry):
        # Explicit custom recipes are authored counts, not ordinary random draws.
        if entry.get("authored_custom"):
            return False
        return entry.get("canonical_registry", entry.get("id")) in self.identities

    def ordinary(self, entries):
        return [e for e in entries if not self.is_rare(e)]

    def draw(self, entries, rng):
        if not self.config.get("enabled"):
            return None, 0
        # Aliases of one NPC must not multiply its probability. Canonical entries
        # already deduplicate spawn compositions; normalize declared aliases too.
        available = {}
        for e in sorted(entries, key=lambda e: e["id"]):
            if not self.is_rare(e):
                continue
            id_ = e.get("canonical_registry", e.get("id"))
            if id_ in self.identities and "enemy" in e.get("pools", []):
                canonical = next(row["registry"] for row in self.entries
                                 if id_ in {row["registry"], *row.get("aliases", [])})
                available.setdefault(canonical, e)
        roll = rng.random()
        for id_, entry in sorted(available.items()):
            chance = self.chances[id_]
            if roll < chance:
                return entry, chance
            roll -= chance
        return None, 0
