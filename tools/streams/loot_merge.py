"""the base build lead hook, called inside regulation.main's edit loop before ordinary edits.

    if "prepend" in r:
        import loot_merge
        c["loot"] += loot_merge.prepend(D, schema, r)
        continue

LEAF_ROW: a row of the game's own ItemTableParam that holds one weapon; every table of ours is a copy of it.
Keep by_id pointing to the first occurrence so the existing change detector and
round-trip check also see a modified table. Raw.pack sorts stably by ID.
"""

LEAF_ROW = 10000001


def prepend(tables, schema, edit):
    name, key = edit["param"], edit["id"]
    if name != "ItemTableParam" or not edit["prepend"]:
        raise ValueError("expected a weighted ItemTableParam edit")
    table, codec = tables[name], schema(name)
    pos = table.rows.index(table.by_id[key])
    template = table.by_id[key]
    extra = []
    for values in edit["prepend"]:
        if values["itemCategory"] != 7 or values["chanceWeight"] <= 0:
            raise ValueError(values)
        extra.append([key, template[1], codec.encode(values, template[2]), b""])
    table.rows[pos:pos] = extra
    table.by_id[key] = extra[0]
    return len(extra)
