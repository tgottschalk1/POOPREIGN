"""Offline owner-test evidence: source clips, hit windows, shot payloads and current AI."""
from ds2_common import OUT, ROOT, SRC, params, read_json, write_json


def main():
    result = {}
    for folder, chr_id in [("GuardianDragon", "c2120"), ("LudZallen", "c6790"), ("Mytha", "c5010"),
                           ("Pursuer", "c3180"), ("SirAlonne", "c6800"), ("LostSinner", "c6260"),
                           ("LookingGlassKnight", "c5040"), ("CovetousDemon", "c5000")]:
        src = SRC / chr_id
        ai = read_json(ROOT / "bosses/DarkSouls2" / folder / "ai.json")
        manifest = {c["anim_id"]: c for c in read_json(src / "export/clips/manifest.json")["clips"] if c["status"] == "ok"}
        tae = {a["id"]: a for a in read_json(src / "tae_ds3.json")}
        attacks = {r["id"]: r["fields"] for r in read_json(src / "params/AtkParam_Npc.json")["rows"]}
        bullets = {r["id"]: r["fields"] for r in read_json(src / "params/Bullet.json")["rows"]}
        entries = []
        for key, action in ai["attacks"].items():
            cid = action["animation"]
            events = []
            for e in tae.get(cid, {}).get("events", []):
                if e["type"] not in (1, 2):
                    continue
                ds = e.get("ds2", {})
                hit = attacks.get(ds.get("damage"), {})
                bullet = params("EnemyBulletParam").get(ds.get("bullet"), {})
                events.append(dict(start=e["start"], end=e["end"], type=e["type"], ds2=ds,
                                   attack=hit, bullet=bullet,
                                   converted_bullet=bullets.get(ds.get("bullet"), {})))
            entry = dict(key=key, action=action, source_clip=manifest.get(cid), events=events)
            entries.append(entry)
            if folder in ("GuardianDragon", "LudZallen", "LookingGlassKnight", "CovetousDemon"):
                print(folder, key, cid, manifest.get(cid, {}).get("source_entry"),
                      [(e["type"], e["start"], e["end"], e["ds2"].get("damage"), e["ds2"].get("bullet")) for e in events])
        result[folder] = entries
    write_json(OUT / "owner_test_20261208/combat_audit.json", result)


if __name__ == "__main__":
    main()
