"""Jumbled final fights of the public download: only bosses that Nightreign itself has, spawned with the row numbers of the game's own placements.
build(shadow, files, root) -> (finales.json, enemies.json). Checks are those of tools/streams/finales_stream.py (same graph as the program reads)."""
import json, sys
from pathlib import Path
# key: (NpcParam row of a placement in data/poopreign/native_roster.json, name on the health bar)
CAST = {"crucible": (25000020, "Crucible Knight"), "bell": (31000020, "Bell Bearing Hunter"), "draconic": (32500110, "Draconic Tree Sentinel"), "sentinel": (32510110, "Tree Sentinel"),
        "apostle": (35600010, "Godskin Apostle"), "noble": (35700010, "Godskin Noble"), "revenant": (40210020, "Royal Revenant"), "queen": (41301010, "Demi-Human Queen"),
        "wormface": (45803010, "Large Wormface"), "spirit": (46400020, "Ulcerated Tree Spirit"), "dragonkin": (46500010, "Dragonkin Soldier"), "beast": (46809010, "Fallingstar Beast"),
        "monarch": (47509010, "Grafted Monarch"), "gargoyle": (47700020, "Valiant Gargoyle"), "rite": (49801010, "Death Rite Bird"), "hippo": (50110020, "Golden Hippopotamus"),
        "wolf": (31810010, "Red Wolf"), "carian": (32520010, "Royal Carian Knight"), "misbegotten": (34600020, "Leonine Misbegotten"), "lion": (42700020, "Elder Lion"),
        "scion": (46900010, "Grafted Scion"), "kindred": (47701210, "Black Blade Kindred"), "avatar": (48100010, "Erdtree Avatar"), "zamor": (71000010, "Ancient Hero of Zamor"),
        "assassin": (21000020, "Black Knife Assassin"), "swordmaster": (58100910, "Demi-Human Swordmaster"), "bear": (58200010, "Great Red Bear")}
# key, name, tagline, first loop, weight, difficulty, rounds (each waits until everything before it is dead)
FIGHTS = [
    ("kennel_night", "Kennel Night", "Somebody left the gate open.", 2, 1, 2, ["wolf", "lion, wolf", "bear"]),
    ("overbooked", "Overbooked", "They all had a reservation for this evening.", 2, 1, 2, ["misbegotten", "bell", "zamor, assassin"]),
    ("tailors_dispute", "The Tailors' Dispute", "Two of them agree on the fabric. Not on whose.", 2, 1, 3, ["apostle", "noble", "apostle, noble"]),
    ("royal_visit", "A Royal Visit", "Kneel, or at least duck.", 2, 1, 2, ["queen, swordmaster", "revenant"]),
    ("gardening_leave", "Gardening Leave", "The trees would like a word.", 3, 1, 3, ["avatar", "spirit", "sentinel"]),
    ("spare_parts", "Spare Parts", "Count the arms. Then count them again.", 3, 1, 3, ["scion", "misbegotten, scion", "monarch"]),
    ("changing_of_the_guard", "Changing of the Guard", "Every shift turned up at once.", 3, 1, 3, ["crucible", "carian", "crucible, bell"]),
    ("falling_rocks", "Mind the Falling Rocks", "The sign was put up a little late.", 3, 1, 3, ["beast", "dragonkin"]),
    ("statue_garden", "The Statue Garden", "Please do not touch the exhibits. They touch back.", 4, 1, 4, ["gargoyle", "kindred", "gargoyle, kindred"]),
    ("feeding_time", "Feeding Time", "You are on the menu twice.", 4, 1, 4, ["hippo", "wormface, wolf", "hippo, bear"]),
    ("last_rites", "Last Rites", "The candles are for you.", 4, 1, 4, ["revenant", "assassin, zamor", "rite"]),
    ("everyone_you_ever_beat", "Everyone You Ever Beat", "They compared notes.", 5, 1, 5, ["bell, crucible", "apostle, misbegotten, carian", "draconic", "monarch"]),
]


def build(shadow, files, root):
    sys.path[:0] = [str(root/"tools/streams"), str(root/"tools/poopreign")]
    import finales_stream as F, regulation as R
    roster = {e["spawn"]["npc_param"]: e for e in json.loads((root/"data/poopreign/native_roster.json").read_text(encoding="utf-8-sig"))["entries"]}
    data, version = R.tables(R.GAME); raw = {n: R.Raw(data[n]) for n in ("NpcParam", "NpcThinkParam")}      # the untouched game
    entries = {}
    for key, (npc, name) in CAST.items():
        e = roster[npc]; s = e["spawn"]
        assert e["origin"] == "existing" and not e.get("universal_exclude_reason") and npc in raw["NpcParam"].by_id and s["think_param"] in raw["NpcThinkParam"].by_id, (key, e)
        entries["vanilla."+key] = dict(id="vanilla."+key, display_name=name, health_bar_name=name, source_game="Nightreign", kind="boss", origin="existing", status="playable", spawnable=True,
                                       native_ai=True, native_assets=True, spawn=dict(model=s["model"], npc_param=npc, think_param=s["think_param"], chara_init_param=s.get("chara_init_param", -1)))
    class Cat(F.Catalog):
        def __init__(self): self.d, self.radius, self.hit = entries, {}, {}; self.hp = self.health()
    old, F.LEAD = F.LEAD, R.GAME            # health from the untouched game
    try: cat = Cat()
    finally: F.LEAD = old
    ids = lambda text: ", ".join("vanilla."+x.strip() for x in text.split(",")); out, bad = [], []
    for key, name, tag, loop, weight, hard, rounds in FIGHTS:
        e = F.build((key, name, tag, loop, weight, hard, [dict(a=ids(r)) for r in rounds]), cat); F.start(e["graph"]); bodies, bosses, models = F.peak(e["graph"], cat)
        used = {a["id"] for s in e["graph"]["segments"] for a in s["actors"]}
        for i in used:
            if cat.radius[i] > F.MAX_RADIUS: bad.append((key, i, "radius", cat.radius[i]))
        if bosses > F.MAX_BOSSES or models > F.MAX_MODELS or bodies > F.MAX_BODIES: bad.append((key, bodies, bosses, models))
        print(f"  {name}: {len(rounds)} rounds, {bodies} at once, {e['hp_total']} HP, about {F.minutes(e):.1f} min, from loop {loop}"); out.append(e)
    if bad: raise SystemExit(f"finales: {bad}")
    used = {a["id"] for e in out for s in e["graph"]["segments"] for a in s["actors"]}
    print(f"finales: {len(out)} fights, {len(used)} bosses of the game, unused: {sorted(set(entries)-used)}")
    return dict(schema=1, entries=out), dict(schema=1, entries=[entries[i] for i in sorted(used)])
