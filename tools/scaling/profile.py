"""One authoritative source for import stat conversions and final role normalization."""
from functools import lru_cache
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=1)
def policy():
    return json.loads((ROOT / "data/scaling.json").read_text(encoding="utf8"))


def pipeline_profile(game):
    return policy()["pipeline_units"][game]


def pipeline_scale(game, metric, *, biome="", override=None):
    p = pipeline_profile(game)
    return float(override if override is not None else p.get("biomes", {}).get(biome, {}).get(metric, p[metric]))
